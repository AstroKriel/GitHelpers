## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import cmd_args, manage_cli, manage_log, manage_shell

## local
from git_helpers import repo_state

##
## === HELPERS
##


def _fetch_prune() -> None:
    manage_log.log_task("refreshing remote-tracking refs (fetch --prune)")
    ## `--prune` deletes local tracking refs (e.g. origin/feature-x) for
    ## branches that have been deleted on the remote since the last fetch.
    cmd_fetch_prune = [
        "git",
        "fetch",
        "--prune",
        "--quiet",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_prune)


##
## === BRANCH COMMANDS
##


def cmd_delete_local_branch(
    *,
    branch_name: str,
) -> None:
    """Safely delete a local branch; refuses if it has unmerged commits."""
    repo_state.require_repo()
    manage_log.log_task("deleting local branch (-d)")
    ## `-d` is the safe delete: git refuses if the branch has commits that
    ## haven't been merged into its upstream or HEAD. Use `-D` to force.
    ## `--` separates the flag from the branch name to avoid ambiguity.
    cmd_delete_branch = [
        "git",
        "branch",
        "-d",
        "--",
        branch_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_delete_branch)
    manage_log.log_outcome(
        f"deleted local branch '{branch_name}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_prune_gone_locals() -> None:
    """Delete local branches whose remote counterpart has been deleted ([gone])."""
    repo_state.require_repo()
    _fetch_prune()
    _delete_gone_locals()


def _delete_gone_locals() -> None:
    manage_log.log_task("finding local branches with [gone] upstream")
    ## `for-each-ref` iterates over all refs matching a pattern. The format
    ## string requests the short branch name and its upstream tracking status.
    ## when the remote branch has been deleted, git marks the tracking status
    ## as "[gone]"; that's what we filter on.
    cmd_list_branch_tracking = [
        "git",
        "for-each-ref",
        "--format=%(refname:short) %(upstream:track)",
        "refs/heads/",
    ]
    branch_tracking_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_branch_tracking,
        raise_error=True,
    )
    gone_branches = [_line.split()[0] for _line in branch_tracking_output.splitlines() if "[gone]" in _line]
    if not gone_branches:
        manage_log.log_outcome(
            "no [gone] local branches",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    manage_log.log_note(
        "found [gone] local branches",
        items={"gone branches": " ".join(gone_branches)},
    )
    manage_log.log_task("deleting [gone] local branches (-d)")
    skipped_branches: list[str] = []
    for branch_name in gone_branches:
        cmd_delete_gone_branch = [
            "git",
            "branch",
            "-d",
            "--",
            branch_name,
        ]
        branch_was_deleted = manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_delete_gone_branch,
            raise_error=False,
        )
        if not branch_was_deleted:
            skipped_branches.append(branch_name)
            manage_log.log_note(
                f"kept '{branch_name}' (unmerged commits; likely squash-merged: "
                "run 'git_helpers force-delete-gone' to force-delete all [gone] branches with -D)",
            )
    deleted_count = len(gone_branches) - len(skipped_branches)
    if skipped_branches:
        manage_log.log_outcome(
            f"deleted {deleted_count} [gone] branch(es); kept {len(skipped_branches)}: {', '.join(skipped_branches)}",
            status=manage_log.OutcomeStatus.WARNING,
        )
    else:
        manage_log.log_outcome(
            "deleted [gone] local branches",
            status=manage_log.OutcomeStatus.SUCCESS,
        )


def cmd_force_delete_gone() -> None:
    """Force-delete (-D) all local branches whose remote has been deleted, including those with unmerged commits."""
    repo_state.require_repo()
    _fetch_prune()
    manage_log.log_task("finding local branches with [gone] upstream")
    cmd_list_branch_tracking = [
        "git",
        "for-each-ref",
        "--format=%(refname:short) %(upstream:track)",
        "refs/heads/",
    ]
    branch_tracking_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_branch_tracking,
        raise_error=True,
    )
    gone_branches = [_line.split()[0] for _line in branch_tracking_output.splitlines() if "[gone]" in _line]
    if not gone_branches:
        manage_log.log_outcome(
            "no [gone] local branches",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    ## `-D` skips the merge check: use only when certain all [gone] branches have
    ## been merged (e.g. via squash merge) or intentionally closed without merging.
    manage_log.log_outcome(
        "force-deleting regardless of merge status; only run this if all [gone] branches have been merged or intentionally closed",
        status=manage_log.OutcomeStatus.WARNING,
        items={"gone branches": " ".join(gone_branches)},
    )
    manage_log.log_task("force-deleting [gone] local branches (-D)")
    for branch_name in gone_branches:
        cmd_force_delete_branch = [
            "git",
            "branch",
            "-D",
            "--",
            branch_name,
        ]
        manage_shell.run_cmd_and_show_output(cmd_parts=cmd_force_delete_branch)
    manage_log.log_outcome(
        "force-deleted [gone] local branches",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_prune_merged_locals(
    *,
    base_name: str | None = None,
) -> None:
    """
    Delete local branches whose commits are fully contained in base_name's history.

    Excludes any branch with an attached worktree, even if its commits are trivially "merged"
    (e.g. it has no commits ahead of base_name yet): a worktree can hold real, uncommitted or
    untracked work that no commit-ancestry check can see.
    """
    repo_state.require_repo()
    current_branch_name = repo_state.get_attached_branch_name()
    _delete_merged_locals(
        base_name=base_name,
        current_branch_name=current_branch_name,
    )


def _choose_base_name(
    *,
    base_name: str | None,
) -> str:
    manage_log.log_task("choosing the base branch")
    if base_name:
        manage_log.log_outcome(
            f"using the given base '{base_name}'",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
    else:
        ## ask the remote what its default branch is; fall back to main if it has not advertised one.
        default_remote_name = repo_state.get_default_remote_name()
        default_branch_name = repo_state.get_default_branch_name(remote_name=default_remote_name)
        if default_branch_name is None:
            base_name = f"{default_remote_name}/main"
            manage_log.log_outcome(
                f"no base given and no remote default branch, so falling back to '{base_name}'",
                status=manage_log.OutcomeStatus.WARNING,
            )
        else:
            base_name = f"{default_remote_name}/{default_branch_name}"
            manage_log.log_outcome(
                f"no base given, so using the remote default '{base_name}'",
                status=manage_log.OutcomeStatus.SUCCESS,
            )
    if "/" not in base_name:
        manage_log.exit_with_error("base must be remote-qualified, e.g. origin/main")
    return base_name


def _delete_merged_locals(
    *,
    base_name: str | None,
    current_branch_name: str,
) -> None:
    base_name = _choose_base_name(base_name=base_name)
    manage_log.log_task(
        f"finding local branches merged into '{base_name}' (excluding current, protected, and worktrees)",
    )
    ## `--merged <ref>` lists branches whose tip is reachable from <ref>, meaning all their
    ## commits are already in <ref>'s history. This is blind to uncommitted or untracked work
    ## sitting in a branch's worktree, so a freshly branched worktree with zero unique commits
    ## looks identical to a genuinely merged one; treat "has a worktree" as its own protected
    ## category, on top of: never delete the current branch (it is checked out) or a protected
    ## branch, even if technically merged. A local branch has no remote of its own, so the
    ## default branch of every remote is protected.
    worktree_branches = repo_state.branches_with_worktrees()
    protected_branches = repo_state.get_protected_branch_names(remote_names=repo_state.get_remote_names())
    excluded_branches = {current_branch_name} | protected_branches | worktree_branches
    cmd_list_merged_branches = [
        "git",
        "branch",
        "--merged",
        base_name,
        "--format=%(refname:short)",
    ]
    merged_branches_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_merged_branches,
        raise_error=True,
    )
    all_merged_branches = [branch_name for branch_name in merged_branches_output.splitlines() if branch_name]
    skipped_worktree_branches = sorted(worktree_branches & set(all_merged_branches) - {current_branch_name})
    if skipped_worktree_branches:
        manage_log.log_note(
            f"keeping {len(skipped_worktree_branches)} branch(es) with an active worktree: "
            f"{', '.join(skipped_worktree_branches)}",
        )
    branches_to_delete = [
        branch_name for branch_name in all_merged_branches if branch_name not in excluded_branches
    ]
    if not branches_to_delete:
        manage_log.log_outcome(
            "no merged local branches to delete",
            status=manage_log.OutcomeStatus.SKIPPED,
            items={"base": base_name},
        )
        return
    manage_log.log_note(
        "found merged local branches",
        items={
            "base": base_name,
            "merged branches": " ".join(branches_to_delete),
        },
    )
    manage_log.log_task("deleting merged local branches (-d)")
    skipped_branches: list[str] = []
    for branch_name in branches_to_delete:
        cmd_delete_merged_branch = [
            "git",
            "branch",
            "-d",
            "--",
            branch_name,
        ]
        branch_was_deleted = manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_delete_merged_branch,
            raise_error=False,
        )
        if not branch_was_deleted:
            skipped_branches.append(branch_name)
            manage_log.log_note(f"kept '{branch_name}' (could not delete; see the git error above)")
    deleted_count = len(branches_to_delete) - len(skipped_branches)
    if skipped_branches:
        manage_log.log_outcome(
            f"deleted {deleted_count} merged local branch(es); kept {len(skipped_branches)}: {', '.join(skipped_branches)}",
            status=manage_log.OutcomeStatus.WARNING,
        )
    else:
        manage_log.log_outcome(
            "deleted merged local branches",
            status=manage_log.OutcomeStatus.SUCCESS,
        )


def cmd_cleanup_local_branches(
    *,
    base_name: str | None = None,
) -> None:
    """End-to-end local branch cleanup: remove [gone] branches, then remove merged branches."""
    repo_state.require_repo()
    current_branch_name = repo_state.get_attached_branch_name()
    _fetch_prune()
    ## two-pass cleanup: first remove branches whose remote was deleted ([gone]),
    ## then remove branches whose commits are already in the base branch.
    _delete_gone_locals()
    _delete_merged_locals(
        base_name=base_name,
        current_branch_name=current_branch_name,
    )
    manage_log.log_outcome(
        "completed local branch cleanup",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


##
## === REMOTE BRANCH COMMANDS
##


def _list_remote_branch_names(
    *,
    remote_name: str,
) -> list[str]:
    ## `refs/remotes/<remote>/` holds one tracking ref per branch on the remote, plus the symbolic
    ## `HEAD` that points at its default branch.
    remote_ref_prefix = f"refs/remotes/{remote_name}/"
    cmd_list_remote_refs = [
        "git",
        "for-each-ref",
        "--format=%(refname)",
        remote_ref_prefix,
    ]
    remote_refs_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_remote_refs,
        raise_error=True,
    )
    return [
        _ref_name.removeprefix(remote_ref_prefix)
        for _ref_name in remote_refs_output.splitlines()
        if _ref_name != f"{remote_ref_prefix}HEAD"
    ]


def _find_tip_summary(
    *,
    ref_name: str,
) -> str:
    cmd_show_tip = [
        "git",
        "log",
        "-1",
        "--format=%H %cs %s",
        ref_name,
    ]
    return manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_show_tip,
        raise_error=True,
    )


def _delete_is_confirmed(
    *,
    question: str,
) -> bool:
    ## a dry run never asks: the delete is shown and skipped either way.
    if manage_cli.get_built_in_params().dry_run:
        return True
    return manage_log.ask(
        question,
        input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
    )


def _delete_remote_branches(
    *,
    remote_name: str,
    branch_names: list[str],
) -> None:
    if not _delete_is_confirmed(question=f"delete {len(branch_names)} branch(es) from '{remote_name}'?"):
        manage_log.log_outcome(
            "deleted nothing",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    manage_log.log_task(f"deleting branches from '{remote_name}'")
    ## `push --delete` removes each branch on the remote and its local tracking ref (e.g. origin/feature-x).
    cmd_delete_remote_branches = [
        "git",
        "push",
        remote_name,
        "--delete",
        *branch_names,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_delete_remote_branches)
    manage_log.log_outcome(
        f"deleted {len(branch_names)} branch(es) from '{remote_name}'; local branches that tracked them are now [gone]",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={
            "deleted": " ".join(branch_names),
            "local cleanup": "git_helpers prune-gone-locals",
        },
    )


def cmd_prune_merged_remotes(
    *,
    base_name: str | None = None,
) -> None:
    """
    Delete remote branches that are provably merged into base_name, after a yes at the prompt.

    Provably merged means the branch tip is in base_name's history, or base_name has one commit with the same diff as
    the whole branch (a squash merge). A branch rebased or edited before it was squashed has no such commit; it is
    listed and kept, for `delete-remote-branch` to remove by name.
    """
    repo_state.require_repo()
    _fetch_prune()
    base_name = _choose_base_name(base_name=base_name)
    remote_name, base_branch_name = base_name.split("/", 1)
    manage_log.log_task(f"checking which branches on '{remote_name}' are merged into '{base_name}'")
    excluded_branch_names = repo_state.get_protected_branch_names(remote_names=[remote_name]) | {base_branch_name}
    candidate_branch_names = [
        _branch_name
        for _branch_name in _list_remote_branch_names(remote_name=remote_name)
        if _branch_name not in excluded_branch_names
    ]
    merged_branch_tips: dict[str, str] = {}
    unproven_branch_tips: dict[str, str] = {}
    for branch_name in candidate_branch_names:
        ref_name = f"{remote_name}/{branch_name}"
        tip_summary = _find_tip_summary(ref_name=ref_name)
        branch_is_merged = repo_state.check_branch_is_merged(
            ref_name=ref_name,
            base_name=base_name,
        )
        if branch_is_merged:
            merged_branch_tips[branch_name] = tip_summary
        else:
            unproven_branch_tips[branch_name] = tip_summary
    if unproven_branch_tips:
        manage_log.log_note(
            f"keeping {len(unproven_branch_tips)} branch(es) that are not provably merged; "
            f"delete one by name with 'git_helpers delete-remote-branch {remote_name}/<branch>'",
            items=unproven_branch_tips,
        )
    if not merged_branch_tips:
        manage_log.log_outcome(
            "no provably merged remote branches to delete",
            status=manage_log.OutcomeStatus.SKIPPED,
            items={"base": base_name},
        )
        return
    manage_log.log_note(
        f"found {len(merged_branch_tips)} merged branch(es); restore one with "
        f"'git push {remote_name} <hash>:refs/heads/<branch>'",
        items=merged_branch_tips,
    )
    _delete_remote_branches(
        remote_name=remote_name,
        branch_names=list(merged_branch_tips),
    )


def cmd_delete_remote_branch(
    *,
    remote_branch: str,
) -> None:
    """Delete one branch from its remote after a yes at the prompt, showing its tip commit first so it can be restored."""
    repo_state.require_repo()
    if "/" not in remote_branch:
        manage_log.exit_with_error("argument must be remote-qualified, e.g. origin/feature-x")
    remote_name, branch_name = remote_branch.split("/", 1)
    manage_log.log_task("fetching latest remote refs")
    cmd_fetch_remote = [
        "git",
        "fetch",
        "--prune",
        remote_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_remote)
    manage_log.log_task(f"checking '{remote_branch}'")
    protected_branch_names = repo_state.get_protected_branch_names(remote_names=[remote_name])
    if branch_name in protected_branch_names:
        manage_log.exit_with_error(f"refusing to delete '{remote_branch}': it is main, master, or the remote default")
    if branch_name not in _list_remote_branch_names(remote_name=remote_name):
        manage_log.exit_with_error(f"no branch '{branch_name}' on '{remote_name}'")
    manage_log.log_note(
        f"restore it with 'git push {remote_name} <hash>:refs/heads/{branch_name}'",
        items={branch_name: _find_tip_summary(ref_name=remote_branch)},
    )
    _delete_remote_branches(
        remote_name=remote_name,
        branch_names=[branch_name],
    )


def cmd_track_remote_branch(
    *,
    remote_branch: str,
    local_branch: str | None = None,
) -> None:
    """Create a local branch that tracks an existing remote branch and check it out."""
    repo_state.require_repo()
    if "/" not in remote_branch:
        manage_log.exit_with_error("argument must be remote-qualified, e.g. origin/feature-x")
    ## default the local name to the branch part after the remote prefix
    ## (e.g. "origin/feature-x" -> "feature-x").
    local_branch_name = local_branch or remote_branch.split("/", 1)[1]
    manage_log.log_task("fetching latest remote refs")
    cmd_fetch_remote = [
        "git",
        "fetch",
        "--prune",
        remote_branch.split("/")[0],
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_remote)
    manage_log.log_task("creating local branch and setting it to track the remote branch")
    ## `switch -c` creates and checks out the new branch.
    ## `--track` configures the upstream so future pull/push know where to go.
    cmd_checkout_tracking_branch = [
        "git",
        "switch",
        "-c",
        local_branch_name,
        "--track",
        remote_branch,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_checkout_tracking_branch)
    manage_log.log_outcome(
        f"created '{local_branch_name}' to track '{remote_branch}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_create_branch_from_default(
    *,
    new_branch_name: str,
) -> None:
    """Create a new branch from the remote's default branch and publish it with upstream set."""
    repo_state.require_repo()
    manage_log.log_task("choosing the remote")
    default_remote_name = repo_state.get_default_remote_name()
    manage_log.log_task("fetching remote refs")
    cmd_fetch_remote = [
        "git",
        "fetch",
        "--prune",
        default_remote_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_remote)
    manage_log.log_task("discovering remote default branch (<remote>/HEAD)")
    default_branch_name = repo_state.get_default_branch_name(remote_name=default_remote_name)
    if default_branch_name is None:
        manage_log.exit_with_error(
            f"no remote default branch set (refs/remotes/{default_remote_name}/HEAD unknown); "
            f"be explicit: git_helpers create-branch-from-remote {new_branch_name} {default_remote_name}/<base>",
        )
    manage_log.log_task("creating local branch from remote default (no tracking)")
    ## `--no-track` means the new branch does NOT track the base it was created
    ## from; we want it to track its own remote counterpart once pushed, not origin/main.
    cmd_create_branch = [
        "git",
        "switch",
        "-c",
        new_branch_name,
        "--no-track",
        f"{default_remote_name}/{default_branch_name}",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_create_branch)
    manage_log.log_task("publishing branch and setting upstream (-u)")
    ## `HEAD` pushes the current branch; `-u` sets the upstream so subsequent
    ## `git push` / `git pull` work without arguments.
    cmd_publish_branch = [
        "git",
        "push",
        "-u",
        default_remote_name,
        "HEAD",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_publish_branch)
    manage_log.log_outcome(
        f"created '{new_branch_name}' from '{default_remote_name}/{default_branch_name}' and set upstream to '{default_remote_name}/{new_branch_name}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_create_branch_from_remote(
    *,
    new_branch_name: str,
    start_ref: str,
) -> None:
    """Create a new branch from an explicit remote ref and publish it with upstream set."""
    repo_state.require_repo()
    if "/" not in start_ref:
        manage_log.exit_with_error("startpoint must be remote-qualified, e.g. origin/development")
    manage_log.log_task("choosing the remote")
    default_remote_name = repo_state.get_default_remote_name()
    manage_log.log_task("fetching remote refs")
    cmd_fetch_remote = [
        "git",
        "fetch",
        "--prune",
        default_remote_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_remote)
    manage_log.log_task("creating local branch from explicit start point (no tracking)")
    ## `--no-track`: don't track the start point; the branch will track its own
    ## remote counterpart after the push below, not the branch it was cut from.
    cmd_create_branch = [
        "git",
        "switch",
        "-c",
        new_branch_name,
        "--no-track",
        start_ref,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_create_branch)
    manage_log.log_task("publishing branch and setting upstream (-u)")
    ## `-u` wires up the upstream so future push/pull work without arguments.
    cmd_publish_branch = [
        "git",
        "push",
        "-u",
        default_remote_name,
        "HEAD",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_publish_branch)
    manage_log.log_outcome(
        f"created '{new_branch_name}' from '{start_ref}' and set upstream to '{default_remote_name}/{new_branch_name}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


##
## === MERGE COMMANDS
##


def _ensure_branch_is_ready_to_squash(
    *,
    branch_name: str,
    target_branch_name: str,
) -> None:
    if branch_name == target_branch_name:
        manage_log.exit_with_error(f"'{branch_name}' is the current branch; run this from the branch to merge into")
    manage_log.log_task("checking the repo is ready for a squash merge")
    in_progress_operation = repo_state.find_in_progress_operation()
    if in_progress_operation is not None:
        manage_log.exit_with_error(f"a {in_progress_operation} is in progress; finish or abort it first")
    index_is_clean = repo_state.check_index_is_clean()
    if not index_is_clean:
        manage_log.exit_with_error("staged changes would end up in the squash commit; commit or unstage them first")
    cmd_check_branch_exists = [
        "git",
        "rev-parse",
        "--verify",
        "--quiet",
        f"refs/heads/{branch_name}",
    ]
    branch_check_exit_code = manage_shell.query_cmd_and_discard_output(cmd_parts=cmd_check_branch_exists)
    branch_is_present = branch_check_exit_code == 0
    if not branch_is_present:
        manage_log.exit_with_error(f"no local branch named '{branch_name}'")
    branch_is_merged = repo_state.check_branch_is_merged(
        ref_name=branch_name,
        base_name=target_branch_name,
    )
    if branch_is_merged:
        manage_log.exit_with_error(f"'{branch_name}' is already merged into '{target_branch_name}'; nothing to squash")
    manage_log.log_outcome(
        f"'{branch_name}' has work that is not in '{target_branch_name}' yet",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def _ensure_target_branch_is_current(
    *,
    target_branch_name: str,
) -> None:
    manage_log.log_task(f"checking '{target_branch_name}' is up to date with its upstream")
    upstream = repo_state.find_upstream(branch_name=target_branch_name)
    if (upstream is None) or upstream.is_local:
        manage_log.log_outcome(
            f"'{target_branch_name}' has no remote upstream, so there is nothing to compare",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
    else:
        _ensure_target_branch_is_not_behind(
            target_branch_name=target_branch_name,
            upstream=upstream,
        )


def _ensure_target_branch_is_not_behind(
    *,
    target_branch_name: str,
    upstream: repo_state.Upstream,
) -> None:
    cmd_fetch_remote = [
        "git",
        "fetch",
        "--prune",
        "--quiet",
        upstream.remote_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_remote)
    ahead_behind_counts = repo_state.count_commits_ahead_behind(
        ref_name=target_branch_name,
        upstream_ref_name=upstream.ref_name,
    )
    if ahead_behind_counts.num_commits_behind > 0:
        manage_log.exit_with_error(
            f"'{target_branch_name}' is {ahead_behind_counts.num_commits_behind} commit(s) behind '{upstream.ref_name}'; run 'git_helpers sync-branch' first",
        )
    if ahead_behind_counts.num_commits_ahead > 0:
        manage_log.log_outcome(
            f"'{target_branch_name}' already has {ahead_behind_counts.num_commits_ahead} commit(s) not on '{upstream.ref_name}'; the next push publishes them too",
            status=manage_log.OutcomeStatus.WARNING,
        )
    else:
        manage_log.log_outcome(
            f"'{target_branch_name}' matches '{upstream.ref_name}'",
            status=manage_log.OutcomeStatus.SUCCESS,
        )


def _choose_squash_message(
    *,
    branch_name: str,
    target_branch_name: str,
    message: str | None,
) -> str:
    manage_log.log_task("choosing the squash commit message")
    if message is not None:
        manage_log.log_outcome(
            "using the message given with --message",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        return message
    else:
        return _read_single_commit_message(
            branch_name=branch_name,
            target_branch_name=target_branch_name,
        )


def _read_single_commit_message(
    *,
    branch_name: str,
    target_branch_name: str,
) -> str:
    cmd_list_branch_commits = [
        "git",
        "log",
        "--format=%h %s",
        f"{target_branch_name}..{branch_name}",
    ]
    branch_commits_text = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_branch_commits,
        raise_error=True,
    )
    branch_commit_lines = branch_commits_text.splitlines()
    branch_has_several_commits = len(branch_commit_lines) > 1
    if branch_has_several_commits:
        manage_log.log_note(
            f"'{branch_name}' has {len(branch_commit_lines)} commits",
            items={"commits": "; ".join(branch_commit_lines)},
        )
        manage_log.exit_with_error("the branch has several commits, so there is no single message to reuse; give the squash commit its message with --message")
    ## a single commit already carries the message the squash should have; `%B` keeps its body too.
    cmd_read_commit_message = [
        "git",
        "log",
        "-1",
        "--format=%B",
        branch_name,
    ]
    branch_commit_message = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_commit_message,
        raise_error=True,
    )
    manage_log.log_outcome(
        "reusing the message of the single commit on the branch",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    return branch_commit_message


def cmd_squash_merge(
    *,
    branch_name: str,
    message: str | None = None,
) -> None:
    """
    Squash a local branch into the current branch as one commit, without pushing.

    Only the squash goes into the commit: the command refuses to start with staged changes, and leaves unstaged edits
    alone. If the branch has one commit, the squash commit reuses its message; if it has several, the squash commit
    takes its message from `--message`.
    """
    repo_state.require_repo()
    target_branch_name = repo_state.get_attached_branch_name()
    _ensure_branch_is_ready_to_squash(
        branch_name=branch_name,
        target_branch_name=target_branch_name,
    )
    _ensure_target_branch_is_current(target_branch_name=target_branch_name)
    squash_message = _choose_squash_message(
        branch_name=branch_name,
        target_branch_name=target_branch_name,
        message=message,
    )
    manage_log.log_task(f"staging the whole change of '{branch_name}' (merge --squash)")
    ## `--squash` stages the change without committing or recording a merge, so the commit below has one parent.
    cmd_merge_squash = [
        "git",
        "merge",
        "--squash",
        branch_name,
    ]
    squash_is_staged = manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_merge_squash,
        raise_error=False,
    )
    if not squash_is_staged:
        manage_log.exit_with_error(
            "the squash stopped (see git output above); fix any conflicts and run 'git commit', or back out with 'git reset --merge'",
        )
    manage_log.log_task("committing the squash")
    cmd_commit_squash = [
        "git",
        "commit",
        "--quiet",
        "-m",
        squash_message,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_commit_squash)
    branch_has_worktree = branch_name in repo_state.branches_with_worktrees()
    if branch_has_worktree:
        clean_up_hint = f"git_helpers remove-worktree {branch_name}"
    else:
        clean_up_hint = f"git branch -D -- {branch_name}"
    manage_log.log_outcome(
        f"squashed '{branch_name}' into '{target_branch_name}' as one commit",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={
            "message": squash_message.splitlines()[0],
            "publish": "git_helpers push",
            "clean up": clean_up_hint,
        },
    )


## } MODULE
