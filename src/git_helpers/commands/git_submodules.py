## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import re
from dataclasses import dataclass, field
from pathlib import Path

## personal
from huginn import manage_log, manage_shell

## local
from git_helpers import repo_state, submodule_state

##
## === DATA TYPES
##


@dataclass
class _UpdateReport:
    """What `update-submodules` could not do, for the summary at its end."""
    failed: dict[str, str] = field(default_factory=dict)
    left_alone: dict[str, str] = field(default_factory=dict)

##
## === HELPERS
##


def _detect_default_branch_from_local(
    path: str,
) -> str | None:
    """Detect the default branch of a cloned repo via origin/HEAD; returns None if not set."""
    ## symbolic-ref gives e.g. "origin/main"; strip the remote prefix to get just "main".
    cmd_detect_local_branch = [
        "git",
        "-C",
        path,
        "symbolic-ref",
        "--short",
        "refs/remotes/origin/HEAD",
    ]
    output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_detect_local_branch,
        raise_error=False,
    )
    if not output:
        return None
    _, _, branch_name = output.partition("/")
    return branch_name or None


def _read_gitmodules_branch(
    submodule_path: str,
) -> str | None:
    """Read the tracked branch for a submodule from .gitmodules; returns None if not configured."""
    ## .gitmodules keys submodules by name, not path; find the name whose path matches first.
    ## `--get-regexp` output format: "submodule.<name>.path <value>" (one entry per line).
    cmd_read_gitmodules_paths = [
        "git",
        "config",
        "-f",
        ".gitmodules",
        "--get-regexp",
        r"submodule\..*\.path",
    ]
    path_entries = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_gitmodules_paths,
        raise_error=False,
    )
    for line in path_entries.splitlines():
        key, _, value = line.partition(" ")
        if value.strip() != submodule_path:
            continue
        ## key is "submodule.<name>.path"; strip prefix and suffix to extract <name>.
        ## avoids splitting on "." so names containing dots are handled correctly.
        submodule_name = key.removeprefix("submodule.").removesuffix(".path")
        cmd_read_gitmodules_branch = [
            "git",
            "config",
            "-f",
            ".gitmodules",
            f"submodule.{submodule_name}.branch",
        ]
        branch_name = manage_shell.query_cmd_and_capture_output(
            cmd_parts=cmd_read_gitmodules_branch,
            raise_error=False,
        )
        return branch_name or None
    return None


def _detect_default_branch_from_url(
    url: str,
) -> str | None:
    """Query a remote URL for its default branch without cloning; returns None if undetectable."""
    ## `git ls-remote --symref <url> HEAD` prints "ref: refs/heads/<branch>\tHEAD" on the first
    ## line when the remote has HEAD pointing to a branch, which most hosted repos do.
    cmd_detect_remote_branch = [
        "git",
        "ls-remote",
        "--symref",
        url,
        "HEAD",
    ]
    output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_detect_remote_branch,
        raise_error=False,
    )
    for line in output.splitlines():
        if line.startswith("ref:") and ("HEAD" in line):
            ## format: "ref: refs/heads/main\tHEAD"
            ref_part = line.split("\t")[0].replace("ref:", "").strip()
            _, _, branch_name = ref_part.rpartition("/")
            return branch_name or None
    return None


def _split_repo_url(
    url: str,
) -> tuple[str, str] | None:
    """Split the address of a hosted repo into "<host>/<owner>" and "<repo>"; None for anything else, e.g. a local path."""
    ## covers git@host:owner/repo, ssh://git@host/owner/repo, and https://host/owner/repo
    url_match = re.fullmatch(
        r"(?:\w+://(?:[^@/]+@)?|[^@/:]+@)(?P<host>[^/:]+)(?::\d+/|[:/])(?P<owner>.+)/(?P<repo>[^/]+)/?",
        url,
    )
    if url_match is None:
        return None
    host_and_owner = f"{url_match['host']}/{url_match['owner']}".lower()
    return host_and_owner, url_match["repo"]


def _shorten_url_for_same_owner(
    url: str,
) -> str:
    """
    Return `../<repo>` if the repo has the same host and owner as this one, otherwise `url` unchanged.

    Git fetches a relative address the way the parent was cloned, so a clone over https needs no ssh key.
    """
    ## git resolves a relative address against the remote of the current branch, or else against origin
    remote_name = None
    branch_name = repo_state.find_current_branch_name()
    if branch_name is not None:
        cmd_read_branch_remote = [
            "git",
            "config",
            f"branch.{branch_name}.remote",
        ]
        remote_name = manage_shell.query_cmd_and_capture_output(
            cmd_parts=cmd_read_branch_remote,
            raise_error=False,
        )
    if not remote_name:
        remote_name = "origin"
    cmd_read_remote_url = [
        "git",
        "config",
        f"remote.{remote_name}.url",
    ]
    parent_url = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_remote_url,
        raise_error=False,
    )
    parent_parts = _split_repo_url(parent_url)
    submodule_parts = _split_repo_url(url)
    if (parent_parts is None) or (submodule_parts is None):
        return url
    parent_owner, _ = parent_parts
    submodule_owner, submodule_repo = submodule_parts
    if parent_owner != submodule_owner:
        return url
    return f"../{submodule_repo}"


def _find_remote_name(
    repo_path: Path,
) -> str | None:
    """Return 'origin' if the repo at `repo_path` has it, otherwise its first remote, or None without remotes."""
    cmd_list_remotes = [
        "git",
        "remote",
    ]
    remotes_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_remotes,
        working_directory=repo_path,
    )
    remote_names = remotes_output.splitlines()
    if "origin" in remote_names:
        return "origin"
    elif remote_names:
        return remote_names[0]
    else:
        return None


def _set_gitmodules_value(
    *,
    repo_path: Path,
    submodule_name: str,
    setting: str,
    value: str,
) -> None:
    cmd_set_value = [
        "git",
        "config",
        "-f",
        ".gitmodules",
        f"submodule.{submodule_name}.{setting}",
        value,
    ]
    manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_set_value,
        working_directory=repo_path,
    )


##
## === UPDATE HELPERS
##


def _list_pins_in_place(
    repo_path: Path,
) -> list[submodule_state.Submodule]:
    """Return the filled pins of a repo whose folder holds the commit that the repo records."""
    pins_in_place: list[submodule_state.Submodule] = []
    for submodule in submodule_state.list_submodules(repo_path):
        if submodule.is_bookmark or (not submodule.is_filled):
            continue
        recorded_hash = submodule_state.find_recorded_commit_hash(submodule)
        current_hash = submodule_state.find_current_commit_hash(submodule)
        if recorded_hash == current_hash:
            pins_in_place.append(submodule)
    return pins_in_place


def _find_bookmark_problem(
    *,
    submodule: submodule_state.Submodule,
    remote_ref: str,
) -> str | None:
    """Return why a bookmark should not be moved, or None if moving it loses nothing."""
    current_branch = submodule_state.find_checked_out_branch(submodule.full_path)
    if current_branch == submodule.branch:
        return None
    if current_branch is not None:
        return f"on {current_branch}, not {submodule.branch}"
    ## detached HEAD is how git leaves a fresh clone; only a commit that exists nowhere else would be lost
    current_hash = submodule_state.find_current_commit_hash(submodule)
    remote_hash = submodule_state.find_commit_hash(
        repo_path=submodule.full_path,
        revision=remote_ref,
    )
    if (current_hash is None) or (remote_hash is None):
        return f"could not compare it with {remote_ref}"
    is_on_remote = submodule_state.check_is_ancestor(
        repo_path=submodule.full_path,
        older_hash=current_hash,
        newer_hash=remote_hash,
    )
    if is_on_remote:
        return None
    return f"detached at a commit that is not on {submodule.branch}"


def _update_bookmark(
    *,
    submodule: submodule_state.Submodule,
    shown_path: str,
    report: _UpdateReport,
) -> None:
    """Put a bookmark on its branch and bring it up to date; note in `report` if that is not possible."""
    assert submodule.branch is not None
    manage_log.log_task(f"updating {shown_path} to the latest commit on {submodule.branch}")
    remote_name = _find_remote_name(submodule.full_path)
    if remote_name is None:
        report.failed[shown_path] = "no remote"
        return
    cmd_fetch = [
        "git",
        "fetch",
        remote_name,
    ]
    is_fetched = manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_fetch,
        working_directory=submodule.full_path,
        raise_error=False,
    )
    if not is_fetched:
        report.failed[shown_path] = "could not fetch"
        return
    remote_ref = f"{remote_name}/{submodule.branch}"
    problem = _find_bookmark_problem(
        submodule=submodule,
        remote_ref=remote_ref,
    )
    if problem is not None:
        report.left_alone[shown_path] = problem
        manage_log.log_outcome(
            f"left {shown_path} alone: {problem}",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    ## `switch` only ever takes a branch, while `checkout` could read the name as a file and discard its changes
    cmd_switch_branch = [
        "git",
        "switch",
        submodule.branch,
    ]
    ## a branch with its own commits is never merged or rebased here; the user decides how to combine the two
    cmd_fast_forward = [
        "git",
        "merge",
        "--ff-only",
        remote_ref,
    ]
    for cmd_parts in [cmd_switch_branch, cmd_fast_forward]:
        is_done = manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_parts,
            working_directory=submodule.full_path,
            raise_error=False,
        )
        if not is_done:
            report.failed[shown_path] = f"could not bring {submodule.branch} up to date with {remote_ref}"
            return
    manage_log.log_outcome(
        f"{shown_path} is up to date",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def _restore_pins(
    *,
    pins: list[submodule_state.Submodule],
    shown_repo_path: str,
    report: _UpdateReport,
) -> None:
    """Check out the recorded commit of each pin again, after an update of its repo changed which commit that is."""
    for pin in pins:
        recorded_hash = submodule_state.find_recorded_commit_hash(pin)
        current_hash = submodule_state.find_current_commit_hash(pin)
        if (recorded_hash is None) or (recorded_hash == current_hash):
            continue
        shown_path = f"{shown_repo_path}/{pin.path}"
        manage_log.log_task(f"moving the pin {shown_path} to the version that {shown_repo_path} now asks for")
        ## `--checkout` overrides `update = none`, which would skip a private one that is filled
        cmd_restore_pin = [
            "git",
            "submodule",
            "update",
            "--checkout",
            "--",
            pin.path,
        ]
        is_restored = manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_restore_pin,
            working_directory=pin.repo_path,
            raise_error=False,
        )
        if not is_restored:
            report.failed[shown_path] = f"could not check out {recorded_hash[:7]}"


def _update_submodules_of(
    *,
    repo_path: Path,
    shown_prefix: str,
    report: _UpdateReport,
) -> None:
    """Update the bookmarks of a repo, then the ones inside them; what is inside a pin belongs to that version."""
    for submodule in submodule_state.list_submodules(repo_path):
        shown_path = f"{shown_prefix}{submodule.path}"
        if not submodule.is_filled:
            if submodule.is_private:
                report.left_alone[shown_path] = "private, and not filled here"
            else:
                ## `--checkout`: a clone from when it was private still has `update = none` in its own config
                report.left_alone[shown_path] = (
                    f"empty; fill it with: git -C {repo_path} submodule update --init --checkout {submodule.path}"
                )
            continue
        if not submodule.is_bookmark:
            recorded_hash = submodule_state.find_recorded_commit_hash(submodule)
            current_hash = submodule_state.find_current_commit_hash(submodule)
            if recorded_hash == current_hash:
                report.left_alone[shown_path] = "a pin"
            else:
                report.left_alone[shown_path] = "a pin, and not at the version that its repo records"
            continue
        pins_in_place = _list_pins_in_place(submodule.full_path)
        _update_bookmark(
            submodule=submodule,
            shown_path=shown_path,
            report=report,
        )
        _restore_pins(
            pins=pins_in_place,
            shown_repo_path=shown_path,
            report=report,
        )
        _update_submodules_of(
            repo_path=submodule.full_path,
            shown_prefix=f"{shown_path}/",
            report=report,
        )


##
## === RECORD HELPERS
##


def _find_record_problem(
    *,
    submodule: submodule_state.Submodule,
    recorded_hash: str,
    current_hash: str,
) -> str | None:
    """Return why the commit in the folder of a bookmark should not be recorded, or None if it should."""
    current_branch = submodule_state.find_checked_out_branch(submodule.full_path)
    if current_branch != submodule.branch:
        return f"not on {submodule.branch}"
    is_behind = submodule_state.check_is_ancestor(
        repo_path=submodule.full_path,
        older_hash=current_hash,
        newer_hash=recorded_hash,
    )
    if is_behind:
        return "behind the recorded commit; run update-submodules first"
    return None


def _record_bookmarks_of(
    *,
    repo_path: Path,
    shown_repo_path: str,
) -> int:
    """Commit the new position of each bookmark that moved, innermost first; returns how many were recorded."""
    num_recorded_inside = 0
    bookmarks: list[submodule_state.Submodule] = []
    for submodule in submodule_state.list_submodules(repo_path):
        if submodule.is_bookmark and submodule.is_filled:
            bookmarks.append(submodule)
    if not bookmarks:
        return 0
    ## a commit made inside a submodule moves it, so its parent has to come after it
    for bookmark in bookmarks:
        num_recorded_inside += _record_bookmarks_of(
            repo_path=bookmark.full_path,
            shown_repo_path=f"{shown_repo_path}/{bookmark.path}",
        )
    manage_log.log_task(f"recording the bookmarks of {shown_repo_path}")
    moved_hashes: dict[str, tuple[str, str]] = {}
    for bookmark in bookmarks:
        recorded_hash = submodule_state.find_recorded_commit_hash(bookmark)
        current_hash = submodule_state.find_current_commit_hash(bookmark)
        if (recorded_hash is None) or (current_hash is None) or (recorded_hash == current_hash):
            continue
        problem = _find_record_problem(
            submodule=bookmark,
            recorded_hash=recorded_hash,
            current_hash=current_hash,
        )
        if problem is None:
            moved_hashes[bookmark.path] = (recorded_hash, current_hash)
        else:
            manage_log.log_outcome(
                f"left {bookmark.path} alone: {problem}",
                status=manage_log.OutcomeStatus.SKIPPED,
            )
    if not moved_hashes:
        manage_log.log_outcome(
            "nothing to record",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        return num_recorded_inside
    if submodule_state.find_checked_out_branch(repo_path) is None:
        manage_log.log_outcome(
            f"left {shown_repo_path} alone: a commit on a detached HEAD belongs to no branch",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return num_recorded_inside
    cmd_list_staged = [
        "git",
        "diff",
        "--cached",
        "--name-only",
        "--ignore-submodules=none",
    ]
    staged_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_staged,
        working_directory=repo_path,
    )
    if staged_output:
        manage_log.log_outcome(
            f"left {shown_repo_path} alone: staged changes would end up in the same commit",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return num_recorded_inside
    for path, (_, current_hash) in moved_hashes.items():
        ## unlike `git add`, this does not depend on the `ignore` setting of the submodule
        cmd_stage_pointer = [
            "git",
            "update-index",
            "--cacheinfo",
            f"160000,{current_hash},{path}",
        ]
        manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_stage_pointer,
            working_directory=repo_path,
        )
    ## the message gives only hashes or a count, since anyone can read it, also when the submodule is private
    num_moved = len(moved_hashes)
    if num_moved == 1:
        path, (recorded_hash, current_hash) = next(iter(moved_hashes.items()))
        commit_msg = f"bump-dep({path}): {recorded_hash[:7]} -> {current_hash[:7]}."
    else:
        commit_msg = f"bump-repo: {num_moved} submodule pointers -> their latest commits."
    cmd_commit_pointers = [
        "git",
        "commit",
        "-m",
        commit_msg,
    ]
    manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_commit_pointers,
        working_directory=repo_path,
    )
    manage_log.log_outcome(
        f"recorded {num_moved} bookmark(s) in {shown_repo_path}",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    return num_recorded_inside + num_moved


##
## === ACCESS HELPERS
##


def _ensure_gitmodules_unchanged(
    repo_path: Path,
) -> None:
    """Exit with an error if .gitmodules has uncommitted edits, since they would end up in the commit."""
    cmd_list_edits = [
        "git",
        "status",
        "--porcelain",
        "--",
        ".gitmodules",
    ]
    edits_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_edits,
        working_directory=repo_path,
    )
    if edits_output:
        manage_log.exit_with_error(".gitmodules has uncommitted changes; commit or undo them first")


def _commit_gitmodules(
    *,
    repo_path: Path,
    commit_msg: str,
) -> None:
    """Commit .gitmodules alone, so that anything else that is staged stays staged."""
    cmd_commit_gitmodules = [
        "git",
        "commit",
        "-m",
        commit_msg,
        "--",
        ".gitmodules",
    ]
    manage_shell.run_cmd_and_show_output(
        cmd_parts=cmd_commit_gitmodules,
        working_directory=repo_path,
    )


##
## === SUBMODULE COMMANDS
##


def cmd_update_submodules() -> None:
    """Bring every bookmark up to date with its branch, also the ones inside other submodules; leave pins alone."""
    root_path = submodule_state.find_repo_root()
    report = _UpdateReport()
    _update_submodules_of(
        repo_path=root_path,
        shown_prefix="",
        report=report,
    )
    if report.left_alone:
        manage_log.log_note(
            "left alone",
            items=report.left_alone,
        )
    if report.failed:
        manage_log.log_note(
            "could not be updated",
            items=report.failed,
        )
        manage_log.exit_with_error(f"{len(report.failed)} submodule(s) could not be updated")
    manage_log.log_outcome(
        "submodules updated",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_record_submodules() -> None:
    """Commit the new position of every bookmark that moved, innermost repo first, then this one; nothing is pushed."""
    root_path = submodule_state.find_repo_root()
    num_recorded = _record_bookmarks_of(
        repo_path=root_path,
        shown_repo_path=root_path.name,
    )
    manage_log.log_outcome(
        f"recorded {num_recorded} bookmark(s) in total",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_fix_submodule(
    *,
    path: str,
    branch: str | None = None,
) -> None:
    """Repair a submodule stuck in detached HEAD: checkout default branch, pull, bump parent pointer."""
    repo_state.require_repo()
    if branch is None:
        manage_log.log_task("reading tracked branch from .gitmodules")
        branch = _read_gitmodules_branch(path)
    if branch is None:
        manage_log.log_task("detecting default branch of the submodule")
        branch = _detect_default_branch_from_local(path)
    if branch is None:
        manage_log.exit_with_error(
            f"could not detect tracked branch for '{path}'; "
            "pass it explicitly: fix-submodule --path <path> --branch <branch>",
        )
    recorded_hash = submodule_state.find_commit_hash(
        repo_path=Path("."),
        revision=f"HEAD:{path.rstrip('/')}",
    )
    manage_log.log_task(f"checking out {branch} inside the submodule")
    ## `git -C <path>` runs the command as if cwd were <path>; avoids needing
    ## to actually cd in and out of the submodule directory.
    cmd_checkout_branch = [
        "git",
        "-C",
        path,
        "checkout",
        branch,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_checkout_branch)
    manage_log.log_task("pulling latest commits inside the submodule")
    cmd_pull_submodule = [
        "git",
        "-C",
        path,
        "pull",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_pull_submodule)
    manage_log.log_task("staging updated submodule pointer in parent repo")
    ## staging the submodule path tells the parent to record the new HEAD commit hash.
    cmd_stage_submodule = [
        "git",
        "add",
        path,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_stage_submodule)
    manage_log.log_task("committing updated pointer in parent repo")
    current_hash = submodule_state.find_commit_hash(
        repo_path=Path(path),
        revision="HEAD",
    )
    cmd_commit_pointer = [
        "git",
        "commit",
        "-m",
        f"bump-dep({path.rstrip('/')}): {str(recorded_hash)[:7]} -> {str(current_hash)[:7]}.",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_commit_pointer)
    manage_log.log_outcome(
        f"repaired '{path}' and bumped parent pointer",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={"branch": branch},
    )


def cmd_add_submodule(
    *,
    url: str,
    name: str,
    branch: str | None = None,
    pinned: bool = False,
    private: bool = False,
) -> None:
    """Add a submodule as a bookmark on its branch, or with `pinned` as a pin, and commit .gitmodules + pointer."""
    repo_state.require_repo()
    if pinned and (branch is not None):
        manage_log.exit_with_error("a pin follows no branch; pass either --pinned or --branch")
    if (branch is None) and (not pinned):
        manage_log.log_task("detecting default branch from remote")
        branch = _detect_default_branch_from_url(url)
        if branch is None:
            manage_log.exit_with_error(
                f"could not detect default branch for '{url}'; "
                "pass it explicitly: add-submodule --url <url> --name <name> --branch <branch>",
            )
    manage_log.log_task("adding submodule")
    stored_url = _shorten_url_for_same_owner(url)
    ## `submodule add` clones the remote into <name> and registers it in .gitmodules.
    cmd_add_submodule = [
        "git",
        "submodule",
        "add",
        stored_url,
        name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_add_submodule)
    if branch is None:
        role = "a pin"
    else:
        role = f"a bookmark on {branch}"
        manage_log.log_task(f"setting tracked branch to {branch} in .gitmodules")
        ## the `branch` setting is what makes it a bookmark, which update-submodules moves.
        _set_gitmodules_value(
            repo_path=Path("."),
            submodule_name=name,
            setting="branch",
            value=branch,
        )
    if private:
        manage_log.log_task("marking it private in .gitmodules")
        _set_gitmodules_value(
            repo_path=Path("."),
            submodule_name=name,
            setting="update",
            value="none",
        )
        role = f"{role}; private, so a clone skips it"
    manage_log.log_task("staging .gitmodules and submodule pointer")
    cmd_stage_gitmodules = [
        "git",
        "add",
        ".gitmodules",
        name,
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_stage_gitmodules)
    manage_log.log_task("committing")
    cmd_commit_submodule = [
        "git",
        "commit",
        "-m",
        f"add-dep({name}): {role}.",
    ]
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_commit_submodule)
    manage_log.log_outcome(
        f"added submodule '{name}' as {role}",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={"url": stored_url},
    )


def cmd_mark_submodule_private(
    *,
    path: str,
) -> None:
    """Mark a submodule private, so that a clone skips it but still lists it, and commit that."""
    root_path = submodule_state.find_repo_root()
    submodule = submodule_state.get_submodule(
        repo_path=root_path,
        path=path,
    )
    if submodule.is_private:
        manage_log.log_outcome(
            f"'{submodule.path}' is already marked private",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    _ensure_gitmodules_unchanged(root_path)
    manage_log.log_task(f"marking {submodule.path} private")
    _set_gitmodules_value(
        repo_path=root_path,
        submodule_name=submodule.name,
        setting="update",
        value="none",
    )
    _commit_gitmodules(
        repo_path=root_path,
        commit_msg=f"update-content(.gitmodules): mark {submodule.path} private; a clone skips it.",
    )
    manage_log.log_outcome(
        f"'{submodule.path}' is marked private; who can open its repo is set on its host, not here",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def cmd_mark_submodule_public(
    *,
    path: str,
) -> None:
    """Reverse mark-submodule-private, so that a clone fills the submodule again, and commit that."""
    root_path = submodule_state.find_repo_root()
    submodule = submodule_state.get_submodule(
        repo_path=root_path,
        path=path,
    )
    update_key = f"submodule.{submodule.name}.update"
    if submodule.is_private:
        _ensure_gitmodules_unchanged(root_path)
        manage_log.log_task(f"marking {submodule.path} public")
        cmd_unset_shared = [
            "git",
            "config",
            "-f",
            ".gitmodules",
            "--unset-all",
            update_key,
        ]
        manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_unset_shared,
            working_directory=root_path,
        )
        _commit_gitmodules(
            repo_path=root_path,
            commit_msg=f"update-content(.gitmodules): mark {submodule.path} public; a clone fills it.",
        )
        manage_log.log_outcome(
            f"'{submodule.path}' is marked public; who can open its repo is set on its host, not here",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
    else:
        manage_log.log_outcome(
            f"'{submodule.path}' is already marked public",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
    ## git copies `update` into the config of a clone when it first sees the submodule, and then ignores .gitmodules
    cmd_read_local = [
        "git",
        "config",
        "--local",
        update_key,
    ]
    local_value = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_local,
        working_directory=root_path,
        raise_error=False,
    )
    if local_value == "none":
        manage_log.log_task("removing the old setting from this clone")
        cmd_unset_local = [
            "git",
            "config",
            "--local",
            "--unset-all",
            update_key,
        ]
        manage_shell.run_cmd_and_show_output(
            cmd_parts=cmd_unset_local,
            working_directory=root_path,
        )
    if not submodule.is_filled:
        manage_log.log_note(f"its folder is empty; fill it with: git submodule update --init {submodule.path}")


## } MODULE
