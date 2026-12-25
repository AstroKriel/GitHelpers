## { MODULE

##
## === DEPENDENCIES
##

## stdlib
from dataclasses import dataclass
from pathlib import Path

## personal
from huginn import manage_log, manage_shell

##
## === CACHED FACTS
## facts about the repo in the current directory that no command changes during a run; each is queried on
## first use and reused after that. Facts that commands do change (branch, upstream, worktrees) are queried
## every time they are asked for.
##


@dataclass
class _CachedFacts:
    directory: Path
    repo_root: Path
    git_dir: Path
    remote_names: list[str] | None = None


_cached_facts: _CachedFacts | None = None


def reset_state() -> None:
    """Forget every cached fact, so the next lookup queries git again."""
    global _cached_facts
    _cached_facts = None


def _get_cached_facts() -> _CachedFacts:
    """Return the cached facts for the current directory; exit with an error if it is not inside a git repo."""
    global _cached_facts
    directory = Path.cwd()
    if (_cached_facts is not None) and (_cached_facts.directory == directory):
        return _cached_facts
    ## both paths come back absolute, one per line; `--absolute-git-dir` is the worktree's own git dir,
    ## which is where an in-progress merge or rebase leaves its marker files.
    cmd_find_repo = [
        "git",
        "rev-parse",
        "--show-toplevel",
        "--absolute-git-dir",
    ]
    output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_repo,
        raise_error=False,
    )
    repo_paths = output.splitlines()
    if len(repo_paths) != 2:
        manage_log.exit_with_error("not inside a git repo")
    _cached_facts = _CachedFacts(
        directory=directory,
        repo_root=Path(repo_paths[0]),
        git_dir=Path(repo_paths[1]),
    )
    return _cached_facts


def require_repo() -> None:
    """Exit with an error if the current directory is not inside a git repo."""
    _get_cached_facts()


def get_remote_names() -> list[str]:
    """Return the names of the configured remotes, in the order git lists them."""
    cached_facts = _get_cached_facts()
    if cached_facts.remote_names is None:
        cmd_list_remotes = [
            "git",
            "remote",
        ]
        output = manage_shell.query_cmd_and_capture_output(
            cmd_parts=cmd_list_remotes,
            raise_error=True,
        )
        cached_facts.remote_names = output.splitlines()
    return cached_facts.remote_names


##
## === LIVE FACTS
##


def list_worktrees() -> list[dict[str, str]]:
    """
    Parse `git worktree list --porcelain` into a list of dicts with path, head, and branch keys.

    Detached and bare worktrees omit the branch key. Index 0 is always the main (non-linked) worktree.
    """
    require_repo()
    cmd_list_worktrees = [
        "git",
        "worktree",
        "list",
        "--porcelain",
    ]
    output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_worktrees,
        raise_error=True,
    )
    worktrees: list[dict[str, str]] = []
    current_worktree: dict[str, str] = {}
    for line in output.splitlines():
        if line.startswith("worktree "):
            current_worktree = {"path": line[len("worktree "):]}
        elif line.startswith("HEAD "):
            current_worktree["head"] = line[len("HEAD "):]
        elif line.startswith("branch "):
            branch_ref = line[len("branch "):]
            current_worktree["branch"] = branch_ref.removeprefix("refs/heads/")
        elif (line == "") and current_worktree:
            worktrees.append(current_worktree)
            current_worktree = {}
    if current_worktree:
        worktrees.append(current_worktree)
    return worktrees


def find_main_worktree_path() -> Path:
    """
    Return the path of the main checkout of the repo, from any of its worktrees.

    For a submodule, `git worktree list` gives the git dir under the superproject's `.git/modules/`
    as the main worktree; the checkout itself is recorded in `core.worktree` of that git dir.
    """
    require_repo()
    cmd_find_common_git_dir = [
        "git",
        "rev-parse",
        "--path-format=absolute",
        "--git-common-dir",
    ]
    common_git_dir = Path(
        manage_shell.query_cmd_and_capture_output(
            cmd_parts=cmd_find_common_git_dir,
            raise_error=True,
        ),
    )
    cmd_find_configured_worktree = [
        "git",
        "config",
        "--file",
        str(common_git_dir / "config"),
        "--get",
        "core.worktree",
    ]
    configured_worktree = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_configured_worktree,
        raise_error=False,
    )
    if configured_worktree != "":
        return (common_git_dir / configured_worktree).resolve()
    return Path(list_worktrees()[0]["path"])


def branches_with_worktrees() -> set[str]:
    """
    Return branch names currently checked out in any worktree, including the main one.

    A branch checked out in a worktree may have real, uncommitted or untracked work sitting
    in that worktree that no commit-ancestry check (e.g. `git branch --merged`) can see.
    """
    return {_worktree["branch"] for _worktree in list_worktrees() if "branch" in _worktree}


def find_default_remote_name() -> str | None:
    """Return 'origin' if it exists, otherwise the first remote, or None if no remote is configured."""
    ## prefer 'origin': it's the conventional name git uses when you clone.
    remote_names = get_remote_names()
    if "origin" in remote_names:
        return "origin"
    elif remote_names:
        return remote_names[0]
    else:
        return None


def get_default_remote_name() -> str:
    """Return 'origin' if it exists, otherwise the first remote; exit with an error if no remote is configured."""
    default_remote_name = find_default_remote_name()
    if default_remote_name is None:
        manage_log.exit_with_error("no remotes configured (try: git remote add origin <url>)")
    manage_log.log_outcome(
        f"using '{default_remote_name}' as the default remote",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    return default_remote_name


def find_default_branch_name(
    *,
    remote_name: str,
) -> str | None:
    """Return the default branch the remote advertises, or None if it advertises none; reports nothing."""
    require_repo()
    ## `refs/remotes/<remote>/HEAD` is a symbolic ref that the remote sets to
    ## point at its default branch (e.g. refs/remotes/origin/HEAD -> origin/main).
    ## It's populated by `git remote set-head` or automatically on clone.
    ## raise_error=False returns "" when the ref doesn't exist; -q suppresses git's own error output.
    cmd_read_remote_head = [
        "git",
        "symbolic-ref",
        "-q",
        f"refs/remotes/{remote_name}/HEAD",
    ]
    ref_value = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_remote_head,
        raise_error=False,
    )
    if not ref_value:
        return None
    ## strip the leading "refs/remotes/<remote>/" to get just the branch name.
    return ref_value.removeprefix(f"refs/remotes/{remote_name}/")


def get_default_branch_name(
    *,
    remote_name: str,
) -> str | None:
    """Return the default branch the remote advertises, or None if it advertises none; reports which."""
    default_branch_name = find_default_branch_name(remote_name=remote_name)
    if default_branch_name is None:
        manage_log.log_outcome(
            "no remote default branch advertised",
            status=manage_log.OutcomeStatus.WARNING,
        )
        return None
    manage_log.log_outcome(
        f"remote default branch is '{default_branch_name}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    return default_branch_name


ALWAYS_PROTECTED_BRANCH_NAMES = frozenset({"main", "master"})


def get_protected_branch_names(
    *,
    remote_names: list[str],
) -> set[str]:
    """Return the branches that commands deleting merged or remote branches must keep: main, master, and the default branch of each given remote."""
    protected_branch_names = set(ALWAYS_PROTECTED_BRANCH_NAMES)
    for remote_name in remote_names:
        default_branch_name = find_default_branch_name(remote_name=remote_name)
        if default_branch_name is None:
            manage_log.log_outcome(
                f"the default branch of '{remote_name}' is unknown, so only main and master are protected for it; "
                f"set it with 'git remote set-head {remote_name} --auto'",
                status=manage_log.OutcomeStatus.WARNING,
            )
        else:
            protected_branch_names.add(default_branch_name)
    return protected_branch_names


@dataclass(frozen=True)
class RemoteBranch:
    """A branch on a configured remote."""
    remote_name: str
    branch_name: str

    @property
    def ref_name(
        self,
    ) -> str:
        """The name git commands take for the branch, e.g. 'origin/main'."""
        return f"{self.remote_name}/{self.branch_name}"


def resolve_remote_branch(
    ref_name: str,
) -> RemoteBranch:
    """Split a name such as 'origin/fix/my-bug' into its remote and branch; exit with an error if it does not start with a configured remote."""
    ## match against the configured remotes, since the first part of 'fix/my-bug' is not a remote.
    for remote_name in get_remote_names():
        branch_name = ref_name.removeprefix(f"{remote_name}/")
        if branch_name not in ("", ref_name):
            return RemoteBranch(
                remote_name=remote_name,
                branch_name=branch_name,
            )
    example_remote_name = find_default_remote_name() or "origin"
    manage_log.exit_with_error(
        f"'{ref_name}' does not start with a configured remote; did you mean '{example_remote_name}/{ref_name}'?",
    )


def choose_remote_name(
    *,
    base_name: str | None,
) -> str:
    """Return the remote that `base_name` is on, which may not be the default one, e.g. upstream/main in a fork; the default remote if it is None."""
    if base_name is None:
        return get_default_remote_name()
    else:
        remote_name = resolve_remote_branch(base_name).remote_name
        manage_log.log_outcome(
            f"using '{remote_name}', the remote of the given base",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        return remote_name


def choose_base_branch(
    *,
    base_name: str | None,
    remote_name: str,
) -> RemoteBranch:
    """Return the given base, or the default branch of `remote_name` if `base_name` is None; exit with an error if that default is unknown, since a guess could compare or prune against the wrong branch."""
    if base_name is not None:
        base_branch = resolve_remote_branch(base_name)
        manage_log.log_outcome(
            f"using the given base '{base_branch.ref_name}'",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        return base_branch
    else:
        default_branch_name = find_default_branch_name(remote_name=remote_name)
        if default_branch_name is None:
            manage_log.exit_with_error(
                f"the default branch of '{remote_name}' is unknown; set it with "
                f"'git remote set-head {remote_name} --auto', or give a branch where the command takes one, e.g. {remote_name}/main",
            )
        base_branch = RemoteBranch(
            remote_name=remote_name,
            branch_name=default_branch_name,
        )
        manage_log.log_outcome(
            f"no base given, so using the remote default '{base_branch.ref_name}'",
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        return base_branch


@dataclass(frozen=True)
class Upstream:
    """The branch a local branch pulls from and pushes to; `remote_name` is '.' when it is another local branch."""
    remote_name: str
    branch_name: str

    @property
    def is_local(
        self,
    ) -> bool:
        return self.remote_name == "."

    @property
    def ref_name(
        self,
    ) -> str:
        """The name git commands take for the upstream: 'origin/main', or just 'main' for a local branch."""
        if self.is_local:
            return self.branch_name
        else:
            return f"{self.remote_name}/{self.branch_name}"


def find_upstream(
    *,
    branch_name: str,
) -> Upstream | None:
    """Return the upstream of a local branch, or None if it has none."""
    require_repo()
    ## git stores the upstream as two separate settings, the remote and the branch on it, so reading them
    ## directly avoids splitting 'origin/fix/my-bug' at a guessed slash; `%00` separates them in the output.
    cmd_read_upstream = [
        "git",
        "for-each-ref",
        "--format=%(upstream:remotename)%00%(upstream:remoteref)",
        f"refs/heads/{branch_name}",
    ]
    output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_read_upstream,
        raise_error=True,
    )
    remote_name, _, remote_ref = output.partition("\0")
    if not remote_name:
        return None
    return Upstream(
        remote_name=remote_name,
        branch_name=remote_ref.removeprefix("refs/heads/"),
    )


@dataclass(frozen=True)
class AheadBehindCounts:
    """How many commits a ref has that its upstream lacks (ahead), and the reverse (behind)."""
    num_commits_ahead: int
    num_commits_behind: int


def count_commits_ahead_behind(
    *,
    ref_name: str,
    upstream_ref_name: str,
) -> AheadBehindCounts:
    """Count the commits only on `ref_name` (ahead) and only on `upstream_ref_name` (behind), from the local refs."""
    require_repo()
    ## `rev-list --left-right <ref>...<upstream>` lists commits reachable from either side but not both
    ## (`...` is the symmetric difference); `--count` collapses that to two numbers, left side first.
    cmd_count_ahead_behind = [
        "git",
        "rev-list",
        "--left-right",
        "--count",
        f"{ref_name}...{upstream_ref_name}",
    ]
    ahead_behind_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_count_ahead_behind,
        raise_error=True,
    )
    num_commits_ahead_text, num_commits_behind_text = ahead_behind_output.split()
    return AheadBehindCounts(
        num_commits_ahead=int(num_commits_ahead_text),
        num_commits_behind=int(num_commits_behind_text),
    )


def find_current_branch_name() -> str | None:
    """Return the current branch name, or None if HEAD is detached."""
    require_repo()
    ## `symbolic-ref HEAD` prints the full ref name (e.g. refs/heads/main) when
    ## on a branch, and exits non-zero (printing nothing) in detached HEAD state.
    ## `-q` suppresses the error message so we can check stdout cleanly.
    cmd_get_head_ref = [
        "git",
        "symbolic-ref",
        "-q",
        "HEAD",
    ]
    head_ref = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_get_head_ref,
        raise_error=False,
    )
    if not head_ref:
        return None
    return head_ref.removeprefix("refs/heads/")


def find_head_commit_hash() -> str | None:
    """Return the full hash of the commit HEAD points to, or None in a repo with no commits yet."""
    require_repo()
    cmd_get_head_commit_hash = [
        "git",
        "rev-parse",
        "--verify",
        "--quiet",
        "HEAD",
    ]
    head_commit_hash = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_get_head_commit_hash,
        raise_error=False,
    )
    if not head_commit_hash:
        return None
    return head_commit_hash


def find_in_progress_operation() -> str | None:
    """Return the git operation stopped part-way in this worktree (e.g. 'rebase'), or None if there is none."""
    ## git marks each stopped operation with a file or folder in the worktree's git dir; reading the
    ## folder needs no query.
    git_dir = _get_cached_facts().git_dir
    operation_markers = {
        "merge": ["MERGE_HEAD"],
        "rebase": ["rebase-merge", "rebase-apply"],
        "cherry-pick": ["CHERRY_PICK_HEAD"],
        "revert": ["REVERT_HEAD"],
        "bisect": ["BISECT_LOG"],
    }
    for _operation_name, _marker_names in operation_markers.items():
        if any((git_dir / _marker_name).exists() for _marker_name in _marker_names):
            return _operation_name
    return None


@dataclass(frozen=True)
class WorktreeChanges:
    """
    The paths in a worktree with uncommitted work, by kind; a path that is part staged is in two lists.

    Fields
    ---
    - `unstaged_paths`:
        Tracked files with changes outside the index, including files with merge conflicts.

    - `untracked_paths`:
        Files git does not track and does not ignore; a folder with only such files is one path.
    """
    staged_paths: list[str]
    unstaged_paths: list[str]
    untracked_paths: list[str]

    @property
    def is_clean(
        self,
    ) -> bool:
        """`True` iff there are no staged, unstaged, or untracked changes."""
        return not (self.staged_paths or self.unstaged_paths or self.untracked_paths)

    @property
    def paths_by_kind(
        self,
    ) -> dict[str, list[str]]:
        """The paths of each kind of change that was found, e.g. {"untracked": ["notes.txt"]}."""
        all_paths_by_kind = {
            "staged": self.staged_paths,
            "unstaged": self.unstaged_paths,
            "untracked": self.untracked_paths,
        }
        return {_kind: _paths for _kind, _paths in all_paths_by_kind.items() if _paths}

    @property
    def summary(
        self,
    ) -> str:
        """The number of paths of each kind, e.g. '1 staged, 2 untracked', or 'clean'."""
        if self.is_clean:
            return "clean"
        else:
            return ", ".join(f"{len(_paths)} {_kind}" for _kind, _paths in self.paths_by_kind.items())


def find_worktree_changes(
    *,
    working_directory: Path | None = None,
    raise_error: bool = True,
) -> WorktreeChanges:
    """Return the uncommitted work in a worktree, the current one if `working_directory` is None; with `raise_error=False`, a failed query reads as no changes."""
    ## version 2 of the format marks an unchanged side with `.`, so no line starts with a space, which huginn
    ## would strip. `--untracked-files` overrides a setting that would hide them.
    cmd_list_changes = [
        "git",
        "status",
        "--porcelain=v2",
        "--untracked-files=normal",
    ]
    status_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_list_changes,
        working_directory=working_directory,
        raise_error=raise_error,
    )
    ## how many space-separated fields come before the path, for each type of line
    num_fields_before_path = {
        "1": 8,  # changed
        "2": 9,  # renamed or copied
        "u": 10,  # merge conflict
        "?": 1,  # untracked
    }
    staged_paths: list[str] = []
    unstaged_paths: list[str] = []
    untracked_paths: list[str] = []
    for line in status_output.splitlines():
        line_type = line[0]
        if line_type == "#":
            ## a header, e.g. the stash count when `status.showStash` is set
            continue
        fields = line.split(" ", num_fields_before_path[line_type])
        ## a renamed path is followed by a tab and the path it had before
        path = fields[-1].split("\t")[0]
        if line_type == "?":
            untracked_paths.append(path)
        elif line_type == "u":
            unstaged_paths.append(path)
        else:
            index_status, worktree_status = fields[1]
            submodule_status = fields[2]
            if index_status != ".":
                staged_paths.append(path)
            if submodule_status == "S..U":
                ## the only change is untracked files inside a submodule
                untracked_paths.append(path)
            elif worktree_status != ".":
                unstaged_paths.append(path)
    return WorktreeChanges(
        staged_paths=staged_paths,
        unstaged_paths=unstaged_paths,
        untracked_paths=untracked_paths,
    )


def ensure_no_tracked_changes(
    *,
    allow_dirty: bool,
) -> None:
    """Exit with an error if tracked files have staged or unstaged changes, unless `allow_dirty`; untracked files may stay, since git never merges over them."""
    if allow_dirty:
        manage_log.log_outcome(
            "check for uncommitted changes skipped (--allow-dirty)",
            status=manage_log.OutcomeStatus.SKIPPED,
        )
        return
    worktree_changes = find_worktree_changes()
    if worktree_changes.staged_paths or worktree_changes.unstaged_paths:
        manage_log.exit_with_error(
            f"tracked files have uncommitted changes ({worktree_changes.summary}); stash or commit them first",
        )
    manage_log.log_outcome(
        f"no uncommitted changes to tracked files (worktree: {worktree_changes.summary})",
        status=manage_log.OutcomeStatus.SUCCESS,
    )


def remote_branch_exists(
    remote_name: str,
    branch_name: str,
) -> bool:
    """Return True if branch_name exists on remote_name."""
    require_repo()
    ## `ls-remote --exit-code --heads` exits non-zero when the ref is absent,
    ## so we can use its exit code directly without parsing output.
    cmd_check_remote_branch = [
        "git",
        "ls-remote",
        "--exit-code",
        "--heads",
        remote_name,
        branch_name,
    ]
    remote_branch_check_exit_code = manage_shell.query_cmd_and_discard_output(cmd_parts=cmd_check_remote_branch)
    return remote_branch_check_exit_code == 0


def get_attached_branch_name() -> str:
    """Return the current branch name; exit with an error if HEAD is detached."""
    manage_log.log_task("checking whether HEAD is attached to a branch")
    branch_name = find_current_branch_name()
    if branch_name is None:
        manage_log.exit_with_error("operation not valid in detached HEAD state")
    manage_log.log_outcome(
        f"on branch '{branch_name}'",
        status=manage_log.OutcomeStatus.SUCCESS,
    )
    return branch_name


def _check_branch_is_in_base_history(
    *,
    ref_name: str,
    base_name: str,
) -> bool:
    ## `merge-base --is-ancestor` exits 0 when every commit on ref_name is already in base_name,
    ## as after a merge or a fast-forward.
    cmd_check_ancestor = [
        "git",
        "merge-base",
        "--is-ancestor",
        ref_name,
        base_name,
    ]
    ancestor_check_exit_code = manage_shell.query_cmd_and_discard_output(cmd_parts=cmd_check_ancestor)
    return ancestor_check_exit_code == 0


def _check_branch_is_squash_merged(
    *,
    ref_name: str,
    base_name: str,
) -> bool:
    ## a squash merge shares no commits with the branch, so build one commit holding the whole branch
    ## change (its final tree on top of the merge base) and ask `git cherry` whether base_name has a
    ## commit with the same diff; `cherry` marks such a commit with `-`. `commit-tree` only writes an
    ## unreferenced object, which git garbage-collects later.
    cmd_find_merge_base = [
        "git",
        "merge-base",
        base_name,
        ref_name,
    ]
    merge_base_hash = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_merge_base,
        raise_error=False,
    )
    if not merge_base_hash:
        return False
    cmd_build_squashed_commit = [
        "git",
        "commit-tree",
        f"{ref_name}^{{tree}}",
        "-p",
        merge_base_hash,
        "-m",
        "squash check",
    ]
    squashed_commit_hash = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_build_squashed_commit,
        raise_error=True,
    )
    cmd_find_equivalent_commit = [
        "git",
        "cherry",
        base_name,
        squashed_commit_hash,
    ]
    cherry_output = manage_shell.query_cmd_and_capture_output(
        cmd_parts=cmd_find_equivalent_commit,
        raise_error=True,
    )
    return cherry_output.startswith("-")


def check_branch_is_merged(
    *,
    ref_name: str,
    base_name: str,
) -> bool:
    """Return `True` iff `ref_name` is provably merged into `base_name`: its tip is in `base_name` history, or `base_name` has one commit with the same diff as the whole branch (a squash merge)."""
    require_repo()
    branch_is_in_base_history = _check_branch_is_in_base_history(
        ref_name=ref_name,
        base_name=base_name,
    )
    if branch_is_in_base_history:
        return True
    else:
        return _check_branch_is_squash_merged(
            ref_name=ref_name,
            base_name=base_name,
        )


##
## === SNAPSHOT
##


@dataclass(frozen=True)
class RepoStateSnapshot:
    """Every fact git_helpers reads about the repo in the current directory, collected at one moment."""
    repo_root: Path
    git_dir: Path
    remote_names: list[str]
    default_remote_name: str | None
    remote_default_branch_name: str | None
    current_branch_name: str | None
    head_commit_hash: str | None
    upstream: Upstream | None
    worktree_changes: WorktreeChanges
    in_progress_operation: str | None
    worktree_paths: list[str]


def collect_repo_state() -> RepoStateSnapshot:
    """Read every fact about the repo in the current directory; never exits on what it finds."""
    cached_facts = _get_cached_facts()
    default_remote_name = find_default_remote_name()
    if default_remote_name is None:
        remote_default_branch_name = None
    else:
        remote_default_branch_name = get_default_branch_name(remote_name=default_remote_name)
    current_branch_name = find_current_branch_name()
    if current_branch_name is None:
        upstream = None
    else:
        upstream = find_upstream(branch_name=current_branch_name)
    return RepoStateSnapshot(
        repo_root=cached_facts.repo_root,
        git_dir=cached_facts.git_dir,
        remote_names=get_remote_names(),
        default_remote_name=default_remote_name,
        remote_default_branch_name=remote_default_branch_name,
        current_branch_name=current_branch_name,
        head_commit_hash=find_head_commit_hash(),
        upstream=upstream,
        worktree_changes=find_worktree_changes(),
        in_progress_operation=find_in_progress_operation(),
        worktree_paths=[_worktree["path"] for _worktree in list_worktrees()],
    )


## } MODULE
