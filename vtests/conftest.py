## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## personal
from huginn import _manage_output

## local
from git_helpers import repo_state
from vtests import helpers as vtest_helpers

##
## === FIXTURES
##


@pytest.fixture(autouse=True)
def reset_huginn_state() -> None:
    """Start each test with no log file and every built-in flag off, so no test writes to the real log or inherits a dry run."""
    _manage_output.reset_active_state()
    _manage_output.set_log_file_path(log_file_path=None)


@pytest.fixture(autouse=True)
def reset_repo_state() -> None:
    """Start each test with no cached repo facts, so no test reuses another test's repo."""
    repo_state.reset_state()


@pytest.fixture
def make_repo_(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """A minimal local git repo on main with one commit, no remote."""
    repo_dir = tmp_path / "tmp_repo"
    repo_dir.mkdir()
    vtest_helpers.git(["init", "-b", "main"], cwd=repo_dir)
    for key, val in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", key, val], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="init")
    monkeypatch.chdir(repo_dir)
    return repo_dir


@pytest.fixture
def make_repo_with_remote(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path]:
    """A local repo with a bare remote (origin), one commit pushed to main."""
    ## bare remote — simulates a shared server-side repo
    remote_dir = tmp_path / "remote.git"
    remote_dir.mkdir()
    vtest_helpers.git(["init", "--bare", "-b", "main"], cwd=remote_dir)
    ## local repo wired to the bare remote
    repo_dir = tmp_path / "tmp_repo"
    repo_dir.mkdir()
    vtest_helpers.git(["init", "-b", "main"], cwd=repo_dir)
    for key, val in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", key, val], cwd=repo_dir)
    vtest_helpers.git(["remote", "add", "origin", str(remote_dir)], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="init")
    vtest_helpers.git(["push", "-u", "origin", "main"], cwd=repo_dir)
    monkeypatch.chdir(repo_dir)
    return repo_dir, remote_dir


@pytest.fixture
def sub_remote(
    tmp_path: Path,
) -> Path:
    """A bare sub-repo remote with one commit on main; suitable as a submodule URL."""
    remote_dir = tmp_path / "sub.git"
    remote_dir.mkdir()
    vtest_helpers.git(["init", "--bare", "-b", "main"], cwd=remote_dir)
    ## seed it with a commit via a temp working clone so the remote is non-empty
    work_dir = tmp_path / "sub_seed"
    vtest_helpers.git(["clone", str(remote_dir), str(work_dir)], cwd=tmp_path)
    for key, val in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", key, val], cwd=work_dir)
    vtest_helpers.make_commit(work_dir, msg="sub init")
    vtest_helpers.git(["push", "-u", "origin", "main"], cwd=work_dir)
    return remote_dir


@pytest.fixture
def make_repo_with_submodule(
    sub_remote: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path]:
    """
    Parent repo on main with 'sub' registered as a submodule in detached HEAD.

    origin/HEAD is explicitly set inside the submodule so auto-detection works.
    Returns (parent_dir, sub_dir).
    """
    parent = tmp_path / "parent"
    parent.mkdir()
    vtest_helpers.git(["init", "-b", "main"], cwd=parent)
    for key, val in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", key, val], cwd=parent)
    vtest_helpers.make_commit(parent, msg="parent init")
    ## allow local-path submodule clones — git 2.38+ restricts the file protocol by default.
    ## env vars are inherited by all subprocess calls (including git clone inside submodule add).
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")
    vtest_helpers.git(["submodule", "add", str(sub_remote), "sub"], cwd=parent)
    vtest_helpers.git(["commit", "-m", "add sub submodule"], cwd=parent)
    ## explicitly set origin/HEAD inside the submodule so symbolic-ref detection works
    vtest_helpers.git(["remote", "set-head", "origin", "main"], cwd=parent / "sub")
    ## push a new commit to sub_remote so the submodule is behind origin/main after detaching;
    ## this ensures `git pull` inside cmd_fix_submodule actually advances the pointer
    sub_seed2 = tmp_path / "sub_seed2"
    vtest_helpers.git(["clone", str(sub_remote), str(sub_seed2)], cwd=tmp_path)
    for key, val in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", key, val], cwd=sub_seed2)
    vtest_helpers.make_commit(sub_seed2, msg="sub update")
    vtest_helpers.git(["push"], cwd=sub_seed2)
    ## detach HEAD in the submodule at the old commit — simulates a fresh `git submodule update`
    vtest_helpers.git(["-C", "sub", "checkout", "--detach", "HEAD"], cwd=parent)
    monkeypatch.chdir(parent)
    return parent, parent / "sub"


## } SCRIPT
