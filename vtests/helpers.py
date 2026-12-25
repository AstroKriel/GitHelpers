## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
import subprocess
from pathlib import Path

##
## === CONSTANTS
##

GIT_USER = {
    "user.name": "Test Dummy",
    "user.email": "TestDummy@bla.com",
}

##
## === HELPERS
##


def git(
    args: list[str],
    *,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run a git command in the given directory; raises on non-zero exit."""
    return subprocess.run(
        ["git"] + args,
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )


def make_commit(
    repo_dir: Path,
    *,
    msg: str = "test commit",
    filename: str = ".commit_counter",
) -> str:
    """Make a real (non-empty) commit by incrementing a counter file; returns a short commit hash."""
    counter = repo_dir / filename
    count = int(counter.read_text()) + 1 if counter.exists() else 1
    counter.write_text(str(count))
    git(["add", str(counter)], cwd=repo_dir)
    git(["commit", "-m", msg], cwd=repo_dir)
    return git(["rev-parse", "--short", "HEAD"], cwd=repo_dir).stdout.strip()


def make_commits(
    repo_dir: Path,
    *,
    num_commits: int,
    prefix: str = "commit",
) -> list[str]:
    """Make num_commits commits and return their short commit hashes."""
    return [make_commit(repo_dir, msg=f"{prefix} {commit_index + 1}") for commit_index in range(num_commits)]


def local_branches(
    repo_dir: Path,
) -> list[str]:
    """Return a list of local branch names."""
    result = git(["branch", "--format=%(refname:short)"], cwd=repo_dir)
    return result.stdout.strip().splitlines()


def current_commit_msg(
    repo_dir: Path,
) -> str:
    """Return the subject line of the most recent commit."""
    return git(["log", "-1", "--format=%s"], cwd=repo_dir).stdout.strip()


def head_commit_hash(
    repo_dir: Path,
) -> str:
    """Return the short commit hash of HEAD."""
    return git(["rev-parse", "--short", "HEAD"], cwd=repo_dir).stdout.strip()


def upstream_of(
    repo_dir: Path,
    branch_name: str,
) -> str:
    """Return the upstream tracking ref for branch_name (e.g. 'origin/main'), or '' if none."""
    try:
        result = git(
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", f"{branch_name}@{{u}}"],
            cwd=repo_dir,
        )
        return result.stdout.strip()
    except subprocess.CalledProcessError:
        return ""


def add_upstream_remote_ahead(
    repo_dir: Path,
) -> str:
    """Add a second remote, 'upstream', whose main gains a commit after the last fetch; returns that commit's full hash."""
    upstream_dir = repo_dir.parent / "upstream.git"
    git(["init", "--bare", "-b", "main", str(upstream_dir)], cwd=repo_dir.parent)
    git(["remote", "add", "upstream", str(upstream_dir)], cwd=repo_dir)
    git(["push", "upstream", "main"], cwd=repo_dir)
    second_dir = repo_dir.parent / "upstream_clone"
    git(["clone", str(upstream_dir), str(second_dir)], cwd=repo_dir.parent)
    for key, val in GIT_USER.items():
        git(["config", key, val], cwd=second_dir)
    make_commit(second_dir, msg="upstream update", filename="upstream.txt")
    git(["push"], cwd=second_dir)
    return git(["rev-parse", "HEAD"], cwd=second_dir).stdout.strip()


def make_gone_branch(
    repo_dir: Path,
    branch_name: str,
    *,
    squash_into_main: bool,
) -> None:
    """Push a branch with two commits, move main on, optionally squash the branch into it, then delete the remote branch."""
    git(["remote", "set-head", "origin", "main"], cwd=repo_dir)
    git(["checkout", "-b", branch_name], cwd=repo_dir)
    for commit_msg in ["first", "second"]:
        make_commit(repo_dir, msg=commit_msg, filename=f"{branch_name}.txt")
    git(["push", "-u", "origin", branch_name], cwd=repo_dir)
    git(["checkout", "main"], cwd=repo_dir)
    make_commit(repo_dir, msg="main work", filename="main.txt")
    if squash_into_main:
        git(["merge", "--squash", branch_name], cwd=repo_dir)
        git(["commit", "-m", f"squash {branch_name}"], cwd=repo_dir)
    git(["push", "origin", "main"], cwd=repo_dir)
    git(["push", "origin", "--delete", branch_name], cwd=repo_dir)


## } SCRIPT
