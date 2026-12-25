## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
import subprocess
from pathlib import Path

## third-party
import pytest

## local
from git_helpers.commands import git_branches
from git_helpers.commands import git_sync
from git_helpers.commands import git_worktrees
from vtests import helpers as vtest_helpers

##
## === HELPERS
##


def worktree_path_for(
    repo_dir: Path,
    branch_name: str,
) -> Path:
    """Return the expected default worktree path for a branch (sibling of repo_dir)."""
    branch_slug = branch_name.replace("/", "-")
    return repo_dir.parent / f"{repo_dir.name}-worktrees" / branch_slug


##
## === create-worktree
##


def test_create_worktree_creates_directory(
    make_repo_: Path,
) -> None:
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    assert worktree_path_for(make_repo_, "feature").is_dir()


def test_create_worktree_in_submodule_puts_worktree_beside_submodule_checkout(
    make_repo_with_submodule: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parent_dir, submodule_checkout_path = make_repo_with_submodule
    monkeypatch.chdir(submodule_checkout_path)
    git_worktrees.cmd_create_worktree(branch_name="add/feature", base="main")
    assert worktree_path_for(submodule_checkout_path, "add/feature").is_dir()
    assert not any((parent_dir / ".git" / "modules").glob("*-worktrees"))


def test_create_worktree_sets_upstream_when_remote_branch_exists(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    ## push without -u so the local branch has no upstream yet
    vtest_helpers.git(["push", "origin", "feature"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    assert vtest_helpers.upstream_of(repo_dir, "feature") == ""
    git_worktrees.cmd_create_worktree(branch_name="feature")
    assert vtest_helpers.upstream_of(repo_dir, "feature") == "origin/feature"


def test_create_worktree_no_upstream_when_remote_branch_missing(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    assert vtest_helpers.upstream_of(repo_dir, "feature") == ""


def test_create_worktree_no_upstream_when_no_remote(
    make_repo_: Path,
) -> None:
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    assert vtest_helpers.upstream_of(make_repo_, "feature") == ""


def test_create_worktree_with_base_creates_new_branch(
    make_repo_: Path,
) -> None:
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="main",
    )
    assert worktree_path_for(make_repo_, "feature").is_dir()
    assert "feature" in vtest_helpers.local_branches(make_repo_)


def test_create_worktree_with_base_does_not_switch_current_checkout(
    make_repo_: Path,
) -> None:
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="main",
    )
    ## the base clone this command was run from must stay on its original branch
    result = vtest_helpers.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=make_repo_)
    assert result.stdout.strip() == "main"


def test_create_worktree_with_base_does_not_track_remote_base_ref(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## base is remote-qualified; without --no-track, git would auto-track it,
    ## which is wrong: the new branch should track its own remote counterpart
    ## once pushed, not the ref it was branched from
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="origin/main",
    )
    assert vtest_helpers.upstream_of(repo_dir, "feature") == ""


def test_create_worktree_with_base_then_push_sets_correct_upstream(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## a --base-created branch starts untracked (see test above); pushing from
    ## inside its worktree must still land it on origin/<branch_name>, not the
    ## base it was forked from
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="origin/main",
    )
    worktree_path = worktree_path_for(repo_dir, "feature")
    monkeypatch.chdir(worktree_path)
    git_sync.cmd_push(extra_args=[])
    assert vtest_helpers.upstream_of(worktree_path, "feature") == "origin/feature"


def test_create_worktree_with_base_fails_when_branch_already_exists(
    make_repo_: Path,
) -> None:
    vtest_helpers.git(["branch", "feature"], cwd=make_repo_)
    with pytest.raises(subprocess.CalledProcessError):
        git_worktrees.cmd_create_worktree(
            branch_name="feature",
            base="main",
        )


##
## === remove-worktree
##


def test_remove_worktree_removes_directory(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    worktree_path = worktree_path_for(repo_dir, "feature")
    assert worktree_path.is_dir()
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    assert not worktree_path.exists()


def test_remove_worktree_deletes_branch_when_merged(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## branch has no commits beyond main, so -d succeeds
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    assert "feature" not in vtest_helpers.local_branches(repo_dir)


def test_remove_worktree_force_deletes_when_remote_branch_gone(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## create a branch with commits, push it, then simulate post-squash-merge
    ## cleanup by deleting the remote branch without merging into local main
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="feature work")
    vtest_helpers.git(["push", "-u", "origin", "feature"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    ## delete the remote branch (as GitHub does after a squash merge)
    vtest_helpers.git(["push", "origin", "--delete", "feature"], cwd=repo_dir)
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    assert "feature" not in vtest_helpers.local_branches(repo_dir)


def test_remove_worktree_keeps_branch_when_remote_still_exists(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## push an initial commit so the remote branch exists, then make a second
    ## commit that is NOT pushed — git's -d refuses because the local branch is
    ## ahead of its upstream, so the branch must be kept while the remote is live
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="pushed work")
    vtest_helpers.git(["push", "-u", "origin", "feature"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="unpushed work")
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    git_worktrees.cmd_create_worktree(branch_name="feature")
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    worktree_path = worktree_path_for(repo_dir, "feature")
    assert not worktree_path.exists()
    assert "feature" in vtest_helpers.local_branches(repo_dir)


def test_remove_worktree_keeps_unmerged_branch_that_was_never_pushed(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## no remote branch exists, but only because the work was never pushed; its commits live nowhere else
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="main",
    )
    worktree_path = worktree_path_for(repo_dir, "feature")
    vtest_helpers.make_commit(worktree_path, msg="unpushed work")
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    assert not worktree_path.exists()
    assert "feature" in vtest_helpers.local_branches(repo_dir)


def test_remove_worktree_deletes_squash_merged_branch_that_was_never_pushed(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="main",
    )
    worktree_path = worktree_path_for(repo_dir, "feature")
    vtest_helpers.make_commit(worktree_path, msg="feature work", filename="feature.txt")
    ## main moves first, so the squash commit differs from the branch tip and `git branch -d` refuses
    vtest_helpers.make_commit(repo_dir, msg="main work", filename="main.txt")
    git_branches.cmd_squash_merge(branch_name="feature")
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    assert "feature" not in vtest_helpers.local_branches(repo_dir)


def test_remove_worktree_deletes_squash_merged_branch_without_remote(
    make_repo_: Path,
) -> None:
    git_worktrees.cmd_create_worktree(
        branch_name="feature",
        base="main",
    )
    worktree_path = worktree_path_for(make_repo_, "feature")
    vtest_helpers.make_commit(worktree_path, msg="feature work", filename="feature.txt")
    ## main moves first, so the squash commit differs from the branch tip and `git branch -d` refuses
    vtest_helpers.make_commit(make_repo_, msg="main work", filename="main.txt")
    git_branches.cmd_squash_merge(branch_name="feature")
    git_worktrees.cmd_remove_worktree(branch_name="feature")
    assert "feature" not in vtest_helpers.local_branches(make_repo_)


def test_remove_worktree_fails_when_no_worktree_found(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    with pytest.raises(SystemExit):
        git_worktrees.cmd_remove_worktree(branch_name="nonexistent-branch")


##
## === prune-worktrees
##


def test_prune_worktrees_deletes_only_the_squash_merged_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.make_gone_branch(repo_dir, "squashed", squash_into_main=True)
    vtest_helpers.make_gone_branch(repo_dir, "closed-unmerged", squash_into_main=False)
    ## create-worktree would look for the deleted remote branch, so add the worktrees directly
    for branch_name in ["squashed", "closed-unmerged"]:
        worktree_path = worktree_path_for(repo_dir, branch_name)
        vtest_helpers.git(["worktree", "add", str(worktree_path), branch_name], cwd=repo_dir)
    git_worktrees.cmd_prune_worktrees()
    assert not worktree_path_for(repo_dir, "squashed").exists()
    assert not worktree_path_for(repo_dir, "closed-unmerged").exists()
    assert sorted(vtest_helpers.local_branches(repo_dir)) == ["closed-unmerged", "main"]


##
## === rename-branch
##


def test_rename_branch_renames_branch(
    make_repo_: Path,
) -> None:
    vtest_helpers.git(["checkout", "-b", "old-name"], cwd=make_repo_)
    git_worktrees.cmd_rename_branch(new_name="new-name")
    assert "new-name" in vtest_helpers.local_branches(make_repo_)
    assert "old-name" not in vtest_helpers.local_branches(make_repo_)


def test_rename_branch_moves_worktree_directory(
    make_repo_: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vtest_helpers.git(["checkout", "-b", "old/name"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    git_worktrees.cmd_create_worktree(branch_name="old/name")
    old_worktree_path = worktree_path_for(make_repo_, "old/name")
    assert old_worktree_path.is_dir()
    ## rename-branch operates on the current branch; switch cwd into the linked
    ## worktree (old/name is already checked out there, so checkout from main fails)
    monkeypatch.chdir(old_worktree_path)
    git_worktrees.cmd_rename_branch(new_name="new/name")
    new_worktree_path = worktree_path_for(make_repo_, "new/name")
    assert not old_worktree_path.exists()
    assert new_worktree_path.is_dir()


def test_rename_branch_relinks_worktree(
    make_repo_: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vtest_helpers.git(["checkout", "-b", "old/name"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    git_worktrees.cmd_create_worktree(branch_name="old/name")
    old_worktree_path = worktree_path_for(make_repo_, "old/name")
    monkeypatch.chdir(old_worktree_path)
    git_worktrees.cmd_rename_branch(new_name="new/name")
    new_worktree_path = worktree_path_for(make_repo_, "new/name")
    ## verify git sees the worktree correctly after repair
    result = vtest_helpers.git(["worktree", "list", "--porcelain"], cwd=make_repo_)
    assert str(new_worktree_path) in result.stdout


def test_rename_branch_relinks_submodules(
    make_repo_: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ## git refuses local-path submodule clones unless the file protocol is allowed
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "protocol.file.allow")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "always")
    submodule_source = tmp_path / "submodule_source"
    submodule_source.mkdir()
    vtest_helpers.git(["init", "-b", "main"], cwd=submodule_source)
    for key, val in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", key, val], cwd=submodule_source)
    vtest_helpers.make_commit(submodule_source, msg="init")
    vtest_helpers.git(["submodule", "add", str(submodule_source), "extern/library"], cwd=make_repo_)
    vtest_helpers.git(["commit", "-m", "add submodule"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "-b", "old/name"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    git_worktrees.cmd_create_worktree(branch_name="old/name")
    old_worktree_path = worktree_path_for(make_repo_, "old/name")
    monkeypatch.chdir(old_worktree_path)
    git_worktrees.cmd_rename_branch(new_name="new/name")
    new_worktree_path = worktree_path_for(make_repo_, "new/name")
    ## status recurses into submodules, so it fails if a submodule still points at the old path
    vtest_helpers.git(["status"], cwd=new_worktree_path)
    submodule_checkout_path = new_worktree_path / "extern" / "library"
    result = vtest_helpers.git(["rev-parse", "--show-toplevel"], cwd=submodule_checkout_path)
    assert Path(result.stdout.strip()).resolve() == submodule_checkout_path.resolve()


def test_rename_branch_moves_worktree_in_submodule(
    make_repo_with_submodule: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, submodule_checkout_path = make_repo_with_submodule
    monkeypatch.chdir(submodule_checkout_path)
    git_worktrees.cmd_create_worktree(branch_name="old/name", base="main")
    old_worktree_path = worktree_path_for(submodule_checkout_path, "old/name")
    monkeypatch.chdir(old_worktree_path)
    git_worktrees.cmd_rename_branch(new_name="new/name")
    new_worktree_path = worktree_path_for(submodule_checkout_path, "new/name")
    assert not old_worktree_path.exists()
    assert new_worktree_path.is_dir()
    vtest_helpers.git(["status"], cwd=new_worktree_path)


def test_rename_branch_leaves_worktree_outside_layout_in_place(
    make_repo_: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    custom_worktree_path = tmp_path / "elsewhere" / "my-worktree"
    vtest_helpers.git(["worktree", "add", "-b", "old/name", str(custom_worktree_path)], cwd=make_repo_)
    monkeypatch.chdir(custom_worktree_path)
    git_worktrees.cmd_rename_branch(new_name="new/name")
    assert "new/name" in vtest_helpers.local_branches(make_repo_)
    assert custom_worktree_path.is_dir()
    assert not worktree_path_for(make_repo_, "new/name").exists()
    result = vtest_helpers.git(["worktree", "list", "--porcelain"], cwd=make_repo_)
    assert f"worktree {custom_worktree_path}\n" in result.stdout
    assert "branch refs/heads/new/name" in result.stdout


def test_rename_branch_aborts_when_target_path_exists(
    make_repo_: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vtest_helpers.git(["checkout", "-b", "old/name"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    git_worktrees.cmd_create_worktree(branch_name="old/name")
    old_worktree_path = worktree_path_for(make_repo_, "old/name")
    ## pre-create the target path to trigger the pre-flight check
    target = worktree_path_for(make_repo_, "new/name")
    target.mkdir(parents=True)
    monkeypatch.chdir(old_worktree_path)
    with pytest.raises(SystemExit):
        git_worktrees.cmd_rename_branch(new_name="new/name")
    ## branch must be unchanged
    assert "old/name" in vtest_helpers.local_branches(make_repo_)


## } SCRIPT
