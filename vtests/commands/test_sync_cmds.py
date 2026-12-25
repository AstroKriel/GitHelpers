## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## local
from git_helpers.commands import git_sync
from vtests import helpers as vtest_helpers

##
## === sync-branch
##


def test_sync_branch_fails_with_dirty_worktree(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    (repo_dir / "dirty.txt").write_text("uncommitted change")
    vtest_helpers.git(["add", "dirty.txt"], cwd=repo_dir)
    with pytest.raises(SystemExit):
        git_sync.cmd_sync_branch(allow_dirty=False)


def test_sync_branch_proceeds_with_allow_dirty(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    (repo_dir / "dirty.txt").write_text("uncommitted change")
    vtest_helpers.git(["add", "dirty.txt"], cwd=repo_dir)
    ## no remote commits to pull - just verify the dirty check is skipped
    git_sync.cmd_sync_branch(allow_dirty=True)


def test_sync_branch_proceeds_with_untracked_files(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    (repo_dir / "untracked.txt").write_text("not tracked")
    git_sync.cmd_sync_branch(allow_dirty=False)
    assert (repo_dir / "untracked.txt").exists()


def test_sync_branch_pulls_remote_commits(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    ## push new commits from a second clone
    second_dir = repo_dir.parent / "second"
    second_dir.mkdir()
    vtest_helpers.git(["clone", str(remote_dir), str(second_dir)], cwd=repo_dir.parent)
    for key, val in [("user.name", "Test Dummy"), ("user.email", "TestDummy@bla.com")]:
        vtest_helpers.git(["config", key, val], cwd=second_dir)
    vtest_helpers.make_commits(
        second_dir,
        num_commits=2,
        prefix="remote commit",
    )
    vtest_helpers.git(["push"], cwd=second_dir)
    ## sync should bring those commits into the local repo
    commit_hash_before = vtest_helpers.head_commit_hash(repo_dir)
    git_sync.cmd_sync_branch(allow_dirty=False)
    commit_hash_after = vtest_helpers.head_commit_hash(repo_dir)
    assert commit_hash_before != commit_hash_after


def test_sync_branch_with_explicit_base(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## create a feature branch with some commits
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    vtest_helpers.make_commits(
        repo_dir,
        num_commits=2,
        prefix="feature",
    )
    vtest_helpers.git(["push", "-u", "origin", "feature"], cwd=repo_dir)
    ## add commits to main on remote
    second_dir = repo_dir.parent / "second"
    second_dir.mkdir()
    vtest_helpers.git(["clone", str(repo_dir.parent / "remote.git"), str(second_dir)], cwd=repo_dir.parent)
    for key, val in [("user.name", "Test Dummy"), ("user.email", "TestDummy@bla.com")]:
        vtest_helpers.git(["config", key, val], cwd=second_dir)
    vtest_helpers.make_commit(
        second_dir,
        msg="main update",
        filename=".main_counter",
    )
    vtest_helpers.git(["push"], cwd=second_dir)
    ## sync feature branch against origin/main
    git_sync.cmd_sync_branch(
        base_name="origin/main",
        allow_dirty=False,
    )


def test_sync_branch_fetches_the_remote_of_an_explicit_base(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    upstream_commit_hash = vtest_helpers.add_upstream_remote_ahead(repo_dir)
    git_sync.cmd_sync_branch(
        base_name="upstream/main",
        allow_dirty=False,
    )
    assert vtest_helpers.git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip() == upstream_commit_hash


def test_sync_branch_exits_when_base_is_not_on_a_configured_remote(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    with pytest.raises(SystemExit):
        git_sync.cmd_sync_branch(
            base_name="fix/my-bug",
            allow_dirty=False,
        )


##
## === rename-last-commit
##


def test_rename_last_commit_changes_msg(
    make_repo_: Path,
) -> None:
    original_msg = vtest_helpers.current_commit_msg(make_repo_)
    git_sync.cmd_rename_last_commit(msg=["new", "commit", "message"])
    assert vtest_helpers.current_commit_msg(make_repo_) == "new commit message"
    assert vtest_helpers.current_commit_msg(make_repo_) != original_msg


def test_rename_last_commit_joins_words(
    make_repo_: Path,
) -> None:
    git_sync.cmd_rename_last_commit(msg=["fix", "typo", "in", "readme"])
    assert vtest_helpers.current_commit_msg(make_repo_) == "fix typo in readme"


def test_rename_last_commit_preserves_hash_prefix(
    make_repo_: Path,
) -> None:
    ## amend changes the commit hash; verify it actually changed
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    git_sync.cmd_rename_last_commit(msg=["amended"])
    commit_hash_after = vtest_helpers.head_commit_hash(make_repo_)
    assert commit_hash_before != commit_hash_after


def test_rename_last_commit_leaves_staged_changes_staged(
    make_repo_: Path,
) -> None:
    (make_repo_ / "staged.txt").write_text("content")
    vtest_helpers.git(["add", "staged.txt"], cwd=make_repo_)
    git_sync.cmd_rename_last_commit(msg=["new", "message"])
    files_in_last_commit = vtest_helpers.git(
        ["show", "--name-only", "--format=", "HEAD"],
        cwd=make_repo_,
    ).stdout
    staged_files = vtest_helpers.git(["diff", "--cached", "--name-only"], cwd=make_repo_).stdout
    assert vtest_helpers.current_commit_msg(make_repo_) == "new message"
    assert "staged.txt" not in files_in_last_commit
    assert staged_files.split() == ["staged.txt"]


##
## === amend-last
##


def test_amend_last_includes_staged_changes(
    make_repo_: Path,
) -> None:
    (make_repo_ / "staged.txt").write_text("new content")
    vtest_helpers.git(["add", "staged.txt"], cwd=make_repo_)
    git_sync.cmd_amend_last_commit(msg=[])
    files_in_last_commit = vtest_helpers.git(
        ["show", "--name-only", "--format=", "HEAD"],
        cwd=make_repo_,
    ).stdout
    assert "staged.txt" in files_in_last_commit


def test_amend_last_with_msg_updates_msg(
    make_repo_: Path,
) -> None:
    (make_repo_ / "staged.txt").write_text("content")
    vtest_helpers.git(["add", "staged.txt"], cwd=make_repo_)
    git_sync.cmd_amend_last_commit(msg=["updated", "message"])
    assert vtest_helpers.current_commit_msg(make_repo_) == "updated message"


def test_amend_last_without_msg_keeps_msg(
    make_repo_: Path,
) -> None:
    original_msg = vtest_helpers.current_commit_msg(make_repo_)
    (make_repo_ / "staged.txt").write_text("content")
    vtest_helpers.git(["add", "staged.txt"], cwd=make_repo_)
    git_sync.cmd_amend_last_commit(msg=[])
    assert vtest_helpers.current_commit_msg(make_repo_) == original_msg


def test_amend_last_changes_hash(
    make_repo_: Path,
) -> None:
    (make_repo_ / "staged.txt").write_text("content")
    vtest_helpers.git(["add", "staged.txt"], cwd=make_repo_)
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    git_sync.cmd_amend_last_commit(msg=[])
    assert vtest_helpers.head_commit_hash(make_repo_) != commit_hash_before


##
## === push
##


def test_push_sets_upstream_when_none(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "no-upstream"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="branch commit")
    git_sync.cmd_push(extra_args=[])
    upstream = vtest_helpers.git(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        cwd=repo_dir,
    ).stdout.strip()
    assert upstream == "origin/no-upstream"


def test_push_with_existing_upstream_pushes_commit(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    vtest_helpers.make_commit(repo_dir, msg="new commit")
    local_commit_hash = vtest_helpers.git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()
    git_sync.cmd_push(extra_args=[])
    remote_commit_hash = vtest_helpers.git(["rev-parse", "HEAD"], cwd=remote_dir).stdout.strip()
    assert local_commit_hash == remote_commit_hash


def test_push_with_mismatched_upstream_creates_new_remote_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    ## Simulate a branch created locally that still tracks the parent branch on the
    ## remote (e.g. a worktree created from origin/development). Local branch is
    ## 'feature/thing'; upstream is 'origin/main'. cmd_push must push to a new
    ## remote branch 'feature/thing' and update the upstream, not push to 'main'.
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "feature/thing"], cwd=repo_dir)
    ## upstream still points at origin/main; local branch name is 'feature/thing'
    vtest_helpers.git(["branch", "--set-upstream-to=origin/main", "feature/thing"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="feature commit")
    git_sync.cmd_push(extra_args=[])
    ## upstream must now be the same-named remote branch
    new_upstream = vtest_helpers.upstream_of(repo_dir, "feature/thing")
    assert new_upstream == "origin/feature/thing"


## } SCRIPT
