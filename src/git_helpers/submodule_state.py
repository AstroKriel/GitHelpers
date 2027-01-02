## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from dataclasses import dataclass
from pathlib import Path

## personal
from huginn import manage_log, manage_shell

## local
from git_helpers import repo_state

##
## === DATA TYPES
##


@dataclass(frozen=True)
class Submodule:
    """
    One submodule as its repo lists it in .gitmodules.

    With a `branch` it is a bookmark, which shows where the work is, so commands move it to the latest commit.
    Without one it is a pin, which holds a version that other work relies on, so commands leave it alone.
    `is_private` means a clone skips it (`update = none`); it stays listed, but its folder is empty until filled.
    """
    name: str
    path: str
    repo_path: Path
    branch: str | None
    is_private: bool

    @property
    def full_path(
        self,
    ) -> Path:
        return self.repo_path / self.path

    @property
    def is_bookmark(
        self,
    ) -> bool:
        return self.branch is not None

    @property
    def is_filled(
        self,
    ) -> bool:
        return (self.full_path / ".git").exists()


##
## === SUBMODULE QUERIES
##


def find_repo_root() -> Path:
    """Return the top folder of the current repo, where .gitmodules is; exit with an error outside a repo."""
    repo_state.require_repo()
    cmd_find_root = [
        "git",
        "rev-parse",
        "--show-toplevel",
    ]
    return Path(manage_shell.query_cmd_and_capture_output(cmd_parts=cmd_find_root))


def find_checked_out_branch(
    repo_path: Path,
) -> str | None:
    """Return the branch checked out in `repo_path`, or None if HEAD is detached."""
    cmd_show_branch = [
        "git",
        "branch",
        "--show-current",
    ]
    branch_name = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_show_branch,
        working_directory=repo_path,
    )
    return branch_name or None


def find_commit_hash(
    *,
    repo_path: Path,
    revision: str,
) -> str | None:
    """Return the full hash that `revision` names in `repo_path`, or None if it names nothing."""
    cmd_find_hash = [
        "git",
        "rev-parse",
        "--verify",
        "--quiet",
        revision,
    ]
    commit_hash = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_hash,
        working_directory=repo_path,
        raise_error=False,
    )
    return commit_hash or None


def find_recorded_commit_hash(
    submodule: Submodule,
) -> str | None:
    """Return the commit that the repo records for a submodule, or None if it is not committed yet."""
    return find_commit_hash(
        repo_path=submodule.repo_path,
        revision=f"HEAD:{submodule.path}",
    )


def find_current_commit_hash(
    submodule: Submodule,
) -> str | None:
    """Return the commit that is checked out in the folder of a submodule."""
    return find_commit_hash(
        repo_path=submodule.full_path,
        revision="HEAD",
    )


def check_is_ancestor(
    *,
    repo_path: Path,
    older_hash: str,
    newer_hash: str,
) -> bool:
    """Whether `newer_hash` contains `older_hash`; False if the repo does not have one of them."""
    cmd_find_merge_base = [
        "git",
        "merge-base",
        older_hash,
        newer_hash,
    ]
    merge_base_hash = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_merge_base,
        working_directory=repo_path,
        raise_error=False,
    )
    return merge_base_hash == older_hash


def list_submodules(
    repo_path: Path,
) -> list[Submodule]:
    """Return the submodules that `repo_path` lists in .gitmodules, without the ones inside them."""
    if not (repo_path / ".gitmodules").is_file():
        return []
    ## prints "submodule.<name>.<setting> <value>", one setting per line
    cmd_read_settings = [
        "git",
        "config",
        "-f",
        ".gitmodules",
        "--get-regexp",
        r"^submodule\..*\.(path|branch|update)$",
    ]
    settings_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_settings,
        working_directory=repo_path,
        raise_error=False,
    )
    settings_by_name: dict[str, dict[str, str]] = {}
    for line in settings_output.splitlines():
        key, _, value = line.partition(" ")
        ## a name may contain dots, so split the setting off from the right
        name, _, setting = key.removeprefix("submodule.").rpartition(".")
        settings_by_name.setdefault(name, {})[setting] = value
    submodules: list[Submodule] = []
    for name, settings in settings_by_name.items():
        if "path" not in settings:
            continue
        branch_name = settings.get("branch")
        if branch_name == ".":
            ## git reads `branch = .` as the branch that the parent repo is on
            branch_name = find_checked_out_branch(repo_path)
        submodules.append(
            Submodule(
                name=name,
                path=settings["path"],
                repo_path=repo_path,
                branch=branch_name,
                is_private=settings.get("update") == "none",
            ),
        )
    return submodules


def get_submodule(
    *,
    repo_path: Path,
    path: str,
) -> Submodule:
    """Return the submodule at `path` in `repo_path`; exit with an error if .gitmodules does not list it."""
    for submodule in list_submodules(repo_path):
        if submodule.path == path.rstrip("/"):
            return submodule
    manage_log.exit_with_error(
        f"'{path}' is not a submodule of {repo_path.name}; give its path as .gitmodules lists it",
    )


## } MODULE
