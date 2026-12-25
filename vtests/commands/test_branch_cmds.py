## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
import subprocess
from collections.abc import Callable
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


def test_prune_gone_locals_deletes_only_the_squash_merged_branch(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    vtest_helpers.make_gone_branch(repo_dir, "squashed", squash_into_main=True)
    vtest_helpers.make_gone_branch(repo_dir, "closed-unmerged", squash_into_main=False)
    git_branches.cmd_prune_gone_locals()
    assert sorted(vtest_helpers.local_branches(repo_dir)) == ["closed-unmerged", "main"]


def test_prune_gone_locals_keeps_squash_merged_branch_with_worktree(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    ## git refuses to delete a checked-out branch; the command must go on to the other branches
    vtest_helpers.make_gone_branch(repo_dir, "checked-out", squash_into_main=True)
    vtest_helpers.make_gone_branch(repo_dir, "squashed", squash_into_main=True)
    vtest_helpers.git(["worktree", "add", str(repo_dir.parent / "checked-out"), "checked-out"], cwd=repo_dir)
    git_branches.cmd_prune_gone_locals()
    assert sorted(vtest_helpers.local_branches(repo_dir)) == ["checked-out", "main"]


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


def test_prune_merged_locals_never_deletes_the_default_branch_of_any_remote(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    vtest_helpers.git(["remote", "add", "upstream", str(remote_dir)], cwd=repo_dir)
    for remote_name, branch_name in [("origin", "development"), ("upstream", "trunk")]:
        vtest_helpers.git(["branch", branch_name], cwd=repo_dir)
        vtest_helpers.git(["push", remote_name, branch_name], cwd=repo_dir)
        vtest_helpers.git(["remote", "set-head", remote_name, branch_name], cwd=repo_dir)
    git_branches.cmd_prune_merged_locals(base_name="origin/main")
    assert sorted(vtest_helpers.local_branches(repo_dir)) == ["development", "main", "trunk"]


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


def test_create_branch_from_remote_fetches_the_remote_of_the_start_ref(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    upstream_commit_hash = vtest_helpers.add_upstream_remote_ahead(repo_dir)
    git_branches.cmd_create_branch_from_remote(
        new_branch_name="new-feature",
        start_ref="upstream/main",
    )
    assert vtest_helpers.git(["rev-parse", "new-feature"], cwd=repo_dir).stdout.strip() == upstream_commit_hash
    ## the branch is still published to the default remote
    assert vtest_helpers.upstream_of(repo_dir, "new-feature") == "origin/new-feature"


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


@pytest.mark.parametrize(
    "cleanup_fn",
    [
        git_branches.cmd_prune_merged_locals,
        git_branches.cmd_cleanup_local_branches,
        git_branches.cmd_prune_merged_remotes,
    ],
)
def test_cleanup_stops_before_deleting_when_default_branch_is_unknown(
    make_repo_with_remote: tuple[Path, Path],
    cleanup_fn: Callable[[], None],
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    ## git fetch sets a missing default branch on its own, so turn that off to keep it unknown
    vtest_helpers.git(["config", "remote.origin.followRemoteHEAD", "never"], cwd=repo_dir)
    vtest_helpers.git(["branch", "merged"], cwd=repo_dir)
    vtest_helpers.git(["branch", "gone"], cwd=repo_dir)
    vtest_helpers.git(["push", "-u", "origin", "gone", "merged"], cwd=repo_dir)
    vtest_helpers.git(["push", "origin", "--delete", "gone"], cwd=repo_dir)
    with pytest.raises(SystemExit):
        cleanup_fn()
    assert sorted(vtest_helpers.local_branches(repo_dir)) == ["gone", "main", "merged"]
    assert sorted(_remote_branches(remote_dir)) == ["main", "merged"]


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


def test_prune_merged_remotes_never_deletes_the_default_branch(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    for branch_name in ["development", "merged"]:
        vtest_helpers.git(["push", "origin", f"main:refs/heads/{branch_name}"], cwd=repo_dir)
    vtest_helpers.git(["remote", "set-head", "origin", "development"], cwd=repo_dir)
    _answer_prompts_with(monkeypatch, "y")
    git_branches.cmd_prune_merged_remotes(base_name="origin/main")
    assert sorted(_remote_branches(remote_dir)) == ["development", "main"]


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


def test_prune_merged_remotes_fetches_the_remote_of_the_base(
    make_repo_with_remote: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir, _ = make_repo_with_remote
    upstream_commit_hash = vtest_helpers.add_upstream_remote_ahead(repo_dir)
    _answer_prompts_with(monkeypatch, "n")
    git_branches.cmd_prune_merged_remotes(base_name="upstream/main")
    assert vtest_helpers.git(["rev-parse", "upstream/main"], cwd=repo_dir).stdout.strip() == upstream_commit_hash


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


##
## === squash-merge
##


def _make_feature_branch(
    *,
    repo_dir: Path,
    commit_messages: list[str],
) -> None:
    """Commit to a `feature` branch in its own file, so it never conflicts with main, then return to main."""
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=repo_dir)
    for _commit_message in commit_messages:
        vtest_helpers.make_commit(repo_dir, msg=_commit_message, filename="feature.txt")
    vtest_helpers.git(["checkout", "main"], cwd=repo_dir)


def _count_head_parents(
    repo_dir: Path,
) -> int:
    parents_text = vtest_helpers.git(["log", "-1", "--format=%P"], cwd=repo_dir).stdout
    return len(parents_text.split())


def test_squash_merge_single_commit_reuses_its_message(
    make_repo_: Path,
) -> None:
    _make_feature_branch(
        repo_dir=make_repo_,
        commit_messages=["add the feature"],
    )
    git_branches.cmd_squash_merge(branch_name="feature")
    assert vtest_helpers.current_commit_msg(make_repo_) == "add the feature"
    assert _count_head_parents(make_repo_) == 1
    assert (make_repo_ / "feature.txt").exists()


def test_squash_merge_several_commits_make_one_commit_with_given_message(
    make_repo_: Path,
) -> None:
    _make_feature_branch(
        repo_dir=make_repo_,
        commit_messages=["step one", "step two"],
    )
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    git_branches.cmd_squash_merge(
        branch_name="feature",
        message="add the feature",
    )
    assert vtest_helpers.current_commit_msg(make_repo_) == "add the feature"
    assert vtest_helpers.git(["rev-parse", "--short", "HEAD~1"], cwd=make_repo_).stdout.strip() == commit_hash_before


def test_squash_merge_several_commits_exits_without_message(
    make_repo_: Path,
) -> None:
    _make_feature_branch(
        repo_dir=make_repo_,
        commit_messages=["step one", "step two"],
    )
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(branch_name="feature")
    assert vtest_helpers.head_commit_hash(make_repo_) == commit_hash_before


def test_squash_merge_exits_when_changes_are_staged(
    make_repo_: Path,
) -> None:
    _make_feature_branch(
        repo_dir=make_repo_,
        commit_messages=["add the feature"],
    )
    (make_repo_ / "staged.txt").write_text("staged")
    vtest_helpers.git(["add", "staged.txt"], cwd=make_repo_)
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(branch_name="feature")
    assert vtest_helpers.head_commit_hash(make_repo_) == commit_hash_before


def test_squash_merge_leaves_unstaged_edits_out_of_the_commit(
    make_repo_: Path,
) -> None:
    _make_feature_branch(
        repo_dir=make_repo_,
        commit_messages=["add the feature"],
    )
    (make_repo_ / ".commit_counter").write_text("unstaged edit")
    git_branches.cmd_squash_merge(branch_name="feature")
    committed_paths = vtest_helpers.git(["show", "--name-only", "--format=", "HEAD"], cwd=make_repo_).stdout.split()
    assert committed_paths == ["feature.txt"]
    assert (make_repo_ / ".commit_counter").read_text() == "unstaged edit"


def test_squash_merge_exits_when_branch_is_current(
    make_repo_: Path,
) -> None:
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(branch_name="main")


def test_squash_merge_exits_when_branch_is_missing(
    make_repo_: Path,
) -> None:
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(branch_name="missing")


def test_squash_merge_exits_when_branch_is_already_squashed(
    make_repo_: Path,
) -> None:
    _make_feature_branch(
        repo_dir=make_repo_,
        commit_messages=["add the feature"],
    )
    git_branches.cmd_squash_merge(branch_name="feature")
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(branch_name="feature")
    assert vtest_helpers.head_commit_hash(make_repo_) == commit_hash_before


def test_squash_merge_exits_when_target_is_behind_upstream(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, remote_dir = make_repo_with_remote
    _make_feature_branch(
        repo_dir=repo_dir,
        commit_messages=["add the feature"],
    )
    second_dir = repo_dir.parent / "second"
    vtest_helpers.git(["clone", str(remote_dir), str(second_dir)], cwd=repo_dir.parent)
    for _config_key, _config_value in vtest_helpers.GIT_USER.items():
        vtest_helpers.git(["config", _config_key, _config_value], cwd=second_dir)
    vtest_helpers.make_commit(second_dir, msg="remote commit", filename="remote.txt")
    vtest_helpers.git(["push"], cwd=second_dir)
    commit_hash_before = vtest_helpers.head_commit_hash(repo_dir)
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(branch_name="feature")
    assert vtest_helpers.head_commit_hash(repo_dir) == commit_hash_before


def test_squash_merge_commits_when_target_is_ahead_of_upstream(
    make_repo_with_remote: tuple[Path, Path],
) -> None:
    repo_dir, _ = make_repo_with_remote
    _make_feature_branch(
        repo_dir=repo_dir,
        commit_messages=["add the feature"],
    )
    vtest_helpers.make_commit(repo_dir, msg="unpushed main work", filename="main.txt")
    git_branches.cmd_squash_merge(branch_name="feature")
    assert vtest_helpers.current_commit_msg(repo_dir) == "add the feature"


def test_squash_merge_exits_on_conflict_without_committing(
    make_repo_: Path,
) -> None:
    ## both sides edit the shared counter file to different values (3 on feature, 2 on main)
    vtest_helpers.git(["checkout", "-b", "feature"], cwd=make_repo_)
    vtest_helpers.make_commits(make_repo_, num_commits=2, prefix="feature edit")
    vtest_helpers.git(["checkout", "main"], cwd=make_repo_)
    vtest_helpers.make_commit(make_repo_, msg="main edit")
    commit_hash_before = vtest_helpers.head_commit_hash(make_repo_)
    with pytest.raises(SystemExit):
        git_branches.cmd_squash_merge(
            branch_name="feature",
            message="add the feature",
        )
    assert vtest_helpers.head_commit_hash(make_repo_) == commit_hash_before


## } SCRIPT
