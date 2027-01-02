## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## local
from git_helpers.commands import git_submodules
from vtests import helpers as vtest_helpers

##
## === _detect_default_branch_from_local
##


def test_detect_from_local_returns_branch_when_origin_head_is_set(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    _, sub_dir = make_repo_with_submodule
    result = git_submodules._detect_default_branch_from_local(str(sub_dir))
    assert result == "main"


def test_detect_from_local_returns_none_when_origin_head_not_set(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    _, sub_dir = make_repo_with_submodule
    vtest_helpers.git(["remote", "set-head", "origin", "--delete"], cwd=sub_dir)
    result = git_submodules._detect_default_branch_from_local(str(sub_dir))
    assert result is None


##
## === _detect_default_branch_from_url
##


def test_detect_from_url_returns_branch_for_bare_remote(
    sub_remote: Path,
) -> None:
    result = git_submodules._detect_default_branch_from_url(str(sub_remote))
    assert result == "main"


def test_detect_from_url_returns_none_for_nonexistent_remote(
    tmp_path: Path,
) -> None:
    result = git_submodules._detect_default_branch_from_url(str(tmp_path / "does_not_exist"))
    assert result is None


##
## === cmd_fix_submodule
##


def test_fix_submodule_with_explicit_branch_restores_tracked_branch(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    _, sub_dir = make_repo_with_submodule
    git_submodules.cmd_fix_submodule(
        path="sub",
        branch="main",
    )
    branch = vtest_helpers.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=sub_dir).stdout.strip()
    assert branch == "main"


def test_fix_submodule_with_explicit_branch_commits_pointer_in_parent(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    parent, sub_dir = make_repo_with_submodule
    old_hash = vtest_helpers.git(["rev-parse", "HEAD"], cwd=sub_dir).stdout[:7]
    git_submodules.cmd_fix_submodule(
        path="sub",
        branch="main",
    )
    new_hash = vtest_helpers.git(["rev-parse", "HEAD"], cwd=sub_dir).stdout[:7]
    assert old_hash != new_hash
    assert vtest_helpers.current_commit_msg(parent) == f"bump-dep(sub): {old_hash} -> {new_hash}."


def test_fix_submodule_reads_branch_from_gitmodules(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    parent, sub_dir = make_repo_with_submodule
    ## set a non-default branch in .gitmodules and remove origin/HEAD so only .gitmodules can succeed
    vtest_helpers.git(["config", "-f", ".gitmodules", "submodule.sub.branch", "main"], cwd=parent)
    vtest_helpers.git(["remote", "set-head", "origin", "--delete"], cwd=sub_dir)
    git_submodules.cmd_fix_submodule(
        path="sub",
        branch=None,
    )
    branch = vtest_helpers.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=sub_dir).stdout.strip()
    assert branch == "main"


def test_fix_submodule_falls_back_to_origin_head_when_gitmodules_has_no_branch(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    ## fixture's .gitmodules has no branch entry by default — origin/HEAD is the only source
    _, sub_dir = make_repo_with_submodule
    git_submodules.cmd_fix_submodule(
        path="sub",
        branch=None,
    )
    branch = vtest_helpers.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=sub_dir).stdout.strip()
    assert branch == "main"


def test_fix_submodule_exits_when_branch_not_detectable(
    make_repo_with_submodule: tuple[Path, Path],
) -> None:
    ## .gitmodules has no branch entry by default; removing origin/HEAD leaves nothing to detect
    _, sub_dir = make_repo_with_submodule
    vtest_helpers.git(["remote", "set-head", "origin", "--delete"], cwd=sub_dir)
    with pytest.raises(SystemExit):
        git_submodules.cmd_fix_submodule(
            path="sub",
            branch=None,
        )


##
## === cmd_add_submodule
##


def test_add_submodule_with_explicit_branch_creates_directory(
    make_repo_: Path,
    sub_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")
    git_submodules.cmd_add_submodule(
        url=str(sub_remote),
        name="sub",
        branch="main",
    )
    assert (make_repo_ / "sub").is_dir()


def test_add_submodule_with_explicit_branch_writes_gitmodules(
    make_repo_: Path,
    sub_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")
    git_submodules.cmd_add_submodule(
        url=str(sub_remote),
        name="sub",
        branch="main",
    )
    gitmodules = (make_repo_ / ".gitmodules").read_text()
    assert "branch = main" in gitmodules


def test_add_submodule_with_explicit_branch_creates_commit(
    make_repo_: Path,
    sub_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")
    git_submodules.cmd_add_submodule(
        url=str(sub_remote),
        name="sub",
        branch="main",
    )
    msg = vtest_helpers.git(["log", "-1", "--format=%s"], cwd=make_repo_).stdout.strip()
    assert msg == "add-dep(sub): a bookmark on main."


def test_add_submodule_auto_detects_branch_from_remote(
    make_repo_: Path,
    sub_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")
    git_submodules.cmd_add_submodule(
        url=str(sub_remote),
        name="sub",
        branch=None,
    )
    gitmodules = (make_repo_ / ".gitmodules").read_text()
    assert "branch = main" in gitmodules


def test_add_submodule_exits_before_cloning_when_branch_not_detectable(
    make_repo_: Path,
    tmp_path: Path,
) -> None:
    with pytest.raises(SystemExit):
        git_submodules.cmd_add_submodule(
            url=str(tmp_path / "does_not_exist"),
            name="sub",
            branch=None,
        )
    ## the submodule directory must not exist: the command exited before changing anything
    assert not (make_repo_ / "sub").exists()


## } SCRIPT
