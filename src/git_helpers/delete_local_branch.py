## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_log, manage_shell

## local
from git_helpers import repo_state

##
## === DELETING
##


def delete_if_merged(
    *,
    branch_name: str,
    raise_error: bool,
) -> bool:
    """Delete a local branch the safe way (-d), which git refuses if it has unmerged commits; `True` iff it was deleted."""
    ## `--` separates the flag from the branch name to avoid ambiguity.
    cmd_delete_branch = [
        "git",
        "branch",
        "-d",
        "--",
        branch_name,
    ]
    return manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_delete_branch,
        raise_error=raise_error,
    )


def force_delete(
    *,
    branch_name: str,
    raise_error: bool,
) -> bool:
    """Delete a local branch without git's merge check (-D); `True` iff it was deleted."""
    cmd_force_delete_branch = [
        "git",
        "branch",
        "-D",
        "--",
        branch_name,
    ]
    return manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_force_delete_branch,
        raise_error=raise_error,
    )


def _find_base_with_branch(
    *,
    branch_name: str,
) -> str | None:
    """Return the first remote default branch that provably holds the change of a branch, e.g. as a squash merge; None if none does."""
    for remote_name in repo_state.get_remote_names():
        default_branch_name = repo_state.get_default_branch_name(remote_name=remote_name)
        if default_branch_name is not None:
            base_name = f"{remote_name}/{default_branch_name}"
            branch_is_merged = repo_state.check_branch_is_merged(
                ref_name=branch_name,
                base_name=base_name,
            )
            if branch_is_merged:
                return base_name
    return None


def delete_gone_branch(
    *,
    branch_name: str,
) -> bool:
    """
    Delete a local branch whose upstream was deleted, unless that could lose work; `True` iff it was deleted.

    A deleted upstream does not prove a merge, since a pull request can be closed unmerged. When git refuses the safe
    delete, the branch is force-deleted only if a remote default branch provably holds its change.
    """
    branch_was_deleted = delete_if_merged(
        branch_name=branch_name,
        raise_error=False,
    )
    if branch_was_deleted:
        return True
    manage_log.log_task(f"checking whether '{branch_name}' was squash-merged")
    base_name = _find_base_with_branch(branch_name=branch_name)
    if base_name is None:
        manage_log.log_note(
            f"kept '{branch_name}': its change was not found in any remote default branch",
            items={"delete it anyway": f"git branch -D -- {branch_name}"},
        )
        return False
    manage_log.log_task(f"force-deleting '{branch_name}' (-D): its change is already in '{base_name}'")
    ## git also refuses to delete a branch that is checked out in a worktree, even with -D.
    branch_was_force_deleted = force_delete(
        branch_name=branch_name,
        raise_error=False,
    )
    if not branch_was_force_deleted:
        manage_log.log_note(f"kept '{branch_name}' (could not delete; see the git error above)")
    return branch_was_force_deleted


## } MODULE
