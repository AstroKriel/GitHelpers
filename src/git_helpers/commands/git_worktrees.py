## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import os
import pathlib
from dataclasses import dataclass

## personal
from huginn import manage_log, manage_shell

## local
from git_helpers import repo_state

##
## === DATA TYPES
##


@dataclass(frozen=True)
class _BranchVerdict:
    """Whether a branch is finished, so deleting it loses no work, and why."""
    is_finished: bool
    reason: str


##
## === HELPERS
##


def _derive_layout_worktree_path(
    *,
    main_worktree_path: pathlib.Path,
    branch_name: str,
) -> pathlib.Path:
    """Return where create-worktree puts a branch: ../<repo-name>-worktrees/<branch-slug>, beside the main checkout."""
    branch_slug = branch_name.replace("/", "-")
    return main_worktree_path.parent / f"{main_worktree_path.name}-worktrees" / branch_slug


def _list_worktree_changes(
    *,
    worktree_path: str,
) -> list[str]:
    """Return one `git status --porcelain` line per uncommitted or untracked change in a worktree."""
    ## removal needs --force when a worktree holds submodules, and --force also discards
    ## uncommitted and untracked work; check for that work first.
    cmd_list_changes = [
        "git",
        "-C",
        worktree_path,
        "status",
        "--porcelain",
    ]
    output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_changes,
        raise_error=True,
    )
    return output.splitlines()


def _relink_submodule_checkouts(
    *,
    old_worktree_path: pathlib.Path,
    new_worktree_path: pathlib.Path,
) -> None:
    """Point each submodule of a moved worktree at its new checkout path; `git worktree repair` leaves their `core.worktree` at the old path."""
    cmd_query_git_dir = [
        "git",
        "-C",
        str(new_worktree_path),
        "rev-parse",
        "--absolute-git-dir",
    ]
    worktree_git_dir = pathlib.Path(
        manage_shell.query_cmd_and_capture_output(
            cmd_parts=cmd_query_git_dir,
            raise_error=True,
        ),
    )
    modules_dir = worktree_git_dir / "modules"
    if not modules_dir.is_dir():
        return
    resolved_old_worktree_path = old_worktree_path.resolve()
    resolved_new_worktree_path = new_worktree_path.resolve()
    ## nested submodules keep their git dirs under modules/<name>/modules/, so search recursively
    for config_path in sorted(modules_dir.rglob("config")):
        submodule_git_dir = config_path.parent
        if not (submodule_git_dir / "HEAD").is_file():
            continue
        cmd_query_checkout = [
            "git",
            "config",
            "--file",
            str(config_path),
            "--get",
            "core.worktree",
        ]
        stored_checkout_path = manage_shell.query_cmd_and_capture_output(
            cmd_parts=cmd_query_checkout,
            raise_error=False,
        )
        if not stored_checkout_path:
            continue
        old_checkout_path = (submodule_git_dir / stored_checkout_path).resolve()
        if not old_checkout_path.is_relative_to(resolved_old_worktree_path):
            continue
        checkout_path_in_worktree = old_checkout_path.relative_to(resolved_old_worktree_path)
        new_checkout_path = resolved_new_worktree_path / checkout_path_in_worktree
        new_stored_checkout_path = os.path.relpath(new_checkout_path, submodule_git_dir)
        cmd_set_checkout = [
            "git",
            "config",
            "--file",
            str(config_path),
            "core.worktree",
            new_stored_checkout_path,
        ]
        manage_shell.run_cmd_and_show_output(cmd_parts=cmd_set_checkout)


##
## === WORKTREE COMMANDS
##


def cmd_create_worktree(
    *,
    branch_name: str,
    worktree_path: str | None = None,
    base: str | None = None,
) -> None:
    """
    Create a worktree for a branch, initialising submodules automatically.

    Defaults the path to ../<repo-name>-worktrees/<branch-slug> (sibling of the main checkout).
    When base is given, branch_name is created fresh from it (git refuses if branch_name
    already exists); otherwise an existing branch_name is worktree'd as-is.
    """
    repo_state.require_repo()
    if worktree_path is None:
        manage_log.log_task("deriving default worktree path from repo name and branch")
        main_worktree_path = repo_state.find_main_worktree_path()
        layout_worktree_path = _derive_layout_worktree_path(
            main_worktree_path=main_worktree_path,
            branch_name=branch_name,
        )
        worktree_path = str(layout_worktree_path)
    manage_log.log_task("creating worktree")
    if base is None:
        cmd_worktree_add = [
            "git",
            "worktree",
            "add",
            worktree_path,
            branch_name,
        ]
    else:
        manage_log.log_note(
            "creating branch from base",
            items={"base": base},
        )
        ## `-b` creates branch_name fresh from base in the same step; the
        ## repo this command is run from is never switched or checked out into.
        ## `--no-track`: git auto-tracks a remote-tracking base (e.g. upstream/development)
        ## otherwise, which is wrong: branch_name should track its own remote counterpart once
        ## pushed, not the ref it was branched from (same reasoning as create-branch-from-remote).
        cmd_worktree_add = [
            "git",
            "worktree",
            "add",
            worktree_path,
            "-b",
            branch_name,
            "--no-track",
            base,
        ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_worktree_add)
    manage_log.log_task("initialising submodules")
    ## `git -C` runs the submodule command from inside the new worktree without
    ## changing the shell's working directory.
    cmd_submodule_init = [
        "git",
        "-C",
        worktree_path,
        "submodule",
        "update",
        "--init",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_submodule_init)
    manage_log.log_task("configuring upstream tracking")
    remote_name = repo_state.find_default_remote_name()
    if remote_name is None:
        manage_log.log_outcome(
            "no remote configured, so there is no upstream to set",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
    elif repo_state.remote_branch_exists(remote_name, branch_name):
        manage_log.log_outcome(
            f"'{remote_name}/{branch_name}' exists, so setting it as the upstream; "
            "push and pull then need no arguments, and cleanup can tell when it is deleted",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        cmd_set_upstream = [
            "git",
            "-C",
            worktree_path,
            "branch",
            "--set-upstream-to",
            f"{remote_name}/{branch_name}",
            branch_name,
        ]
        manage_shell.run_cmd_and_show_output(cmd_parts=cmd_set_upstream)
    else:
        manage_log.log_outcome(
            f"'{remote_name}/{branch_name}' is not on the remote yet; "
            "run 'git_helpers push' inside the worktree to publish it and set the upstream",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
    manage_log.log_outcome(
        f"created worktree for '{branch_name}' at '{worktree_path}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_remove_worktree(
    *,
    branch_name: str,
) -> None:
    """Remove the worktree for a branch and delete the local branch in one step."""
    repo_state.require_repo()
    manage_log.log_task("finding worktree for branch")
    worktrees = repo_state.list_worktrees()
    ## index 0 is the main checkout; never remove it
    matched_worktree = next(
        (_worktree for _worktree in worktrees[1:] if _worktree.get("branch") == branch_name),
        None,
    )
    if matched_worktree is None:
        manage_log.exit_with_error(f"no worktree found for branch '{branch_name}'")
    worktree_path = matched_worktree["path"]
    manage_log.log_task("checking the worktree has no uncommitted or untracked work")
    worktree_changes = _list_worktree_changes(worktree_path=worktree_path)
    if worktree_changes:
        manage_log.log_note(
            "uncommitted or untracked work",
            items={"changes": "; ".join(worktree_changes)},
        )
        manage_log.exit_with_error(f"worktree for '{branch_name}' has work that removal would discard; commit or stash it first")
    manage_log.log_outcome(
        "worktree is clean",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    manage_log.log_task("removing worktree (--force for submodules)")
    ## --force is required when the worktree contains submodules; without it git
    ## refuses because submodule .git dirs look like nested repositories.
    cmd_remove = [
        "git",
        "worktree",
        "remove",
        "--force",
        worktree_path,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_remove)
    manage_log.log_task("deleting local branch (-d)")
    cmd_delete_branch = [
        "git",
        "branch",
        "-d",
        "--",
        branch_name,
    ]
    branch_was_deleted = manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_delete_branch,
        raise_error=False,
    )
    if branch_was_deleted:
        branch_verdict = None
    else:
        branch_verdict = _get_branch_verdict(
            branch_name=branch_name,
            main_branch_name=worktrees[0].get("branch"),
        )
    if branch_verdict is None:
        manage_log.log_outcome(
            f"removed worktree for '{branch_name}'",
            status=manage_log.OutcomeStatus.SUCCESS,
            items={"worktree path": worktree_path},
        )
    elif branch_verdict.is_finished:
        _force_delete_branch(branch_name=branch_name)
        manage_log.log_outcome(
            f"removed worktree for '{branch_name}' and force-deleted the branch: {branch_verdict.reason}",
            status=manage_log.OutcomeStatus.SUCCESS,
            items={"worktree path": worktree_path},
        )
    else:
        manage_log.log_outcome(
            f"removed worktree for '{branch_name}' but kept the branch: {branch_verdict.reason}",
            status=manage_log.OutcomeStatus.WARNING,
            items={
                "worktree path": worktree_path,
                "delete it anyway": f"git branch -D -- {branch_name}",
            },
        )


def _get_branch_verdict(
    *,
    branch_name: str,
    main_branch_name: str | None,
) -> _BranchVerdict:
    """Decide whether a branch that `git branch -d` refused is finished: its change is in the main checkout branch, or its pushed remote branch was deleted."""
    manage_log.log_task("checking whether the branch work is finished")
    if main_branch_name is None:
        main_branch_text = "the main checkout (detached HEAD)"
        branch_is_in_main = False
    else:
        main_branch_text = f"'{main_branch_name}'"
        branch_is_in_main = repo_state.check_branch_is_merged(
            ref_name=branch_name,
            base_name=main_branch_name,
        )
    upstream = repo_state.find_upstream(branch_name=branch_name)
    if branch_is_in_main:
        return _BranchVerdict(
            is_finished=True,
            reason=f"its change is already in {main_branch_text}, e.g. as a squash merge",
        )
    elif upstream is None:
        return _BranchVerdict(
            is_finished=False,
            reason=f"it was never pushed and its change is not in {main_branch_text}",
        )
    elif upstream.is_local:
        return _BranchVerdict(
            is_finished=False,
            reason=f"its upstream is the local branch '{upstream.branch_name}' and its change is not in {main_branch_text}",
        )
    else:
        remote_branch_is_present = repo_state.remote_branch_exists(
            remote_name=upstream.remote_name,
            branch_name=upstream.branch_name,
        )
        if remote_branch_is_present:
            return _BranchVerdict(
                is_finished=False,
                reason=f"'{upstream.ref_name}' still exists; merge or close it first",
            )
        else:
            return _BranchVerdict(
                is_finished=True,
                reason=f"'{upstream.ref_name}' was deleted from the remote, e.g. after its pull request merged",
            )


def _force_delete_branch(
    *,
    branch_name: str,
) -> None:
    manage_log.log_task("force-deleting local branch (-D)")
    cmd_force_delete_branch = [
        "git",
        "branch",
        "-D",
        "--",
        branch_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_force_delete_branch)


def cmd_prune_worktrees() -> None:
    """Remove worktrees whose upstream branch has been deleted and delete their local branches."""
    repo_state.require_repo()
    manage_log.log_task("refreshing remote-tracking refs (fetch --prune)")
    cmd_fetch_prune = [
        "git",
        "fetch",
        "--prune",
        "--quiet",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_prune)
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
    gone_branches = {_line.split()[0] for _line in branch_tracking_output.splitlines() if "[gone]" in _line}
    manage_log.log_task("finding worktrees checked out on [gone] branches")
    worktrees = repo_state.list_worktrees()
    ## index 0 is the main checkout; never prune it
    prunable_worktrees = [_worktree for _worktree in worktrees[1:] if _worktree.get("branch") in gone_branches]
    if not prunable_worktrees:
        manage_log.log_outcome(
            "no prunable worktrees",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    removed_worktree_paths: list[str] = []
    kept_worktree_paths: list[str] = []
    kept_branches: list[str] = []
    for worktree in prunable_worktrees:
        worktree_path = worktree["path"]
        branch_name = worktree["branch"]
        manage_log.log_task(f"checking '{worktree_path}' has no uncommitted or untracked work")
        worktree_changes = _list_worktree_changes(worktree_path=worktree_path)
        if worktree_changes:
            kept_worktree_paths.append(worktree_path)
            manage_log.log_outcome(
                f"kept '{worktree_path}': removal would discard its uncommitted or untracked work",
                status=manage_log.OutcomeStatus.WARNING,
                items={"changes": "; ".join(worktree_changes)},
            )
        else:
            manage_log.log_task(f"removing worktree '{worktree_path}'")
            cmd_remove = [
                "git",
                "worktree",
                "remove",
                "--force",
                worktree_path,
            ]
            manage_shell.run_cmd_and_show_output(cmd_parts=cmd_remove)
            removed_worktree_paths.append(worktree_path)
            manage_log.log_task(f"deleting local branch '{branch_name}' (-d)")
            cmd_delete_branch = [
                "git",
                "branch",
                "-d",
                "--",
                branch_name,
            ]
            branch_was_deleted = manage_shell.run_cmd_and_show_output(
                cmd_parts=cmd_delete_branch,
                raise_error=False,
            )
            if not branch_was_deleted:
                kept_branches.append(branch_name)
                manage_log.log_note(
                    f"kept '{branch_name}' (unmerged commits; likely squash-merged: "
                    "run 'git_helpers force-delete-gone' to force-delete all [gone] branches with -D)",
                )
    all_prune_items = {
        "removed worktrees": " ".join(removed_worktree_paths),
        "kept worktrees": " ".join(kept_worktree_paths),
        "kept branches": " ".join(kept_branches),
    }
    prune_items = {_label: _value for _label, _value in all_prune_items.items() if _value}
    if kept_worktree_paths or kept_branches:
        manage_log.log_outcome(
            f"removed {len(removed_worktree_paths)} of {len(prunable_worktrees)} worktree(s); kept some work",
            status=manage_log.OutcomeStatus.WARNING,
            items=prune_items,
        )
    else:
        manage_log.log_outcome(
            f"removed {len(prunable_worktrees)} worktree(s) and deleted their branches",
            status=manage_log.OutcomeStatus.SUCCESS,
            items=prune_items,
        )


def cmd_rename_branch(
    *,
    new_name: str,
) -> None:
    """
    Rename the current branch; move and relink its worktree if it sits where create-worktree puts it.

    A worktree at ../<repo-name>-worktrees/<old-branch-slug> moves to ../<repo-name>-worktrees/<new-branch-slug>;
    aborts before touching anything if that path already exists on disk. A worktree anywhere else stays where it is.
    """
    repo_state.require_repo()
    old_name = repo_state.get_attached_branch_name()
    manage_log.log_task("checking for a linked worktree on this branch")
    worktrees = repo_state.list_worktrees()
    matched_worktree = next(
        (_worktree for _worktree in worktrees[1:] if _worktree.get("branch") == old_name),
        None,
    )
    old_worktree_path: pathlib.Path | None = None
    new_worktree_path: pathlib.Path | None = None
    main_worktree: pathlib.Path | None = None
    if matched_worktree:
        matched_worktree_path = pathlib.Path(matched_worktree["path"])
        main_worktree_path = repo_state.find_main_worktree_path()
        layout_old_worktree_path = _derive_layout_worktree_path(
            main_worktree_path=main_worktree_path,
            branch_name=old_name,
        )
        if matched_worktree_path.resolve() == layout_old_worktree_path.resolve():
            old_worktree_path = matched_worktree_path
            main_worktree = main_worktree_path
            new_worktree_path = _derive_layout_worktree_path(
                main_worktree_path=main_worktree_path,
                branch_name=new_name,
            )
            if new_worktree_path.exists():
                manage_log.exit_with_error(f"target worktree path '{new_worktree_path}' already exists")
        else:
            manage_log.log_note(
                "the worktree on this branch is not where create-worktree puts it, so it stays where it is",
                items={
                    "worktree path": matched_worktree_path,
                    "create-worktree path": layout_old_worktree_path,
                },
            )
    manage_log.log_task("renaming branch")
    cmd_branch_rename = ["git", "branch", "-m", old_name, new_name]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_branch_rename)
    manage_log.log_outcome(
        f"renamed branch '{old_name}' to '{new_name}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    if old_worktree_path is not None and new_worktree_path is not None and main_worktree is not None:
        manage_log.log_task("moving worktree directory")
        old_worktree_path.rename(new_worktree_path)
        manage_log.log_task("relinking worktree")
        ## run repair via the main worktree so the cwd is always valid, even when
        ## called from inside the worktree that was just moved.
        cmd_repair = [
            "git",
            "-C",
            str(main_worktree),
            "worktree",
            "repair",
            str(new_worktree_path),
        ]
        manage_shell.run_cmd_and_show_output(cmd_parts=cmd_repair)
        manage_log.log_task("relinking submodules")
        _relink_submodule_checkouts(
            old_worktree_path=old_worktree_path,
            new_worktree_path=new_worktree_path,
        )
        manage_log.log_outcome(
            f"moved worktree to '{new_worktree_path}'",
            status=manage_log.OutcomeStatus.SUCCESS,
            items={"old worktree path": old_worktree_path},
        )


## } MODULE
