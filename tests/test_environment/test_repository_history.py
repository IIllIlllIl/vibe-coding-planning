from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest

from src.exceptions import FatalError
from src.environment.repository_history import (
    REPOSITORY_HISTORY_POLICY,
    RepositoryHistoryCache,
    install_repository_history_bundle,
    repository_history_key,
)


class LocalEnvironment:
    def __init__(self, repository: Path) -> None:
        self.repository = repository

    def execute(self, command: str, timeout: int | None = None) -> dict:
        result = subprocess.run(
            ["bash", "-lc", command],
            cwd=self.repository,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        return {
            "returncode": result.returncode,
            "output": result.stdout + result.stderr,
        }


def _git(repository: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _commit(repository: Path, date: str, message: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    subprocess.run(
        ["git", "commit", "-qam", message],
        cwd=repository,
        capture_output=True,
        text=True,
        check=True,
        env=env,
    )
    return _git(repository, "rev-parse", "HEAD")


@pytest.mark.parametrize("git_only", [False, True])
def test_cached_bundle_exposes_base_ancestors_but_not_future_history(
    tmp_path: Path,
    monkeypatch,
    git_only: bool,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-q")
    _git(source, "config", "user.email", "test@example.invalid")
    _git(source, "config", "user.name", "Test")
    (source / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (source / "tracked.txt").write_text("ancestor\n", encoding="utf-8")
    _git(source, "add", ".gitignore", "tracked.txt")
    ancestor = _commit(source, "2000-01-01T00:00:00Z", "ancestor")
    (source / "tracked.txt").write_text("base\n", encoding="utf-8")
    base = _commit(source, "2000-01-02T00:00:00Z", "base")
    (source / "tracked.txt").write_text("future\n", encoding="utf-8")
    future = _commit(source, "2000-01-03T00:00:00Z", "future")
    (source / "ignored.txt").write_text("image setup\n", encoding="utf-8")

    # The production Aion worker starts outside a Git repository.  Keeping
    # this cwd outside ``source`` catches accidental reliance on the host
    # process being inside some unrelated repository.
    monkeypatch.chdir(tmp_path)
    cache = RepositoryHistoryCache(tmp_path / "cache")
    build_repository = source
    if git_only:
        build_repository = tmp_path / "git-only"
        shutil.copytree(source / ".git", build_repository / ".git")
    bundle, manifest = cache.ensure(
        env=LocalEnvironment(build_repository),
        repository_dir=build_repository,
        sif_sha256="a" * 64,
        base_commit=base,
        instance_id="repo__repo-1",
        timeout=30,
    )

    assert manifest["policy"] == REPOSITORY_HISTORY_POLICY
    assert manifest["pack_limits"]["threads"] == 1
    assert cache.validate(sif_sha256="a" * 64, base_commit=base) is not None
    assert _git(source, "rev-parse", "HEAD") == future
    assert (source / "tracked.txt").read_text(encoding="utf-8") == "future\n"

    target = tmp_path / "target"
    shutil.copytree(source, target)
    evidence = install_repository_history_bundle(
        repository_dir=target,
        bundle=bundle,
        base_commit=base,
    )

    assert evidence["policy"] == REPOSITORY_HISTORY_POLICY
    assert evidence["checks"][0] == {
        "operation": "detach_stale_submodule_gitfiles",
        "detached": [],
    }
    assert evidence["checks"][1]["command"][-2:] == ["--mixed", base]
    assert not any(
        check["command"][-2:] == ["--hard", base]
        for check in evidence["checks"]
        if "command" in check
    )
    assert any(
        "checkout-index" in check["command"] for check in evidence["checks"]
        if "command" in check
    )
    assert _git(target, "rev-parse", "HEAD") == base
    assert _git(target, "cat-file", "-t", ancestor) == "commit"
    missing = subprocess.run(
        ["git", "cat-file", "-e", f"{future}^{{commit}}"],
        cwd=target,
        capture_output=True,
        check=False,
    )
    assert missing.returncode != 0
    assert (target / "ignored.txt").read_text(encoding="utf-8") == "image setup\n"
    assert _git(target, "status", "--porcelain=v1", "--untracked-files=all") == ""


def test_install_preserves_only_reachable_shallow_boundaries(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-q")
    _git(source, "config", "user.email", "test@example.invalid")
    _git(source, "config", "user.name", "Test")
    (source / "tracked.txt").touch()
    _git(source, "add", "tracked.txt")
    commits = []
    for day, text in enumerate(("root", "ancestor", "base", "future"), start=1):
        (source / "tracked.txt").write_text(text, encoding="utf-8")
        commits.append(_commit(source, f"2000-01-0{day}T00:00:00Z", text))
    _, ancestor, base, future = commits
    workspace = tmp_path / "workspace"
    _git(tmp_path, "clone", "--quiet", "--depth=3", source.as_uri(), str(workspace))
    shallow_file = workspace / ".git" / "shallow"
    shallow_file.write_text(f"{ancestor}\n{future}\n", encoding="ascii")
    bundle, _ = RepositoryHistoryCache(tmp_path / "cache").ensure(
        env=LocalEnvironment(workspace),
        repository_dir=workspace,
        sif_sha256="b" * 64,
        base_commit=base,
        instance_id="repo__repo-2",
        timeout=30,
    )
    install_repository_history_bundle(repository_dir=workspace, bundle=bundle, base_commit=base)

    assert _git(workspace, "rev-list", "HEAD").splitlines() == [base, ancestor]
    assert shallow_file.read_text(encoding="ascii") == f"{ancestor}\n"
    assert (workspace / "tracked.txt").read_text(encoding="utf-8") == "base"


def test_cache_key_binds_policy_sif_and_base() -> None:
    first = repository_history_key(sif_sha256="a" * 64, base_commit="b" * 40)
    assert first == repository_history_key(
        sif_sha256="a" * 64,
        base_commit="b" * 40,
    )
    assert first != repository_history_key(
        sif_sha256="c" * 64,
        base_commit="b" * 40,
    )
    assert first != repository_history_key(
        sif_sha256="a" * 64,
        base_commit="d" * 40,
    )


def test_history_install_detaches_stale_submodule_gitfile(tmp_path: Path) -> None:
    submodule = tmp_path / "submodule"
    submodule.mkdir()
    _git(submodule, "init", "-q")
    _git(submodule, "config", "user.email", "test@example.invalid")
    _git(submodule, "config", "user.name", "Test")
    (submodule / "kept.txt").write_text("checked out source\n", encoding="utf-8")
    _git(submodule, "add", "kept.txt")
    submodule_commit = _commit(submodule, "2000-01-01T00:00:00Z", "submodule")

    source = tmp_path / "source"
    source.mkdir()
    _git(source, "init", "-q")
    _git(source, "config", "user.email", "test@example.invalid")
    _git(source, "config", "user.name", "Test")
    (source / "tracked.txt").write_text("base\n", encoding="utf-8")
    _git(source, "add", "tracked.txt")
    _git(
        source,
        "update-index",
        "--add",
        "--cacheinfo",
        f"160000,{submodule_commit},vendor",
    )
    base = _commit(source, "2000-01-02T00:00:00Z", "base")
    nested_source = source / "vendor"
    nested_source.mkdir()
    (nested_source / "kept.txt").write_text(
        "checked out source\n", encoding="utf-8"
    )
    (nested_source / ".git").write_text(
        "gitdir: ../.git/modules/vendor\n",
        encoding="utf-8",
    )

    cache = RepositoryHistoryCache(tmp_path / "cache")
    bundle, _ = cache.ensure(
        env=LocalEnvironment(source),
        repository_dir=source,
        sif_sha256="a" * 64,
        base_commit=base,
        instance_id="repo__repo-1",
        timeout=30,
    )

    target = tmp_path / "target"
    shutil.copytree(source, target)
    nested = target / "vendor"

    evidence = install_repository_history_bundle(
        repository_dir=target,
        bundle=bundle,
        base_commit=base,
    )

    assert evidence["checks"][0] == {
        "operation": "detach_stale_submodule_gitfiles",
        "detached": [
            {
                "marker": "vendor/.git",
                "former_gitdir": "../.git/modules/vendor",
            }
        ],
    }
    assert not (nested / ".git").exists()
    assert (nested / "kept.txt").read_text(encoding="utf-8") == "checked out source\n"


def test_history_install_failure_keeps_diagnostic_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = tmp_path / "repository"
    (repository / ".git").mkdir(parents=True)
    (tmp_path / ".repository.history-install" / ".git").mkdir(parents=True)
    bundle = tmp_path / "history.bundle"
    bundle.write_text("bundle", encoding="utf-8")
    outputs = iter(
        [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 1, "progress\n" * 200 + "fatal: disk quota\n", ""),
        ]
    )
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: next(outputs))
    monkeypatch.setattr(shutil, "move", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(shutil, "rmtree", lambda *_args, **_kwargs: None)

    with pytest.raises(FatalError, match="fatal: disk quota"):
        install_repository_history_bundle(
            repository_dir=repository,
            bundle=bundle,
            base_commit="a" * 40,
        )
