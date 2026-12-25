## { MODULE

##
## === DEPENDENCIES
##

## personal
from huginn import manage_shell

##
## === FETCHING
##


def fetch_remote(
    *,
    remote_name: str,
) -> None:
    """Bring the local tracking refs of one remote up to date; call it with the remote of the ref about to be read."""
    ## `--prune` drops the tracking refs of branches that were deleted on the remote.
    ## `--no-recurse-submodules` stays on this repo: fetching submodules too adds latency and unrelated errors.
    cmd_fetch_remote = [
        "git",
        "fetch",
        "--prune",
        "--no-recurse-submodules",
        "--quiet",
        remote_name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_fetch_remote)


## } MODULE
