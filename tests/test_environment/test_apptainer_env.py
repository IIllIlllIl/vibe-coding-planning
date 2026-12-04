"""Unit tests for the Apptainer/SIF backend."""

from __future__ import annotations

import base64
import io
import json
import re
import subprocess
from contextlib import contextmanager, nullcontext
from pathlib import Path

import pytest

from src.environment.apptainer_env import (
    ApptainerEnvironment,
    ApptainerSifCache,
    _image_to_sif_name,
)
from src.exceptions import FatalError


def test_image_to_sif_name_mapping():
    assert (
        _image_to_sif_name(
            "swebench/sweb.eval.x86_64.astropy_1776_astropy-12907:latest"
        )
        == "swebench_sweb.eval.x86_64.astropy_1776_astropy-12907_latest.sif"
    )
    assert _image_to_sif_name("python:3.12-slim") == "python_3.12-slim.sif"
    assert _image_to_sif_name("repo.io/image:tag") == "repo.io_image_tag.sif"


class _FakeCapacityWindow:
    def __init__(self):
        self.acquisitions = 0
        self.min_free_gb = 0

    @staticmethod
    def lease():
        return nullcontext()

    @contextmanager  # type: ignore[misc]
    def image_acquisition(self):
        self.acquisitions += 1
        yield


class _TrackingLease:
    def __init__(self):
        self.entered = 0
        self.exited = 0

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, *args):
        self.exited += 1
        return False


class _TrackingCapacityWindow:
    def __init__(self):
        self.lease_obj = _TrackingLease()

    def lease(self):
        return self.lease_obj


def test_sif_cache_returns_existing_file(tmp_path):
    cache_dir = tmp_path / "sifs"
    cache_dir.mkdir()
    sif = cache_dir / "python_3.12-slim.sif"
    sif.write_text("sif", encoding="utf-8")

    window = _FakeCapacityWindow()
    cache = ApptainerSifCache(cache_dir, window)
    assert cache.ensure("python:3.12-slim") == sif
    assert window.acquisitions == 0


def test_sif_cache_pulls_missing_image(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    window = _FakeCapacityWindow()
    cache = ApptainerSifCache(cache_dir, window)

    def fake_run(args, **kwargs):
        assert args[0] == "apptainer"
        assert args[1] == "pull"
        assert args[2] == "--force"
        assert args[4] == "docker://python:3.12-slim"
        assert Path(args[3]).name.startswith("python_3.12-slim.sif.tmp.")
        # Create the temporary SIF so ensure() can rename it atomically.
        Path(args[3]).write_text("sif", encoding="utf-8")
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    sif = cache.ensure("python:3.12-slim")
    assert sif.name == "python_3.12-slim.sif"
    assert sif.exists()
    assert not list(cache_dir.glob("*.tmp.*"))
    assert window.acquisitions == 1


def test_sif_cache_raises_on_pull_failure(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    window = _FakeCapacityWindow()
    cache = ApptainerSifCache(cache_dir, window)

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(
            args,
            returncode=1,
            stdout="",
            stderr="pull failed",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(FatalError, match="Apptainer pull failed"):
        cache.ensure("python:3.12-slim")
    assert not (cache_dir / "python_3.12-slim.sif").exists()
    assert not list(cache_dir.glob("*.tmp.*"))


def test_sif_cache_raises_when_apptainer_missing(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    window = _FakeCapacityWindow()
    cache = ApptainerSifCache(cache_dir, window)

    def fake_run(args, **kwargs):
        raise FileNotFoundError("apptainer")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(FatalError, match="Apptainer CLI not found"):
        cache.ensure("python:3.12-slim")


def test_environment_pulls_missing_sif_on_demand(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    cache_dir.mkdir()
    window = _FakeCapacityWindow()

    def fake_run(args, **kwargs):
        assert args[0] == "apptainer"
        if args[1] == "pull":
            Path(args[3]).write_text("sif", encoding="utf-8")
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    env = ApptainerEnvironment(
        image="python:3.12-slim",
        cwd="/testbed",
        sif_cache_dir=cache_dir,
        capacity_window=window,
    )
    assert env._sif_path.exists()


def _make_env(
    cache_dir: Path,
    *,
    network_disabled: bool = False,
    login_shell: bool = True,
    run_args=None,
    source_access_prompt_urls=None,
    source_access_log_path=None,
):
    cache_dir.mkdir(parents=True, exist_ok=True)
    sif = cache_dir / "python_3.12-slim.sif"
    sif.write_text("sif", encoding="utf-8")
    return ApptainerEnvironment(
        image="python:3.12-slim",
        cwd="/testbed",
        sif_cache_dir=cache_dir,
        capacity_window=_TrackingCapacityWindow(),
        network_disabled=network_disabled,
        login_shell=login_shell,
        run_args=run_args,
        source_access_prompt_urls=source_access_prompt_urls,
        source_access_log_path=source_access_log_path,
        source_access_context={"instance_id": "case", "phase": "plan"},
    )


@pytest.mark.parametrize("login_shell, shell_flag", [(True, "-lc"), (False, "-c")])
def test_environment_execute_builds_expected_apptainer_args(tmp_path, monkeypatch, login_shell, shell_flag):
    cache_dir = tmp_path / "sifs"
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    env = _make_env(cache_dir, login_shell=login_shell)
    calls.clear()

    result = env.execute("echo hello")

    assert result["returncode"] == 0
    assert result["stdout"] == ""
    assert result["stderr"] == ""
    args = calls[-1]
    assert args[0] == "apptainer"
    assert args[1] == "exec"
    assert args[2] == "--cleanenv"
    assert "--no-home" not in args
    assert "--writable-tmpfs" in args
    home_index = args.index("--home")
    assert args[home_index + 1].endswith(":/tmp/vibe_home")
    assert "HOME=/tmp/vibe_home" not in args
    env_index = args.index(f"GIT_CONFIG_GLOBAL={env._git_config_path}")
    assert args[env_index - 1] == "--env"
    assert str(cache_dir / "python_3.12-slim.sif") in args
    assert args[-3:-1] == ["bash", shell_flag]
    bash_cmd = args[-1]
    assert bash_cmd == "cd /testbed && echo hello"


def test_environment_blocks_and_records_remote_source_command(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    log_path = tmp_path / "source_access.jsonl"
    calls = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kwargs: (
            calls.append(args)
            or subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")
        ),
    )
    env = _make_env(cache_dir, source_access_log_path=log_path)
    calls.clear()

    result = env.execute("git fetch https://example.org/repo.git")

    assert result["returncode"] == 126
    assert calls == []
    event = json.loads(log_path.read_text(encoding="utf-8"))
    assert event["decision"] == "block"
    assert event["executed"] is False
    assert event["execution_status"] == "blocked"
    assert event["instance_id"] == "case"
    assert "command_sha256" in event


def test_environment_can_start_source_audit_after_host_setup(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    log_path = tmp_path / "source_access.jsonl"
    calls = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kwargs: (
            calls.append(args)
            or subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")
        ),
    )
    env = _make_env(cache_dir)
    calls.clear()

    host_result = env.execute("git gc --prune=now")
    assert host_result["returncode"] == 0
    assert not log_path.exists()

    env.enable_source_access_audit(
        prompt_urls=[],
        log_path=log_path,
        context={"instance_id": "case", "phase": "checker"},
    )
    agent_result = env.execute("git fetch https://example.org/repo.git")

    assert agent_result["returncode"] == 126
    assert len(calls) == 1
    event = json.loads(log_path.read_text(encoding="utf-8"))
    assert event["decision"] == "block"
    assert event["instance_id"] == "case"
    assert event["phase"] == "checker"


def test_environment_executes_and_records_prompt_url(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    log_path = tmp_path / "source_access.jsonl"
    calls = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kwargs: (
            calls.append(args)
            or subprocess.CompletedProcess(
                args, returncode=0, stdout="reference", stderr=""
            )
        ),
    )
    env = _make_env(
        cache_dir,
        source_access_prompt_urls=["https://docs.example.org/page"],
        source_access_log_path=log_path,
    )
    calls.clear()

    result = env.execute("curl -f https://docs.example.org/page")

    assert result["returncode"] == 0
    assert len(calls) == 1
    event = json.loads(log_path.read_text(encoding="utf-8"))
    assert event["decision"] == "allow"
    assert event["executed"] is True
    assert event["execution_status"] == "completed"
    assert event["returncode"] == 0


def test_environment_creates_git_safe_config_at_startup(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    _make_env(cache_dir)

    startup_args, startup_kwargs = calls[0]
    startup_cmd = startup_args[-1]
    match = re.search(r"echo ([^|]+) \| base64 -d", startup_cmd)
    assert match is not None
    encoded = match.group(1).strip().strip("'\"")
    decoded = base64.b64decode(encoded).decode("utf-8")
    assert "[safe]" in decoded
    assert "directory = /testbed" in decoded
    assert startup_kwargs["timeout"] is None


def test_environment_applies_network_and_run_args(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    env = _make_env(
        cache_dir,
        network_disabled=True,
        run_args=["--bind", "/host:/container:ro"],
    )
    calls.clear()
    env.execute("cmd")

    args = calls[-1]
    assert "--net" in args
    assert "--network" in args
    assert "none" in args
    bind_index = args.index("--bind")
    assert args[bind_index + 1] == "/host:/container:ro"


@pytest.mark.parametrize(("git_only", "copy_fakeroot", "archive_path"),
                         [(False, False, "."), (True, False, ".git"), (False, True, ".")])
def test_environment_host_workdir_is_initialized_and_bound(tmp_path, monkeypatch, git_only, copy_fakeroot, archive_path):
    cache_dir = tmp_path / "sifs"
    host_workdir = tmp_path / "phase-workdir"
    calls = []
    popen_calls = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            popen_calls.append(args)
            self.stdout = io.BytesIO(b"fake-tar")
            self.stderr = io.BytesIO(b"")

        def wait(self):
            return 0

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[0] == "tar":
            assert args[:3] == ["tar", "-xf", "-"]
            assert args[3] == "-C"
            assert args[4] == str(host_workdir)
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(subprocess, "run", fake_run)

    env = _make_env(cache_dir, run_args=None)
    env.cleanup()
    calls.clear()
    popen_calls.clear()

    env = ApptainerEnvironment(
        image="python:3.12-slim",
        cwd="/testbed",
        sif_cache_dir=cache_dir,
        capacity_window=_TrackingCapacityWindow(),
        host_workdir=host_workdir,
        host_workdir_git_only=git_only,
        host_workdir_copy_fakeroot=copy_fakeroot,
    )
    assert popen_calls[0][2] == "--cleanenv"
    assert "--no-home" not in popen_calls[0]
    home_index = popen_calls[0].index("--home")
    assert popen_calls[0][home_index + 1].endswith(":/tmp/vibe_home")
    assert "HOME=/tmp/vibe_home" not in popen_calls[0]
    assert popen_calls[0][-1] == f"cd /testbed && tar -cf - {archive_path}"
    assert ("--fakeroot" in popen_calls[0]) is copy_fakeroot

    calls.clear()
    env.execute("git status")

    args = calls[-1]
    assert "--fakeroot" not in args
    binds = [
        args[index + 1] for index, value in enumerate(args[:-1]) if value == "--bind"
    ]
    assert f"{host_workdir}:/testbed" in binds


def test_environment_removes_partial_host_workdir_when_initialization_fails(
    tmp_path, monkeypatch
):
    cache_dir = tmp_path / "sifs"
    cache_dir.mkdir()
    (cache_dir / "python_3.12-slim.sif").write_text("sif", encoding="utf-8")
    host_workdir = tmp_path / "phase-workdir"

    class FakePopen:
        def __init__(self, args, **kwargs):
            self.stdout = io.BytesIO(b"partial-tar")
            self.stderr = io.BytesIO(b"")

        def wait(self):
            return 0

    def fake_run(args, **kwargs):
        if args[0] == "tar":
            host_workdir.mkdir(parents=True, exist_ok=True)
            (host_workdir / "partial.py").write_text("partial\n", encoding="utf-8")
            return subprocess.CompletedProcess(
                args,
                returncode=2,
                stdout=b"",
                stderr=b"Disk quota exceeded",
            )
        raise AssertionError(args)

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(subprocess, "run", fake_run)
    window = _TrackingCapacityWindow()

    with pytest.raises(FatalError, match="Failed to initialize"):
        ApptainerEnvironment(
            image="python:3.12-slim",
            cwd="/testbed",
            sif_cache_dir=cache_dir,
            capacity_window=window,
            host_workdir=host_workdir,
        )

    assert not host_workdir.exists()
    assert window.lease_obj.entered == 1
    assert window.lease_obj.exited == 1


def test_environment_uses_phase_local_home_and_removes_it_on_cleanup(
    tmp_path, monkeypatch
):
    cache_dir = tmp_path / "sifs"

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    env = _make_env(cache_dir)
    isolated_home = Path(env._isolated_home.name)
    assert isolated_home.is_dir()

    env.cleanup()

    assert not isolated_home.exists()


def test_environment_uses_persistent_phase_local_tmp_and_removes_it_on_cleanup(
    tmp_path, monkeypatch
):
    cache_dir = tmp_path / "sifs"
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    cache_dir.mkdir()
    (cache_dir / "python_3.12-slim.sif").write_text("sif", encoding="utf-8")
    env = ApptainerEnvironment(
        image="python:3.12-slim",
        cwd="/testbed",
        sif_cache_dir=cache_dir,
        capacity_window=_TrackingCapacityWindow(),
        run_args=["--containall"],
        isolate_tmp=True,
    )
    isolated_tmp = Path(env._isolated_tmp.name)
    calls.clear()

    env.execute("touch /tmp/sentinel")
    env.execute("test -f /tmp/sentinel")

    for args in calls:
        binds = [
            args[index + 1]
            for index, value in enumerate(args[:-1])
            if value == "--bind"
        ]
        assert f"{isolated_tmp}:/tmp" in binds
        assert "--containall" in args
    assert isolated_tmp.is_dir()

    env.cleanup()

    assert not isolated_tmp.exists()


def test_environment_masks_image_path_with_phase_local_empty_directory(
    tmp_path, monkeypatch
):
    cache_dir = tmp_path / "sifs"
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    cache_dir.mkdir()
    (cache_dir / "python_3.12-slim.sif").write_text("sif", encoding="utf-8")
    env = ApptainerEnvironment(
        image="python:3.12-slim",
        cwd="/testbed",
        sif_cache_dir=cache_dir,
        capacity_window=_TrackingCapacityWindow(),
        run_args=["--containall", "--no-mount", "cwd"],
        masked_container_paths=["/opt/miniconda3/pkgs"],
    )
    masked_directory = Path(env._masked_directories[0].name)
    calls.clear()

    env.execute("find /opt/miniconda3/pkgs -mindepth 1 -print -quit")

    args = calls[-1]
    binds = [
        args[index + 1]
        for index, value in enumerate(args[:-1])
        if value == "--bind"
    ]
    assert f"{masked_directory}:/opt/miniconda3/pkgs:ro" in binds
    assert masked_directory.is_dir()
    assert list(masked_directory.iterdir()) == []
    assert args[args.index("--no-mount") + 1] == "cwd"

    env.cleanup()

    assert not masked_directory.exists()


@pytest.mark.parametrize("path", ["relative", "/", "/opt/../secret"])
def test_environment_rejects_unsafe_mask_targets(tmp_path, monkeypatch, path):
    cache_dir = tmp_path / "sifs"
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(
            args, returncode=0, stdout="", stderr=""
        ),
    )
    cache_dir.mkdir()
    (cache_dir / "python_3.12-slim.sif").write_text("sif", encoding="utf-8")

    with pytest.raises(ValueError, match="masked container path"):
        ApptainerEnvironment(
            image="python:3.12-slim",
            cwd="/testbed",
            sif_cache_dir=cache_dir,
            capacity_window=_TrackingCapacityWindow(),
            masked_container_paths=[path],
        )


def test_environment_get_template_vars_and_cleanup(tmp_path, monkeypatch):
    cache_dir = tmp_path / "sifs"

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    window = _TrackingCapacityWindow()
    cache_dir.mkdir(parents=True, exist_ok=True)
    sif = cache_dir / "python_3.12-slim.sif"
    sif.write_text("sif", encoding="utf-8")
    env = ApptainerEnvironment(
        image="python:3.12-slim",
        cwd="/evidence",
        sif_cache_dir=cache_dir,
        capacity_window=window,
    )

    assert env.get_template_vars() == {"cwd": "/evidence"}
    assert window.lease_obj.entered == 1
    env.cleanup()
    assert window.lease_obj.exited == 1
    # Cleanup is idempotent.
    env.cleanup()
    assert window.lease_obj.exited == 1
