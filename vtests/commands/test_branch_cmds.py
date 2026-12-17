## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
import subprocess
from pathlib import Path

## third-party
import pytest

## personal
from huginn import _manage_output

## local
from git_helpers.commands import git_branches
from vtests import helpers as vtest_helpers

##
## === delete-local-branch
##


def test_delete_local_branch_removes_branch(
    make_repo_: Path,
) -> None:
    vtest_helpers.git(["checkout", "-b", "to-delete"], cwd=make_repo_)
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    vtest_helpers.git(["merge", "to-delete"], cwd=make_repo_)
    git_branches.cmd_delete_local_branch(branch_name="to-delete")
    assert "to-delete" not in vtest_helpers.local_branches(make_repo_)


def test_delete_local_branch_refuses_current_branch(
    make_repo_: Path,
) -> None:
    ## git refuses to delete the checked-out branch: raises CalledProcessError
    with pytest.raises(subprocess.CalledProcessError):
        git_branches.cmd_delete_local_branch(branch_name="main")
    assert "main" in vtest_helpers.local_branches(make_repo_)


def test_delete_local_branch_refuses_unmerged_branch(
    make_repo_: Path,
) -> None:
    vtest_helpers.git(["checkout", "-b", "unmerged"], cwd=make_repo_)
    vtest_helpers.make_commit(make_repo_, msg="unmerged commit")
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    ## git refuses -d on unmerged branches — raises CalledProcessError
    with pytest.raises(subprocess.CalledProcessError):
        git_branches.cmd_delete_local_branch(branch_name="unmerged")
    ## branch should still be there
    assert "unmerged" in vtest_helpers.local_branches(make_repo_)


##
## === prune-gone-locals
##


def test_prune_gone_locals_removes_branch_with_deleted_remote(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## create a branch, push it with upstream tracking, then delete the remote branch
    vtest_helpers.git(["checkout", "-b", "gone-branch"], cwd=repo_dir)
    vtest_helpers.git(["push", "-u", "origin", "gone-branch"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["push", "origin", "--delete", "gone-branch"], cwd=repo_dir)
    ## prune should clean it up
    git_branches.cmd_prune_gone_locals()
    assert "gone-branch" not in vtest_helpers.local_branches(repo_dir)


def test_prune_gone_locals_leaves_active_branches(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "active-branch"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="active commit")
    vtest_helpers.git(["push", "-u", "origin", "active-branch"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    git_branches.cmd_prune_gone_locals()
    assert "active-branch" in vtest_helpers.local_branches(repo_dir)


##
## === prune-merged-locals
##


def test_prune_merged_locals_removes_merged_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "merged-feature"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="feature commit")
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["merge", "merged-feature", "--no-ff", "-m", "merge feature"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    git_branches.cmd_prune_merged_locals(base_name="origin/main")
    assert "merged-feature" not in vtest_helpers.local_branches(repo_dir)


def test_prune_merged_locals_never_deletes_main(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    git_branches.cmd_prune_merged_locals(base_name="origin/main")
    assert "main" in vtest_helpers.local_branches(repo_dir)


def test_prune_merged_locals_never_deletes_current_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["checkout", "-b", "current"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="current commit")
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["merge", "current", "--no-ff", "-m", "merge current"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "current"], cwd=repo_dir)
    git_branches.cmd_prune_merged_locals(base_name="origin/main")
    assert "current" in vtest_helpers.local_branches(repo_dir)


def test_prune_merged_locals_skips_branch_with_worktree(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## a branch with zero commits ahead of base looks "merged" to `git branch
    ## --merged` even though its worktree may hold real, uncommitted work; it
    ## must be excluded regardless of ancestry
    vtest_helpers.git(["branch", "in-progress"], cwd=repo_dir)
    worktree_dir = repo_dir.parent / "in-progress-worktree"
    vtest_helpers.git(["worktree", "add", str(worktree_dir), "in-progress"], cwd=repo_dir)
    git_branches.cmd_prune_merged_locals(base_name="origin/main")
    assert "in-progress" in vtest_helpers.local_branches(repo_dir)


def test_prune_merged_locals_does_not_abort_on_worktree_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## regression: previously this raised an uncaught CalledProcessError (git
    ## refuses -d on a branch checked out in a worktree) and aborted before
    ## any other merged branch got processed
    vtest_helpers.git(["branch", "in-progress"], cwd=repo_dir)
    worktree_dir = repo_dir.parent / "in-progress-worktree"
    vtest_helpers.git(["worktree", "add", str(worktree_dir), "in-progress"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "-b", "merged-feature"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="feature commit")
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["merge", "merged-feature", "--no-ff", "-m", "merge feature"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    git_branches.cmd_prune_merged_locals(base_name="origin/main")
    assert "in-progress" in vtest_helpers.local_branches(repo_dir)
    assert "merged-feature" not in vtest_helpers.local_branches(repo_dir)


##
## === track-remote-branch
##


def test_track_remote_branch_creates_and_checks_out_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    git_branches.cmd_track_remote_branch(
        remote_branch="origin/main",
        local_branch="local-main",
    )
    current = vtest_helpers.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir).stdout.strip()
    assert current == "local-main"
    upstream = vtest_helpers.git(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        cwd=repo_dir,
    ).stdout.strip()
    assert upstream == "origin/main"


def test_track_remote_branch_defaults_local_name_from_remote(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## push a fresh remote branch so there's a distinct ref to track without
    ## conflicting with the existing local 'main'
    vtest_helpers.git(["checkout", "-b", "feature-x"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="feature commit")
    vtest_helpers.git(["push", "origin", "feature-x"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["branch", "-D", "feature-x"], cwd=repo_dir)
    ## no local_branch arg — should derive "feature-x" from "origin/feature-x"
    git_branches.cmd_track_remote_branch(remote_branch="origin/feature-x")
    current = vtest_helpers.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_dir).stdout.strip()
    assert current == "feature-x"


##
## === create-branch-from-remote
##


def test_create_branch_from_remote_creates_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    git_branches.cmd_create_branch_from_remote(
        new_branch_name="new-feature",
        start_ref="origin/main",
    )
    assert "new-feature" in vtest_helpers.local_branches(repo_dir)


def test_create_branch_from_remote_sets_upstream(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    git_branches.cmd_create_branch_from_remote(
        new_branch_name="new-feature",
        start_ref="origin/main",
    )
    upstream = vtest_helpers.git(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        cwd=repo_dir,
    ).stdout.strip()
    assert upstream == "origin/new-feature"


##
## === create-branch-from-default
##


def test_create_branch_from_default_creates_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["remote", "set-head", "origin", "main"], cwd=repo_dir)
    git_branches.cmd_create_branch_from_default(new_branch_name="new-feature")
    assert "new-feature" in vtest_helpers.local_branches(repo_dir)


def test_create_branch_from_default_sets_upstream(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.git(["remote", "set-head", "origin", "main"], cwd=repo_dir)
    git_branches.cmd_create_branch_from_default(new_branch_name="new-feature")
    upstream = vtest_helpers.git(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        cwd=repo_dir,
    ).stdout.strip()
    assert upstream == "origin/new-feature"


##
## === cleanup-local-branches
##


def test_cleanup_local_branches_runs_both_passes(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## set up a gone branch
    vtest_helpers.git(["checkout", "-b", "gone"], cwd=repo_dir)
    vtest_helpers.git(["push", "-u", "origin", "gone"], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["push", "origin", "--delete", "gone"], cwd=repo_dir)
    ## set up a merged branch
    vtest_helpers.git(["checkout", "-b", "merged"], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg="merged commit")
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)
    vtest_helpers.git(["merge", "merged", "--no-ff", "-m", "merge merged"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    git_branches.cmd_cleanup_local_branches(base_name="origin/main")
    branches = vtest_helpers.local_branches(repo_dir)
    assert "gone" not in branches
    assert "merged" not in branches
    assert "main" in branches


##
## === REMOTE BRANCH HELPERS
##


def _answer_prompts_with(
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
) -> None:
    """Make every huginn prompt read `answer`, as if typed."""
    def read_fixed_answer(
        question_rendered: str,
    ) -> str:
        return answer

    monkeypatch.setattr(_manage_output, "read_answer", read_fixed_answer)


def _remote_branches(
    remote_dir: Path,
) -> list[str]:
    """Return the branch names on a bare remote."""
    result = vtest_helpers.git(["for-each-ref", "--format=%(refname:short)", "refs/heads/"], cwd=remote_dir)
    return result.stdout.strip().splitlines()


def _push_branch_with_commit(
    repo_dir: Path,
    branch_name: str,
) -> None:
    """Create branch_name from main with one commit, push it, and return to main."""
    vtest_helpers.git(["checkout", "-b", branch_name], cwd=repo_dir)
    vtest_helpers.make_commit(repo_dir, msg=f"{branch_name} commit", filename=f"{branch_name}.txt")
    vtest_helpers.git(["push", "-u", "origin", branch_name], cwd=repo_dir)
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)


##
## === prune-merged-remotes
##


def test_prune_merged_remotes_deletes_merged_branch(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "merged")
    vtest_helpers.git(["merge", "merged", "--no-ff", "-m", "merge merged"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    _answer_prompts_with(monkeypatch, "y")
    git_branches.cmd_prune_merged_remotes(base_name="origin/main")
    assert _remote_branches(remote_dir) == ["main"]


def test_prune_merged_remotes_deletes_squash_merged_branch(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "squashed")
    vtest_helpers.git(["merge", "--squash", "squashed"], cwd=repo_dir)
    vtest_helpers.git(["commit", "-m", "squash squashed"], cwd=repo_dir)
    ## a later commit on main must not hide the squash commit
    vtest_helpers.make_commit(repo_dir, msg="later work on main")
    vtest_helpers.git(["push"], cwd=repo_dir)
    _answer_prompts_with(monkeypatch, "y")
    git_branches.cmd_prune_merged_remotes(base_name="origin/main")
    assert _remote_branches(remote_dir) == ["main"]


def test_prune_merged_remotes_keeps_branch_edited_before_squash(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "edited")
    vtest_helpers.git(["merge", "--squash", "edited"], cwd=repo_dir)
    ## an extra change folded into the squash commit means no commit on main has the branch diff
    (repo_dir / "edited.txt").write_text("edited while squashing")
    vtest_helpers.git(["add", "edited.txt"], cwd=repo_dir)
    vtest_helpers.git(["commit", "-m", "squash edited, with changes"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    _answer_prompts_with(monkeypatch, "y")
    git_branches.cmd_prune_merged_remotes(base_name="origin/main")
    assert "edited" in _remote_branches(remote_dir)


def test_prune_merged_remotes_keeps_unmerged_branch(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "unmerged")
    _answer_prompts_with(monkeypatch, "y")
    git_branches.cmd_prune_merged_remotes(base_name="origin/main")
    assert sorted(_remote_branches(remote_dir)) == ["main", "unmerged"]


def test_prune_merged_remotes_deletes_nothing_without_yes(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "merged")
    vtest_helpers.git(["merge", "merged", "--no-ff", "-m", "merge merged"], cwd=repo_dir)
    vtest_helpers.git(["push"], cwd=repo_dir)
    _answer_prompts_with(monkeypatch, "n")
    git_branches.cmd_prune_merged_remotes(base_name="origin/main")
    assert sorted(_remote_branches(remote_dir)) == ["main", "merged"]


##
## === delete-remote-branch
##


def test_delete_remote_branch_deletes_branch(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "unproven")
    _answer_prompts_with(monkeypatch, "y")
    git_branches.cmd_delete_remote_branch(remote_branch="origin/unproven")
    assert _remote_branches(remote_dir) == ["main"]


def test_delete_remote_branch_deletes_nothing_without_yes(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _push_branch_with_commit(repo_dir, "unproven")
    _answer_prompts_with(monkeypatch, "n")
    git_branches.cmd_delete_remote_branch(remote_branch="origin/unproven")
    assert sorted(_remote_branches(remote_dir)) == ["main", "unproven"]


def test_delete_remote_branch_refuses_main(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, remote_dir = make_repo_with_remote
    _answer_prompts_with(monkeypatch, "y")
    with pytest.raises(SystemExit):
        git_branches.cmd_delete_remote_branch(remote_branch="origin/main")
    assert _remote_branches(remote_dir) == ["main"]


def test_delete_remote_branch_refuses_missing_branch(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answer_prompts_with(monkeypatch, "y")
    with pytest.raises(SystemExit):
        git_branches.cmd_delete_remote_branch(remote_branch="origin/missing")


## } SCRIPT
