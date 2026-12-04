"""Hybrid runtime wiring over existing evidence Agents, Slurm tasks and GEPA."""
from dataclasses import asdict
from functools import partial
import hashlib
import json
from pathlib import Path

import yaml

from src.optimization.behavioral_hybrid import HybridBehavioralAdapter, HybridLimits, HybridSizeLimitError, validate_candidate
from src.optimization.behavioral_hybrid_ace import IncrementalHybridACEProposer, _playbook, apply_hybrid_delta
from src.optimization.behavioral_runner import run_behavioral_optimization
from src.optimization.hpc.task_batch import atomic_json
from src.optimization.hpc.task_batch import SlurmTaskBatch
from src.optimization.hpc.phase_wave import prepare_phase_wave, build_phase_array_script
from src.optimization.paired_playbook import validate_ace_paired_reflector_review
from src.optimization.playbook_runtime import run_evidence_reflector, run_evidence_curator, _codex_evidence_sif
from src.optimization.playbook_hpc_executor import _file_sha256
from src.optimization.audit import audit_record
from src.agents.runtime import credential_envs
from src.agents.output_contract import AgentOutputContractError


def hybrid_limits(config):
    h = config.hybrid
    return HybridLimits(h.max_items, h.shared_guide_words, h.condition_words, h.item_guide_words,
                        h.shared_guide_tokens, h.condition_tokens, h.item_guide_tokens,
                        shared_guide_enabled=h.shared_guide_enabled)


def phase_identity(config, role, payload):
    identity = {"role": role, "payload": payload, "hybrid": asdict(config.hybrid),
                "task": asdict(config.task),
                "reflection": asdict(config.reflection), "command_timeout": config.docker.timeout}
    root = Path(__file__).parent
    identity["source"] = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                          for name in ("behavioral_hybrid_runtime.py", "behavioral_hybrid_worker.py",
                                       "behavioral_hybrid_ace.py", "behavioral_hybrid.py", "playbook.py",
                                       "playbook_runtime.py", "codex_cli_runtime.py",
                                       "hpc/phase_wave.py", "hpc/worker_contract.py", "hpc/slurm.py", "hpc/task_batch.py",
                                       "../exceptions.py", "../artifact_policy.py", "../environment/source_access.py",
                                       "ace_transaction.py", "agent_references.py",
                                       "ace_evidence.py", "behavioral_hybrid_evidence.py",
                                       "pce_reflector_evidence.py", "audit.py")}
    if config.hybrid.learning_mode == "codex_subagents":
        for name in ("coordinated_ace.py", "playbook_adapter.py"):
            identity["source"][name] = hashlib.sha256((root / name).read_bytes()).hexdigest()
    if role == "reflection":
        identity["source"]["safe_pce_reflection.py"] = hashlib.sha256(
            (root / "safe_pce_reflection.py").read_bytes()).hexdigest()
    identity["source"]["agent_protocol"] = hashlib.sha256(
        (root.parent / "agents" / "_deps.py").read_bytes()).hexdigest()
    for name in ("runtime.py", "output_contract.py", "codex_hooks.py", "plan_submission.py"):
        identity["source"]["agents/" + name] = hashlib.sha256(
            (root.parent / "agents" / name).read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def require_evidence_sif(config):
    expected = config.hybrid.evidence_sif_sha256
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError("hybrid execution requires a frozen evidence_sif_sha256")
    path = _codex_evidence_sif({"evidence_sif_cache_dir": config.hybrid.evidence_sif_cache_dir,
                               "evidence_image": config.hybrid.evidence_image})
    if _file_sha256(path) != expected:
        raise ValueError("hybrid evidence SIF hash mismatch")
    return path


def require_history_bundle(config, case):
    """Require the prepared, hash-verified authority; never build in Agents."""
    import os
    from src.environment.repository_history import RepositoryHistoryCache
    directory = config.hybrid.repository_history_cache_dir
    if not directory:
        raise ValueError("hybrid Codex Checker requires repository_history_cache_dir")
    cache = RepositoryHistoryCache(Path(os.path.expandvars(directory)).expanduser())
    result = cache.validate(sif_sha256=config.hybrid.evidence_sif_sha256,
                            base_commit=case.repository.proxy_commit)
    if result is None:
        raise ValueError(f"missing or invalid prepared repository history: {case.instance_id}")
    return result


def verify_hybrid_snapshot(config):
    expected = config.hybrid.dataset_file_sha256
    if set(expected) != {"manifest.json", "train.jsonl", "validation.jsonl"}:
        raise ValueError("hybrid smoke requires three frozen snapshot file hashes")
    for name, digest in expected.items():
        if _file_sha256(config.dataset_snapshot / name) != digest:
            raise ValueError(f"hybrid snapshot hash mismatch: {name}")


def validate_phase(role, payload, output, config):
    if role == "reflection":
        validate_candidate(json.dumps(output, ensure_ascii=False), hybrid_limits(config))
    elif role == "coordinator":
        from .coordinated_ace import validate_coordinated_output
        limits = hybrid_limits(config)
        validate_coordinated_output(payload, output, limits.relaxed() if config.hybrid.refiner_enabled else limits)
    elif role == "reflector":
        validate_ace_paired_reflector_review(output, instance_id=payload["record"]["instance_id"],
                                  playbook=_playbook(payload["parent"]), output_contract="ace_v2")
    elif role == "curator":
        limits = hybrid_limits(config)
        if config.hybrid.refiner_enabled:
            limits = limits.relaxed()
        apply_hybrid_delta(payload["parent"], output, payload["records"], limits, history=payload.get("history"))
    elif role == "refiner":
        validate_candidate(json.dumps(output), hybrid_limits(config))
    else:
        raise ValueError("unsupported hybrid phase")


def run_local_phase(config, role, payload, attempt_dir, *, retry_feedback=""):
    """Reuse isolated ACE evidence runners, including their Native Codex support."""
    if role == "reflection":
        from .safe_pce_reflection import run_reflection_phase
        return run_reflection_phase(config, payload, attempt_dir, retry_feedback=retry_feedback)
    if role == "coordinator":
        from .coordinated_ace import run_coordinated_phase
        return run_coordinated_phase(config, payload, attempt_dir, retry_feedback=retry_feedback)
    bundle_bytes = Path(config.hybrid.prompt_bundle).read_bytes()
    if config.hybrid.prompt_bundle_sha256 and hashlib.sha256(bundle_bytes).hexdigest() != config.hybrid.prompt_bundle_sha256:
        raise ValueError("hybrid prompt bundle changed after config loading")
    prompts = yaml.safe_load(bundle_bytes)
    require_evidence_sif(config)
    evidence = attempt_dir / "inputs"
    from .agent_references import phase_references, decode_phase_output
    from .behavioral_hybrid_evidence import write_hybrid_evidence
    agent_payload, case_refs, item_refs = phase_references(role, payload)
    if role in {"curator", "refiner"}:
        agent_payload["limits"] = hybrid_limits(config).agent_view()
    if role == "refiner":
        try:
            validate_candidate(json.dumps(payload["draft"]), hybrid_limits(config))
        except HybridSizeLimitError as exc:
            agent_payload["size_violations"] = exc.violations
    atomic_json(attempt_dir / "reference_map.json", {
        "cases": case_refs.decode_map, "items": item_refs.decode_map})
    write_hybrid_evidence(evidence, role, agent_payload,
                          canonical_parent=payload.get("parent"))
    model = dict(asdict(config.reflection), **getattr(config.hybrid, f"{role}_model"))
    env_config = {"evidence_sif_cache_dir": config.hybrid.evidence_sif_cache_dir,
                  "evidence_image": config.hybrid.evidence_image,
                  "command_timeout_seconds": config.docker.timeout}
    role_inputs = {
        "reflector": (
            "counted_playbook.json is the current artifact; record.json indexes "
            "the supplied case fields by file path. When present, its pce_evidence "
            "indexes required per-run Plans, patches, behavioral indices and outcomes; "
            "evidence_ref links their supporting raw bodies in the optional archive. "
        ),
        "curator": (
            "counted_playbook.json is the current artifact with counters; "
            "reflection_index.json contains the complete current reviews; "
            "records.json indexes raw case fields; limits.json supplies the hard limits. "
        ),
        "refiner": (
            "draft.json is the artifact to refine; limits.json supplies the hard limits. "
            "size_violations.json, when listed in the manifest, records measured violations. "
        ),
    }
    common = dict(model_config=model, reflection_config=env_config,
                  system=prompts[f"{role}_task"],
                  instance_template=("Read {{ evidence_path }}/manifest.json first, then read every "
                      "required_files entry completely. Each path is relative to {{ evidence_path }}. "
                      "Read required evidence in manageable sections so tool output is not truncated; "
                      "continue until all entries are read. Use optional_files for supporting and "
                      "opposing details as needed. " + role_inputs[role] + "\n"
                      + ("" if model.get("executor") == "codex_cli" else
                         f"Write the required JSON to /tmp/{'reflection' if role == 'reflector' else 'curator'}.json "
                         "and submit its contents using the shared Agent protocol.\n")
                      + "{{ retry_feedback }}"),
                  evidence_dir=str(evidence), retry_feedback=retry_feedback, attempt_dir=attempt_dir)
    if role == "reflector":
        task = ({"task": "Analyze the planning rules using the complete Planner, Coder, and evaluator evidence."}
                if config.task.semantics == "safe_pce_resolution_v1" else {})
        output, trajectory = run_evidence_reflector(**common, internal_playbook=json.dumps(agent_payload["parent"]), **task)
    elif role == "curator":
        output, trajectory = run_evidence_curator(**common, counted_internal_playbook=json.dumps(agent_payload["parent"]),
                                                  case_count=len(payload.get("records", [])), maximum_rules=config.hybrid.max_items,
                                                  task="Maintain the generalized checklist and investigation guides.")
    elif role == "refiner":
        output, trajectory = run_evidence_curator(**common, counted_internal_playbook=json.dumps(agent_payload["draft"]),
                                                  case_count=0, maximum_rules=config.hybrid.max_items,
                                                  task="Refine the supplied checklist and guides within the given limits.")
    else:
        raise ValueError("unsupported hybrid phase")
    # Preserve the raw completion BEFORE validating it. Never repair it here.
    raw_output = output
    try:
        atomic_json(attempt_dir / "completion.json", audit_record({"agent_output": output, "trajectory": trajectory}))
        output = decode_phase_output(role, output, case_refs, item_refs)
        # The Worker output is the canonical resolved result. Its raw
        # completion and deterministic reference map remain available.
        validate_phase(role, payload, output, config)
    except Exception as exc:
        exc.worker_failure_stage = "agent_output_validation"
        exc.raw_agent_output = raw_output
        exc.trajectory = trajectory
        raise
    return output, trajectory


class HybridPhaseExecutor:
    """Hybrid payload adapter over the same phase-wave components as playbook."""
    def __init__(self, config):
        self.config = config
        self.runtime = SlurmTaskBatch(config.hpc)

    def _job_name(self, role, fingerprint, attempt):
        return f"{self.config.hpc.job_name_prefix}-hybrid-{role}-{fingerprint[:12]}-a{attempt}"

    def script_for_wave(self, batch_dir, role, indices, attempt):
        model = getattr(self.config.hybrid, f"{'curator' if role in {'coordinator', 'reflection'} else role}_model")
        credentials = credential_envs([{"api_key_env": self.config.reflection.api_key_env, **model}])
        credential = credentials[0] if credentials else None
        return build_phase_array_script(hpc=self.config.hpc, batch_dir=batch_dir,
            indices=indices, attempt=attempt,
            job_name=self._job_name(role, batch_dir.name, attempt),
            config_path=self.config.hpc.worker_config_path,
            worker_module="src.optimization.behavioral_hybrid_worker",
            modules=(self.config.hpc.python_module, self.config.hpc.container_module),
            credential_env=credential)

    def run_wave(self, role, payloads):
        if role not in {"reflector", "curator", "refiner", "coordinator", "reflection"} or not payloads:
            raise ValueError("hybrid wave requires a supported role and nonempty payloads")
        require_evidence_sif(self.config)
        pinned_directory = None
        if role in {"coordinator", "reflection"}:
            if len(payloads) != 1 or type(payloads[0].get("proposal_index")) is not int or payloads[0]["proposal_index"] < 0:
                raise ValueError(f"one {role} task requires its nonnegative proposal index")
            pinned_directory = self.config.run_dir / f"hpc_tasks/hybrid_{role}" / f"proposal-{payloads[0]['proposal_index']:04d}"
            existing = pinned_directory / "tasks/task_0000.json"
            if existing.exists():
                saved = json.loads(existing.read_text())
                original = saved["payload"]
                ignored = {"ledger"} if role == "coordinator" else set()
                if (saved.get("role") != role or saved.get("mode") != "behavioral_hybrid_phase"
                        or {k: v for k, v in original.items() if k not in ignored}
                        != {k: v for k, v in payloads[0].items() if k not in ignored}
                        or saved["fingerprint"] != phase_identity(self.config, role, original)):
                    raise ValueError(f"{role} proposal request/source changed")
                # Reuse the original proposal task if PCE yielded before GEPA
                # saved its iteration. Only ACE has an independently committed
                # ledger that may differ from the original request on resume.
                payloads = [original]
        identities = [phase_identity(self.config, role, payload) for payload in payloads]
        fingerprint = hashlib.sha256(json.dumps(identities).encode()).hexdigest()
        batch_dir = pinned_directory or self.config.run_dir / "hpc_tasks" / f"hybrid_{role}" / fingerprint
        manifests = [dict(mode="behavioral_hybrid_phase", fingerprint=identity, role=role, payload=payload)
                     for identity, payload in zip(identities, payloads, strict=True)]
        tasks = prepare_phase_wave(batch_dir=batch_dir, role=role, fingerprint=fingerprint,
            manifests=manifests, instance_ids=[payload.get("record", {}).get("instance_id", role) for payload in payloads],
            mismatch_error="hybrid task manifest mismatch")
        def validate(task, value):
            if value.get("fingerprint") != identities[task.index] or value.get("role") != role:
                raise ValueError("hybrid result identity mismatch")
            if not isinstance(value.get("agent_output"), dict) or not isinstance(value.get("trajectory"), list):
                raise AgentOutputContractError("hybrid worker output schema mismatch")
            try:
                validate_phase(role, payloads[task.index], value["agent_output"], self.config)
            except (ValueError, KeyError, TypeError) as exc:
                raise AgentOutputContractError(str(exc)) from exc
        if self.config.execution.backend == "local":
            return [run_local_phase(self.config, role, payload, task.attempts_dir / "attempt_01")
                    for task, payload in zip(tasks, payloads, strict=True)]
        def write_script(indices, attempt):
            path = batch_dir / f"attempt_{attempt:02d}.sbatch"
            path.write_text(self.script_for_wave(batch_dir, role, indices, attempt))
            return path
        outputs = self.runtime.run(batch_dir=batch_dir, fingerprint=fingerprint, tasks=tasks,
            job_name=lambda attempt: self._job_name(role, fingerprint, attempt),
            write_script=write_script, validate_output=validate)
        return [(value["agent_output"], value["trajectory"]) for value in outputs]

    def reflect_batch(self, parent, records):
        if not records or any(record.get("split") != "train" for record in records):
            raise ValueError("hybrid reflection wave requires training records")
        if len({record["instance_id"] for record in records}) != len(records):
            raise ValueError("hybrid reflection wave requires unique instances")
        return self.run_wave("reflector", [{"parent": parent, "record": record} for record in records])

    def call(self, role, payload):
        return self.run_wave(role, [payload])[0]


def run_hybrid_optimization(config, *, phase_executor=None, checker=None, optimize_fn=None,
                            evaluation_backend=None):
    if not config.hybrid.enabled:
        raise ValueError("hybrid.enabled must be true")
    limits = hybrid_limits(config)
    initial_rules = config.initial_rules_path.read_text().strip()
    seed = validate_candidate(initial_rules, limits, allow_empty_checklist=(
        config.safe_pce_config is not None and config.hybrid.learning_mode == "codex_reflection"))
    empty_seed = initial_rules if not seed["checklist"] else None
    if phase_executor is None:
        verify_hybrid_snapshot(config)
    executor = phase_executor or HybridPhaseExecutor(config)
    if config.safe_pce_config is not None and config.hybrid.learning_mode != "codex_reflection":
        from .pending_playbook_resume import load_training_replay
        replay = load_training_replay(config)
        ledger_path = config.run_dir / "global_counter_ledger.json"
        if replay is not None and not ledger_path.exists():
            atomic_json(ledger_path, replay["ledger"])
    if config.hybrid.learning_mode == "codex_reflection":
        from .safe_pce_reflection import FullCandidateProposer
        proposer = FullCandidateProposer(lambda payload: executor.call("reflection", payload), limits,
            trace_dir=config.run_dir / "hybrid_proposals",
            abort_on_failure=isinstance(executor, HybridPhaseExecutor),
            empty_seed=empty_seed)
    else:
        proposer = IncrementalHybridACEProposer(
            lambda parent, record: executor.call("reflector", {"parent": parent, "record": record}),
            lambda parent, reviews, records, history, caps: executor.call("curator", {
                "parent": parent, "reviews": reviews, "records": records, "history": history, "limits": caps}),
            limits, ledger_path=config.run_dir / "global_counter_ledger.json",
            batch_reflector=(lambda parent, records: executor.reflect_batch(parent, records))
                            if isinstance(executor, HybridPhaseExecutor) else None,
            abort_on_failure=isinstance(executor, HybridPhaseExecutor),
            trace_dir=config.run_dir / "hybrid_proposals",
            refiner=(lambda draft, caps: executor.call("refiner", {"draft": draft, "limits": caps, "split": "train"}))
                    if config.hybrid.refiner_enabled else None,
            coordinator=(lambda parent, records, ledger, index: executor.call("coordinator", {
                "parent": parent, "records": records, "ledger": ledger, "proposal_index": index}))
                        if config.hybrid.learning_mode == "codex_subagents" else None)
    kwargs = dict(checker=checker, proposer=proposer,
                  adapter_factory=partial(HybridBehavioralAdapter, limits=limits))
    if config.task.semantics == "safe_pce_resolution_v1":
        if checker is not None:
            raise ValueError("Safe PCE learning does not use a Checker")
        from .safe_pce_learning import SafePCEBackend, SafePCEGEPAAdapter
        backend = evaluation_backend or SafePCEBackend(config)
        kwargs.update(evaluation_backend=backend,
                      adapter_factory=partial(SafePCEGEPAAdapter, limits=limits,
                                              allow_empty_seed=empty_seed is not None))
    elif evaluation_backend is not None:
        raise ValueError("evaluation_backend is reserved for Safe PCE semantics")
    if optimize_fn is not None:
        kwargs["optimize_fn"] = optimize_fn
    return run_behavioral_optimization(config, **kwargs)
