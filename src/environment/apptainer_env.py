"""Apptainer environment backend for GEPA on HPC.

Provides an environment object compatible with mini-swe-agent 1.17.5's
DockerEnvironment public surface (``execute``, ``get_template_vars``,
``cleanup``) while running containers via Apptainer/Singularity ``.sif``
images instead of Docker.
"""

from __future__ import annotations

import base64
import logging
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from src.environment.docker_env import DockerCapacityWindow
from src.environment.source_access import (
    append_source_access_event,
    canonical_http_url,
    command_source_decision,
    source_denial_result,
)
from src.exceptions import CommandTimeoutError, FatalError

logger = logging.getLogger(__name__)


def _image_to_sif_name(image: str) -> str:
    """Map a Docker image reference to a safe SIF file name.

    Example:
        ``swebench/sweb.eval.x86_64.astropy_1776_astropy-12907:latest``
        ->
        ``swebench_sweb.eval.x86_64.astropy_1776_astropy-12907_latest.sif``
    """
    safe = image.replace("/", "_").replace(":", "_")
    # Remove characters that are illegal or suspicious in file names.
    safe = "".join(c for c in safe if c.isalnum() or c in "._-")
    return f"{safe}.sif"


class ApptainerSifCache:
    """Manage a local cache of Apptainer SIF images derived from Docker refs."""

    def __init__(
        self,
        sif_cache_dir: Path,
        capacity_window: DockerCapacityWindow,
    ) -> None:
        self.sif_cache_dir = Path(sif_cache_dir)
        self.sif_cache_dir.mkdir(parents=True, exist_ok=True)
        self._capacity_window = capacity_window

    def sif_path(self, image: str) -> Path:
        return self.sif_cache_dir / _image_to_sif_name(image)

    def ensure(self, image: str, *, timeout: int | None = 600) -> Path:
        """Return the local SIF path, pulling from Docker Hub if missing.

        Pulls are serialized across workers via the shared image-acquisition
        lock so that concurrent GEPA workers do not race on the same SIF.
        If the cache filesystem does not have enough free space, the pull is
        aborted before consuming disk.
        """
        sif = self.sif_path(image)
        if sif.exists():
            return sif

        free_gb = int(shutil.disk_usage(self.sif_cache_dir).free / (1024**3))
        min_gb = self._capacity_window.min_free_gb
        if free_gb < min_gb:
            raise FatalError(
                f"Apptainer SIF cache low on disk: {free_gb}GiB free "
                f"< {min_gb}GiB minimum. Refusing to pull {image}."
            )

        with self._capacity_window.image_acquisition():
            # Another worker may have completed the pull while we waited.
            if sif.exists():
                return sif

            self.sif_cache_dir.mkdir(parents=True, exist_ok=True)
            tmp_sif = sif.with_name(f"{sif.name}.tmp.{os.getpid()}")
            tmp_sif.unlink(missing_ok=True)
            logger.info(
                "Apptainer: pulling SIF for %s -> %s",
                image,
                sif,
            )
            try:
                result = subprocess.run(
                    [
                        "apptainer",
                        "pull",
                        "--force",
                        str(tmp_sif),
                        f"docker://{image}",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired as exc:
                tmp_sif.unlink(missing_ok=True)
                raise FatalError(
                    f"Apptainer SIF pull timed out after {exc.timeout}s: {image}"
                ) from exc
            except FileNotFoundError as exc:
                tmp_sif.unlink(missing_ok=True)
                raise FatalError(
                    "Apptainer CLI not found. "
                    "Load the Apptainer module before running, e.g. "
                    "'module load tools/Apptainer'."
                ) from exc

            if result.returncode != 0:
                tmp_sif.unlink(missing_ok=True)
                stderr = (result.stderr or result.stdout or "").strip()
                raise FatalError(f"Apptainer pull failed for {image}: {stderr[:1000]}")
            if not tmp_sif.exists():
                tmp_sif.unlink(missing_ok=True)
                raise FatalError(
                    "Apptainer pull reported success but temporary SIF is "
                    f"missing: {tmp_sif}"
                )
            tmp_sif.replace(sif)

        if not sif.exists():
            raise FatalError(
                f"Apptainer pull reported success but SIF is missing: {sif}"
            )
        return sif


class ApptainerEnvironment:
    """Apptainer-backed execution environment for mini-swe-agent agents.

    Mirrors the mini-swe-agent 1.17.5 ``DockerEnvironment`` public surface:

    - ``execute(command, cwd=\"\", *, timeout=None) -> dict[str, Any]``
    - ``get_template_vars() -> dict[str, Any]``
    - ``cleanup() -> None``

    The SIF image is expected to exist before construction (use
    :class:`ApptainerSifCache` to pull it). Construction acquires one slot
    from the shared :class:`DockerCapacityWindow`; cleanup releases it.
    """

    def __init__(
        self,
        image: str,
        cwd: str,
        *,
        sif_cache_dir: Path,
        capacity_window: DockerCapacityWindow,
        run_args: list[str] | None = None,
        timeout: int | None = None,
        container_timeout: str = "4h",
        writable_tmpfs: bool = True,
        network_disabled: bool = False,
        login_shell: bool = True,
        git_safe_directories: list[str] | None = None,
        host_workdir: Path | None = None,
        initialize_host_workdir: bool = True,
        host_workdir_git_only: bool = False,
        host_workdir_copy_fakeroot: bool = False,
        isolate_tmp: bool = False,
        masked_container_paths: list[str] | None = None,
        source_access_prompt_urls: list[str] | None = None,
        source_access_log_path: Path | None = None,
        source_access_context: dict[str, Any] | None = None,
    ) -> None:
        self._image = image
        self._cwd = cwd
        self._run_args = list(run_args or [])
        self._timeout = timeout
        self._container_timeout = container_timeout
        self._writable_tmpfs = writable_tmpfs
        self._network_disabled = network_disabled
        self._shell_flag = "-lc" if login_shell else "-c"
        self._git_safe_dirs = list(git_safe_directories or [cwd])
        self._git_config_path = "/tmp/vibe_gitconfig"
        self._container_home = "/tmp/vibe_home"
        self._isolated_home: tempfile.TemporaryDirectory[str] | None = None
        self._host_workdir = Path(host_workdir) if host_workdir is not None else None
        self._initialize_host_workdir = initialize_host_workdir
        self._host_workdir_git_only = host_workdir_git_only
        self._host_workdir_copy_fakeroot = host_workdir_copy_fakeroot
        self._remove_host_workdir_on_init_error = False
        self._isolate_tmp = isolate_tmp
        self._masked_container_paths = tuple(masked_container_paths or ())
        self._source_access_prompt_urls = frozenset(
            canonical_http_url(value) for value in (source_access_prompt_urls or [])
        )
        self._source_access_log_path = source_access_log_path
        self._source_access_context = dict(source_access_context or {})
        self._source_access_event_index = 0
        self._isolated_tmp: tempfile.TemporaryDirectory[str] | None = None
        self._masked_directories: list[tempfile.TemporaryDirectory[str]] = []

        self._cache = ApptainerSifCache(sif_cache_dir, capacity_window)
        # Pull the SIF on demand if it is not already cached. This lets a GEPA
        # job start from a partial cache without requiring a full preheat pass.
        self._sif_path = self._cache.ensure(
            image, timeout=self._timeout if self._timeout is not None else 1800
        )

        self._capacity_window = capacity_window
        self._lease: Any = None
        self._lease = capacity_window.lease()
        self._lease.__enter__()
        try:
            self._prepare_isolated_home()
            if self._isolate_tmp:
                self._prepare_isolated_tmp()
            if self._host_workdir is not None:
                self._prepare_host_workdir()
            self._prepare_masked_paths()
            self._ensure_git_config()
        except BaseException:
            if (
                self._remove_host_workdir_on_init_error
                and self._host_workdir is not None
                and self._host_workdir.exists()
            ):
                try:
                    shutil.rmtree(self._host_workdir)
                except OSError:
                    # The caller also owns a phase-level cleanup boundary.
                    # Preserve the initialization exception if both fail.
                    pass
            if self._isolated_home is not None:
                self._isolated_home.cleanup()
                self._isolated_home = None
            if self._isolated_tmp is not None:
                self._isolated_tmp.cleanup()
                self._isolated_tmp = None
            for directory in self._masked_directories:
                directory.cleanup()
            self._masked_directories.clear()
            self._lease.__exit__(*sys.exc_info())
            self._lease = None
            raise

    def _prepare_isolated_home(self) -> None:
        """Set a phase-local writable HOME without exposing the real home."""
        self._isolated_home = tempfile.TemporaryDirectory(prefix="vibe-apptainer-home-")
        self._run_args.extend(
            [
                "--home",
                f"{self._isolated_home.name}:{self._container_home}",
            ]
        )

    def _prepare_isolated_tmp(self) -> None:
        """Bind one persistent /tmp for this Agent phase only.

        ``execute()`` starts a fresh ``apptainer exec`` for every tool action.
        A phase-local host directory keeps temporary files visible between
        actions in one phase without exposing them to later Agent phases.
        """
        self._isolated_tmp = tempfile.TemporaryDirectory(prefix="vibe-apptainer-tmp-")
        self._run_args.extend(["--bind", f"{self._isolated_tmp.name}:/tmp"])

    def _prepare_host_workdir(self) -> None:
        """Create a persistent host workdir and bind it to the container cwd.

        This provides Docker-like statefulness for one agent phase: every
        ``execute()`` call sees the same ``/testbed`` files because changes are
        written to the host workdir. The workdir is intentionally phase-local;
        callers should create a new directory for each Plan/Code/Evaluator
        phase when they want artifact-only isolation between phases.
        """
        assert self._host_workdir is not None
        self._host_workdir.mkdir(parents=True, exist_ok=True)
        if self._initialize_host_workdir and not any(self._host_workdir.iterdir()):
            self._remove_host_workdir_on_init_error = True
            self._copy_container_cwd_to_host_workdir()
        self._run_args.extend(
            [
                "--bind",
                f"{self._host_workdir}:{self._cwd}",
            ]
        )

    def make_repository_read_only(self) -> None:
        """Freeze this phase's prepared repository bind, leaving /tmp writable."""
        if self._host_workdir is None:
            raise ValueError("read-only review requires an isolated repository bind")
        bind = f"{self._host_workdir}:{self._cwd}"
        if bind + ":ro" in self._run_args:
            return
        index = self._run_args.index(bind)
        self._run_args[index] = bind + ":ro"

    def _prepare_masked_paths(self) -> None:
        """Hide image paths behind empty phase-local read-only directories."""

        for value in self._masked_container_paths:
            target = PurePosixPath(value)
            if not target.is_absolute() or target == PurePosixPath("/"):
                raise ValueError(f"masked container path must be absolute: {value}")
            if ".." in target.parts:
                raise ValueError(f"masked container path cannot contain '..': {value}")
            directory = tempfile.TemporaryDirectory(prefix="vibe-apptainer-mask-")
            self._masked_directories.append(directory)
            self._run_args.extend(
                ["--bind", f"{directory.name}:{target.as_posix()}:ro"]
            )

    def _copy_container_cwd_to_host_workdir(self) -> None:
        assert self._host_workdir is not None
        assert self._isolated_home is not None
        archive_path = ".git" if self._host_workdir_git_only else "."
        # A full producer stderr pipe can stop tar before it closes stdout,
        # leaving the extractor blocked waiting for the end of the stream.
        with tempfile.TemporaryFile() as errors:
            source = subprocess.Popen(
                [
                    "apptainer",
                    "exec",
                    "--cleanenv",
                    "--home",
                    f"{self._isolated_home.name}:{self._container_home}",
                    *(["--fakeroot", "--containall", "--no-mount", "cwd"]
                      if self._host_workdir_copy_fakeroot else []),
                    str(self._sif_path),
                    "bash",
                    self._shell_flag,
                    f"cd {shlex.quote(self._cwd)} && tar -cf - {archive_path}",
                ],
                stdout=subprocess.PIPE,
                stderr=errors,
                text=False,
            )
            assert source.stdout is not None
            try:
                target = subprocess.run(
                    ["tar", "-xf", "-", "-C", str(self._host_workdir)],
                    stdin=source.stdout,
                    capture_output=True,
                    check=False,
                )
            finally:
                source.stdout.close()
            source_returncode = source.wait()
            errors.seek(0)
            source_stderr = errors.read(2048)
        if source_returncode != 0 or target.returncode != 0:
            raise FatalError(
                "Failed to initialize Apptainer host workdir from image "
                f"{self._image}: "
                f"source_rc={source_returncode} target_rc={target.returncode} "
                f"source_stderr={source_stderr.decode('utf-8', 'replace')[:500]} "
                f"target_stderr={target.stderr.decode('utf-8', 'replace')[:500]}"
            )

    def _ensure_git_config(self) -> None:
        """Create a temporary gitconfig inside the container that trusts cwd."""
        lines = ["[safe]"]
        for directory in self._git_safe_dirs:
            lines.append(f"\tdirectory = {directory}")
        content = "\n".join(lines) + "\n"
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        # Create the config file in the same apptainer invocation so it works
        # regardless of whether $HOME is bind-mounted from the host.
        self.execute(
            f"mkdir -p /tmp && echo {shlex.quote(encoded)} | base64 -d > "
            f"{self._git_config_path}",
        )

    def _build_args(
        self,
        cwd: str,
        command: str,
        timeout: int | None,
    ) -> list[str]:
        # Apptainer otherwise inherits the submitting user's environment and
        # binds their home directory.  That lets host-side executables and
        # Python packages (notably ~/.local/bin and ~/.local/lib) override the
        # frozen image, so the same SIF can evaluate differently as the login
        # environment changes.  Keep the image's environment authoritative.
        args: list[str] = ["apptainer", "exec", "--cleanenv"]
        if self._writable_tmpfs:
            args.append("--writable-tmpfs")
        if self._network_disabled:
            args.extend(["--net", "--network", "none"])
        args.extend(self._run_args)
        args.extend(
            [
                "--env",
                f"GIT_CONFIG_GLOBAL={self._git_config_path}",
            ]
        )
        args.append(str(self._sif_path))
        # container_timeout is kept for API compatibility with DockerEnvironment;
        # Apptainer exec does not expose an equivalent flag, so we rely on the
        # subprocess timeout enforced by execute().
        _ = self._container_timeout
        args.extend(
            [
                "bash",
                self._shell_flag,
                f"cd {shlex.quote(cwd)} && {command}",
            ]
        )
        return args

    def execute(
        self,
        command: str,
        cwd: str = "",
        *,
        timeout: int | None = None,
    ) -> dict[str, Any]:
        """Execute a shell command inside the Apptainer container."""
        source_event = None
        if self._source_access_log_path is not None:
            source_event = command_source_decision(
                command,
                prompt_urls=self._source_access_prompt_urls,
            )
        if source_event is not None and source_event["decision"] == "block":
            self._record_source_event(
                source_event,
                command=command,
                executed=False,
                execution_status="blocked",
                returncode=126,
            )
            return source_denial_result(source_event["reason"])
        actual_cwd = cwd or self._cwd
        effective_timeout = timeout if timeout is not None else self._timeout
        if effective_timeout is not None and effective_timeout <= 0:
            effective_timeout = None
        args = self._build_args(actual_cwd, command, effective_timeout)
        try:
            result = subprocess.run(
                args,
                capture_output=True,
                text=True,
                check=False,
                timeout=effective_timeout,
            )
        except FileNotFoundError as exc:
            if source_event is not None:
                self._record_source_event(
                    source_event,
                    command=command,
                    executed=False,
                    execution_status="apptainer_missing",
                    returncode=None,
                )
            raise FatalError(
                "Apptainer CLI not found. "
                "Load the Apptainer module before running, e.g. "
                "'module load tools/Apptainer'."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            if source_event is not None:
                self._record_source_event(
                    source_event,
                    command=command,
                    executed=True,
                    execution_status="timeout",
                    returncode=None,
                )
            raise CommandTimeoutError(command, exc.timeout) from exc

        if source_event is not None:
            self._record_source_event(
                source_event,
                command=command,
                executed=True,
                execution_status="completed",
                returncode=result.returncode,
            )

        return {
            "output": (result.stdout or "") + (result.stderr or ""),
            # Keep the legacy combined stream for mini-swe-agent's interactive
            # observations, while exposing separated authorities to callers
            # that consume machine-readable artifacts.
            "stdout": result.stdout or "",
            "stderr": result.stderr or "",
            "returncode": result.returncode,
        }

    def enable_source_access_audit(
        self,
        *,
        prompt_urls: list[str],
        log_path: Path,
        context: dict[str, Any] | None = None,
    ) -> None:
        """Start auditing subsequent Agent commands.

        Repository-backed phases prepare and sanitize their frozen worktree
        with Host-owned commands before the Agent starts.  Enabling the audit
        only after that boundary prevents Host setup from being attributed to
        the Agent while preserving the same policy for every Agent command.
        """
        self._source_access_prompt_urls = frozenset(
            canonical_http_url(value) for value in prompt_urls
        )
        self._source_access_log_path = Path(log_path)
        self._source_access_context = dict(context or {})
        self._source_access_event_index = 0

    def _record_source_event(
        self,
        event: dict[str, Any],
        *,
        command: str,
        executed: bool,
        execution_status: str,
        returncode: int | None,
    ) -> None:
        if self._source_access_log_path is None:
            return
        self._source_access_event_index += 1
        record = {
            **self._source_access_context,
            **event,
            "event_index": self._source_access_event_index,
            "executed": executed,
            "execution_status": execution_status,
            "returncode": returncode,
        }
        append_source_access_event(
            self._source_access_log_path,
            record,
            command=command,
        )

    def get_template_vars(self) -> dict[str, Any]:
        """Return template variables for prompt rendering."""
        return {"cwd": self._cwd}

    def cleanup(self) -> None:
        """Release the capacity-window slot.

        Apptainer exec containers are ephemeral; there is no persistent
        container or overlay to remove.
        """
        if self._lease is not None:
            self._lease.__exit__(None, None, None)
            self._lease = None
        if self._isolated_home is not None:
            self._isolated_home.cleanup()
            self._isolated_home = None
        if self._isolated_tmp is not None:
            self._isolated_tmp.cleanup()
            self._isolated_tmp = None
        for directory in self._masked_directories:
            directory.cleanup()
        self._masked_directories.clear()
