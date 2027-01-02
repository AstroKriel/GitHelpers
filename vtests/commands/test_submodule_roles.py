## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## personal
from huginn import manage_cli

## local
from git_helpers import user_interface
from git_helpers.commands import git_submodules
from vtests import helpers as vtest_helpers

##
## === HELPERS
##


def _make_remote(
    base_dir: Path,
    *,
    name: str,
) -> Path:
    """Make a bare remote with one commit on main, and a clone of it at `<name>_work` to push more from."""
    remote_dir = base_dir / f"{name}.git"
    vtest_helpers.git(["init", "--bare", "-b", "main", str(remote_dir)], cwd=base_dir)
    work_dir = base_dir / f"{name}_work"
    vtest_helpers.git(["clone", str(remote_dir), str(work_dir)], cwd=base_dir)
    vtest_helpers.make_commit(work_dir, msg=f"{name} init")
    vtest_helpers.git(["push", "-u", "origin", "main"], cwd=work_dir)
    return remote_dir


def _push_new_commit(
    base_dir: Path,
    *,
    name: str,
) -> str:
    work_dir = base_dir / f"{name}_work"
    vtest_helpers.make_commit(work_dir, msg=f"{name} update")
    vtest_helpers.git(["push"], cwd=work_dir)
    return _full_hash(work_dir)


def _full_hash(
    repo_dir: Path,
    revision: str = "HEAD",
) -> str:
    return vtest_helpers.git(["rev-parse", revision], cwd=repo_dir).stdout.strip()


def _add_listed_submodule(
    repo_dir: Path,
    *,
    remote_dir: Path,
    name: str,
    settings: dict[str, str],
) -> None:
    """Add a submodule with plain git, so that a test does not depend on add-submodule."""
    vtest_helpers.git(["submodule", "add", str(remote_dir), name], cwd=repo_dir)
    for setting, value in settings.items():
        vtest_helpers.git(["config", "-f", ".gitmodules", f"submodule.{name}.{setting}", value], cwd=repo_dir)
    vtest_helpers.git(["add", ".gitmodules", name], cwd=repo_dir)
    vtest_helpers.git(["commit", "-m", f"add {name}"], cwd=repo_dir)


@pytest.fixture
def base_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """An empty folder where git may clone local paths, with an identity that also holds inside submodules."""
    git_config = {
        "protocol.file.allow": "always",
        **vtest_helpers.GIT_USER,
    }
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(len(git_config)))
    for config_index, (key, value) in enumerate(git_config.items()):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{config_index}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{config_index}", value)
    return tmp_path


@pytest.fixture
def workspace(
    base_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """
    A clone of a repo `top` with the bookmark `mid` and the pin `pin`; `mid` has the bookmark `leaf` and the pin `dep`.

    Every submodule is in detached HEAD, which is how a fresh clone leaves them.
    """
    for name in ["leaf", "dep", "pin", "mid", "top"]:
        _make_remote(base_dir, name=name)
    mid_dir = base_dir / "mid_work"
    _add_listed_submodule(mid_dir, remote_dir=base_dir / "leaf.git", name="leaf", settings={"branch": "main"})
    _add_listed_submodule(mid_dir, remote_dir=base_dir / "dep.git", name="dep", settings={})
    vtest_helpers.git(["push"], cwd=mid_dir)
    top_dir = base_dir / "top_work"
    _add_listed_submodule(top_dir, remote_dir=base_dir / "mid.git", name="mid", settings={"branch": "main"})
    _add_listed_submodule(top_dir, remote_dir=base_dir / "pin.git", name="pin", settings={})
    vtest_helpers.git(["push"], cwd=top_dir)
    clone_dir = base_dir / "workspace"
    vtest_helpers.git(["clone", "--recurse-submodules", str(base_dir / "top.git"), str(clone_dir)], cwd=base_dir)
    monkeypatch.chdir(clone_dir)
    return clone_dir


##
## === cmd_update_submodules
##


def test_update_moves_bookmarks_at_every_level_onto_their_branch(
    base_dir: Path,
    workspace: Path,
) -> None:
    leaf_hash = _push_new_commit(base_dir, name="leaf")
    mid_hash = _push_new_commit(base_dir, name="mid")
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid") == mid_hash
    assert _full_hash(workspace / "mid/leaf") == leaf_hash
    for path in ["mid", "mid/leaf"]:
        branch_name = vtest_helpers.git(["branch", "--show-current"], cwd=workspace / path).stdout.strip()
        assert branch_name == "main"


def test_update_leaves_pins_at_their_version(
    base_dir: Path,
    workspace: Path,
) -> None:
    pin_hash = _full_hash(workspace / "pin")
    dep_hash = _full_hash(workspace / "mid/dep")
    assert _push_new_commit(base_dir, name="pin") != pin_hash
    assert _push_new_commit(base_dir, name="dep") != dep_hash
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "pin") == pin_hash
    assert _full_hash(workspace / "mid/dep") == dep_hash


def test_update_moves_a_pin_when_the_repo_that_pins_it_asks_for_a_new_version(
    base_dir: Path,
    workspace: Path,
) -> None:
    dep_hash = _push_new_commit(base_dir, name="dep")
    mid_dir = base_dir / "mid_work"
    vtest_helpers.git(["pull"], cwd=mid_dir / "dep")
    vtest_helpers.git(["commit", "-am", "move dep"], cwd=mid_dir)
    vtest_helpers.git(["push"], cwd=mid_dir)
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid/dep") == dep_hash


def test_update_keeps_a_pin_that_is_being_moved_by_hand(
    base_dir: Path,
    workspace: Path,
) -> None:
    dep_hash = _push_new_commit(base_dir, name="dep")
    vtest_helpers.git(["fetch"], cwd=workspace / "mid/dep")
    vtest_helpers.git(["checkout", dep_hash], cwd=workspace / "mid/dep")
    _push_new_commit(base_dir, name="mid")
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid/dep") == dep_hash


def test_update_leaves_work_on_another_branch_alone(
    base_dir: Path,
    workspace: Path,
) -> None:
    vtest_helpers.git(["switch", "-c", "feature"], cwd=workspace / "mid")
    mid_hash = _full_hash(workspace / "mid")
    _push_new_commit(base_dir, name="mid")
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid") == mid_hash


def test_update_keeps_a_detached_commit_that_is_not_on_the_remote(
    workspace: Path,
) -> None:
    vtest_helpers.make_commit(workspace / "mid", msg="unpublished")
    mid_hash = _full_hash(workspace / "mid")
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid") == mid_hash


def test_update_carries_on_past_a_failure_and_then_exits_with_an_error(
    base_dir: Path,
    workspace: Path,
) -> None:
    (base_dir / "mid.git").rename(base_dir / "moved.git")
    leaf_hash = _push_new_commit(base_dir, name="leaf")
    with pytest.raises(SystemExit):
        git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid/leaf") == leaf_hash


def test_update_does_not_combine_diverged_work(
    base_dir: Path,
    workspace: Path,
) -> None:
    vtest_helpers.git(["switch", "main"], cwd=workspace / "mid")
    vtest_helpers.make_commit(workspace / "mid", msg="local", filename="local.txt")
    mid_hash = _full_hash(workspace / "mid")
    _push_new_commit(base_dir, name="mid")
    with pytest.raises(SystemExit):
        git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid") == mid_hash


##
## === cmd_record_submodules
##


def test_record_commits_the_innermost_repo_first(
    base_dir: Path,
    workspace: Path,
) -> None:
    leaf_hash = _push_new_commit(base_dir, name="leaf")
    git_submodules.cmd_update_submodules()
    git_submodules.cmd_record_submodules()
    assert _full_hash(workspace / "mid", "HEAD:leaf") == leaf_hash
    assert _full_hash(workspace, "HEAD:mid") == _full_hash(workspace / "mid")
    assert vtest_helpers.git(["status", "--porcelain"], cwd=workspace).stdout == ""


def test_record_leaves_a_moved_pin_for_the_user_to_commit(
    base_dir: Path,
    workspace: Path,
) -> None:
    pin_hash = _push_new_commit(base_dir, name="pin")
    vtest_helpers.git(["fetch"], cwd=workspace / "pin")
    vtest_helpers.git(["checkout", pin_hash], cwd=workspace / "pin")
    git_submodules.cmd_record_submodules()
    assert _full_hash(workspace, "HEAD:pin") != pin_hash


def test_record_does_not_move_a_bookmark_backwards(
    base_dir: Path,
    workspace: Path,
) -> None:
    _push_new_commit(base_dir, name="mid")
    git_submodules.cmd_update_submodules()
    git_submodules.cmd_record_submodules()
    recorded_hash = _full_hash(workspace, "HEAD:mid")
    vtest_helpers.git(["reset", "--hard", "HEAD~1"], cwd=workspace / "mid")
    git_submodules.cmd_record_submodules()
    assert _full_hash(workspace, "HEAD:mid") == recorded_hash


@pytest.mark.parametrize("blocker", ["feature branch", "staged file", "detached parent"])
def test_record_commits_nothing_when_it_could_sweep_up_other_work(
    workspace: Path,
    blocker: str,
) -> None:
    git_submodules.cmd_update_submodules()
    vtest_helpers.make_commit(workspace / "mid", msg="mid work")
    if blocker == "feature branch":
        vtest_helpers.git(["switch", "-c", "feature"], cwd=workspace / "mid")
    elif blocker == "staged file":
        (workspace / "other.txt").write_text("other")
        vtest_helpers.git(["add", "other.txt"], cwd=workspace)
    else:
        vtest_helpers.git(["switch", "--detach"], cwd=workspace)
    hash_before = _full_hash(workspace)
    git_submodules.cmd_record_submodules()
    assert _full_hash(workspace) == hash_before


def test_record_sees_a_submodule_that_is_hidden_with_ignore_all(
    workspace: Path,
) -> None:
    vtest_helpers.git(["config", "-f", ".gitmodules", "submodule.mid.ignore", "all"], cwd=workspace)
    vtest_helpers.git(["commit", "-am", "ignore mid"], cwd=workspace)
    git_submodules.cmd_update_submodules()
    vtest_helpers.make_commit(workspace / "mid", msg="mid work")
    git_submodules.cmd_record_submodules()
    assert _full_hash(workspace, "HEAD:mid") == _full_hash(workspace / "mid")


##
## === cmd_add_submodule
##


def test_add_pinned_and_private_stores_no_branch_and_a_clone_skips_it(
    base_dir: Path,
    make_repo_: Path,
) -> None:
    remote_dir = _make_remote(base_dir, name="dep")
    git_submodules.cmd_add_submodule(
        url=str(remote_dir),
        name="dep",
        pinned=True,
        private=True,
    )
    settings = (make_repo_ / ".gitmodules").read_text()
    assert "branch" not in settings
    vtest_helpers.git(["clone", "--recurse-submodules", str(make_repo_), "clone"], cwd=base_dir)
    assert list((base_dir / "clone/dep").iterdir()) == []


def test_add_refuses_a_pin_with_a_branch(
    make_repo_: Path,
) -> None:
    with pytest.raises(SystemExit):
        git_submodules.cmd_add_submodule(
            url="unused",
            name="dep",
            branch="main",
            pinned=True,
        )


@pytest.mark.parametrize(
    ("parent_url", "url", "expected_url"),
    [
        ("https://github.com/Me/Top.git", "git@github.com:me/Dep.git", "../Dep.git"),
        ("git@github.com:Me/Top.git", "https://github.com/Me/Dep", "../Dep"),
        ("ssh://git@github.com/Me/Top.git", "https://github.com/Me/Dep.git", "../Dep.git"),
        ("git@github.com:Me/Top.git", "git@github.com:Other/Dep.git", "git@github.com:Other/Dep.git"),
        ("git@github.com:Me/Top.git", "git@gitlab.com:Me/Dep.git", "git@gitlab.com:Me/Dep.git"),
        ("/local/Me/Top.git", "/local/Me/Dep.git", "/local/Me/Dep.git"),
    ],
)
def test_add_shortens_the_address_of_a_repo_with_the_same_owner(
    make_repo_: Path,
    parent_url: str,
    url: str,
    expected_url: str,
) -> None:
    vtest_helpers.git(["remote", "add", "origin", parent_url], cwd=make_repo_)
    assert git_submodules._shorten_url_for_same_owner(url) == expected_url


##
## === cmd_mark_submodule_private AND cmd_mark_submodule_public
##


def test_mark_private_then_public_changes_what_a_clone_fills(
    base_dir: Path,
    workspace: Path,
) -> None:
    settings_before = (workspace / ".gitmodules").read_text()
    git_submodules.cmd_mark_submodule_private(path="mid")
    vtest_helpers.git(["clone", "--recurse-submodules", str(workspace), "private_clone"], cwd=base_dir)
    assert list((base_dir / "private_clone/mid").iterdir()) == []
    git_submodules.cmd_mark_submodule_public(path="mid")
    vtest_helpers.git(["clone", "--recurse-submodules", str(workspace), "public_clone"], cwd=base_dir)
    assert (base_dir / "public_clone/mid/.git").exists()
    assert (workspace / ".gitmodules").read_text() == settings_before


def test_mark_public_also_clears_the_setting_that_a_clone_copied(
    base_dir: Path,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_submodules.cmd_mark_submodule_private(path="mid")
    clone_dir = base_dir / "private_clone"
    vtest_helpers.git(["clone", "--recurse-submodules", str(workspace), str(clone_dir)], cwd=base_dir)
    monkeypatch.chdir(clone_dir)
    git_submodules.cmd_mark_submodule_public(path="mid")
    vtest_helpers.git(["submodule", "update", "--init", "mid"], cwd=clone_dir)
    assert (clone_dir / "mid/.git").exists()


def test_mark_private_keeps_a_filled_folder_that_update_still_moves(
    base_dir: Path,
    workspace: Path,
) -> None:
    git_submodules.cmd_mark_submodule_private(path="mid")
    mid_hash = _push_new_commit(base_dir, name="mid")
    git_submodules.cmd_update_submodules()
    assert _full_hash(workspace / "mid") == mid_hash


def test_mark_private_commits_only_gitmodules(
    workspace: Path,
) -> None:
    (workspace / "other.txt").write_text("other")
    vtest_helpers.git(["add", "other.txt"], cwd=workspace)
    git_submodules.cmd_mark_submodule_private(path="mid")
    changed = vtest_helpers.git(["show", "--name-only", "--format="], cwd=workspace).stdout.split()
    assert changed == [".gitmodules"]


def test_mark_refuses_an_unknown_path_and_uncommitted_edits(
    workspace: Path,
) -> None:
    with pytest.raises(SystemExit):
        git_submodules.cmd_mark_submodule_private(path="nothing")
    with (workspace / ".gitmodules").open("a") as gitmodules_file:
        gitmodules_file.write("# edit\n")
    with pytest.raises(SystemExit):
        git_submodules.cmd_mark_submodule_private(path="mid")


##
## === DRY RUN
##


@pytest.mark.parametrize(
    "cmd_argv",
    [
        ["update-submodules"],
        ["record-submodules"],
        ["mark-submodule-private", "mid"],
    ],
)
def test_dry_run_changes_nothing(
    base_dir: Path,
    workspace: Path,
    cmd_argv: list[str],
) -> None:
    vtest_helpers.git(["switch", "main"], cwd=workspace / "mid")
    vtest_helpers.make_commit(workspace / "mid", msg="mid work")
    _push_new_commit(base_dir, name="leaf")
    hashes_before = [_full_hash(workspace / path) for path in [".", "mid", "mid/leaf"]]
    manage_cli.run_cli(
        command_line_tool=user_interface.COMMAND_LINE_TOOL,
        argv=["--dry-run", *cmd_argv],
    )
    assert [_full_hash(workspace / path) for path in [".", "mid", "mid/leaf"]] == hashes_before
    assert vtest_helpers.git(["status", "--porcelain", "--", ".gitmodules"], cwd=workspace).stdout == ""


## } SCRIPT
