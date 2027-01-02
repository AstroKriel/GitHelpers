# Git Helpers

`git_helpers` is a command line tool that packages up common `git` workflows into single commands. Each command operates on the `git` repo in your current directory, narrates what it's doing, and prints the underlying `git` commands it runs; that way you learn the mechanics while getting the job done.

---

## Getting setup

Before you start, you'll need [uv](https://docs.astral.sh/uv/).

Once you have `uv` installed, clone this repo and install `git_helpers` as a globally accessible tool:

```bash
git clone git@github.com:AstroKriel/GitHelpers.git
cd GitHelpers
uv tool install .
```

Verify everything is working:

```bash
git_helpers --help  # list all available commands
```

`uv` places installed tools in `~/.local/bin`, so if `git_helpers` isn't found after the install, add the following to your shell config (`~/.zshrc` for zsh, `~/.bashrc` for bash):

```bash
export PATH="$HOME/.local/bin:$PATH"
```

---

## Update

From your local GitHelpers clone, pull the latest changes and reinstall:

```bash
git pull
uv tool install . --reinstall
```

---

## Uninstall

```bash
uv tool uninstall git_helpers
```

---

## Available commands

Run any command from inside a git repo. Use `git_helpers --help` to see all available commands, or `git_helpers <command> --help` for details on a specific command.

In the listings below, `<arg>` means a required positional argument, `[arg]` means optional, and `[--flag]` means an optional flag. A command that takes several values takes each one by its name; one that takes a single value takes it directly.

**Inspecting tracking state**
```bash
git_helpers show-repo-state                                                             # show every fact git_helpers reads about this repo; start here when debugging
git_helpers show-local-remotes                                                          # list all configured remotes and their URLs
git_helpers show-current-commit-hash                                                    # print the full commit hash that HEAD currently points to
git_helpers show-branches-status                                                        # see all local branches and whether they're ahead or behind their remote (fetches first)
git_helpers count-ahead-behind                                                          # show how many commits the current branch is ahead of and behind its upstream
git_helpers show-unpulled-commits                                                       # list commits on the remote that haven't been pulled yet
git_helpers show-recent-commits [--max-entries N] [--show-files-changed]                # show the last N commits on the current branch (default: 20); add --show-files-changed to list files changed per commit
git_helpers show-commits-on-branch [--base branch] [--show-files-changed] [--no-fetch]  # show commits on the current branch not in the base; fetches first (--base must be remote-qualified, e.g. origin/main; default: remote default)
```

**Inspecting changes**
```bash
git_helpers show-commit <commit> [--word-diff]                                                                     # show the message and diff introduced by a specific commit
git_helpers show-commit-info <commit>                                                                              # show the full hash, author date, and subject for a commit; fetches it first if not local
git_helpers show-diff-uncommitted [--path path] [--word-diff]                                                      # show all uncommitted local changes vs HEAD (staged and unstaged)
git_helpers show-diff-untracked <path> [--word-diff]                                                               # show the diff for an untracked file, as if it were newly added
git_helpers show-diff-n-commits --num-commits N [--include-uncommitted] [--name-only] [--path path] [--word-diff]  # show changes over the last N commits; add --include-uncommitted to include local changes
git_helpers show-diff-committed [--base branch] [--name-only] [--no-fetch] [--path path] [--word-diff]             # show committed changes on the current branch vs a base; fetches first (--base must be remote-qualified, e.g. origin/main; default: remote default)
```
`--word-diff` highlights only the changed words (i.e. `git diff --color-words`); this is useful for reviewing changes to text rather than code, for example.

**Stashing work**
```bash
git_helpers stash-work [name]    # temporarily save uncommitted work so you can switch context; optionally label it
git_helpers unstash-work [name]  # restore the most recently stashed work, or a specific stash by name
```

**Ignoring local edits**
```bash
git_helpers ignore-local-edits <path>...    # hide local edits to tracked files from status/diff/add, without committing them
git_helpers unignore-local-edits <path>...  # reverse ignore-local-edits; local edits to these files become visible again
```

**Editing the last commit**
```bash
git_helpers amend-last-commit [msg]   # fold staged changes into the last commit; optionally update the message too
git_helpers rename-last-commit <msg>  # update the message of the last commit without changing its content (rewrites history)
```

**Syncing with the remote**
```bash
git_helpers push                         # push the current branch; sets the upstream automatically if not yet configured, or if it points to a different branch name
git_helpers sync-branch [remote/branch]  # bring the current branch up to date with its upstream (or an explicit remote branch)
```

**Managing branches**
```bash
git_helpers create-branch-from-default <name>                                        # create and push a new branch from the remote default (e.g. origin/main)
git_helpers create-branch-from-remote --branch name --base remote/branch             # create and push a new branch from a specific remote branch
git_helpers track-remote-branch --remote-branch remote/branch [--local-branch name]  # create a local tracking branch for an existing remote branch and check it out
git_helpers squash-merge --branch branch [--message msg]                             # squash a local branch into the current branch as one commit, without pushing; if the branch has one commit, the squash commit reuses its message; if it has several, give the squash commit its message with --message
git_helpers delete-local-branch <name>                                               # delete a local branch safely (refuses if it has unmerged commits)
git_helpers prune-gone-locals                                                        # delete local branches whose remote counterpart has been deleted; force-deletes one only if a remote default branch already has its change (e.g. squash-merged); keeps the rest and reports them
git_helpers force-delete-gone                                                        # force-delete (-D) all [gone] local branches regardless of merge status, including unmerged work; prune-gone-locals already deletes the squash-merged ones
git_helpers prune-merged-locals [remote/branch]                                      # delete local branches whose commits are already in the base branch; keeps main, master, and the default branch of every remote
git_helpers cleanup-local-branches [remote/branch]                                   # delete all gone and merged local branches in one step
git_helpers prune-merged-remotes [remote/branch]                                     # delete remote branches merged into the base, including exact squash merges; branches rebased or edited before their squash are kept and listed for delete-remote-branch; keeps main, master, and the remote default; asks first
git_helpers delete-remote-branch <remote/branch>                                     # delete one branch from its remote, showing its tip commit first so it can be restored; asks first
git_helpers rename-branch <new-name>                                                 # rename the current branch; moves and relinks its worktree if it sits where create-worktree puts it, otherwise leaves it in place
```

**Managing worktrees**
```bash
git_helpers create-worktree --branch branch [--path path] [--base ref]  # create a worktree for a branch; initialise submodules; set upstream tracking if the remote branch exists, otherwise prompt to push
                                                                        # --path defaults to ../<repo>-worktrees/<branch-slug> beside the main checkout (for a submodule, beside its checkout); other commands accept worktrees anywhere
                                                                        # with --base, creates the branch fresh from ref (e.g. upstream/development) instead of worktree-ing an existing branch
git_helpers remove-worktree <branch>                                    # remove a worktree and delete its local branch; force-deletes it only if its change is in the main checkout branch (e.g. squash-merged) or its pushed remote branch was deleted; a never-pushed, unmerged branch is kept
git_helpers prune-worktrees                                             # remove all worktrees whose upstream branch has been deleted and delete their local branches; keeps a branch whose change is not in a remote default branch
```

**Submodules**
```bash
git_helpers show-submodules-status                                                        # show the current state of each submodule (commit hash and init status)
git_helpers update-submodules                                                             # bring every bookmark up to date with its branch, also inside other submodules; leaves pins, other branches, and unpublished work alone
git_helpers record-submodules                                                             # commit the new position of every bookmark that moved, innermost repo first; pushes nothing
git_helpers fix-submodule --path path [--branch branch]                                   # repair a submodule in detached HEAD state (auto-detects branch, pulls, updates parent pointer)
git_helpers add-submodule --url url --name name [--branch branch | --pinned] [--private]  # add a new submodule and commit the result; a bookmark on its default branch unless given --branch or --pinned
git_helpers mark-submodule-private <path>                                                 # make a clone skip a submodule, while it stays listed, and commit that
git_helpers mark-submodule-public <path>                                                  # reverse mark-submodule-private; a clone fills the submodule again
```

Two settings in `.gitmodules` say how a submodule is used, and these commands follow them:

| Setting | Meaning |
|---|---|
| `branch = <name>` | a bookmark: it shows where the work is, so `update-submodules` and `record-submodules` move it |
| no `branch` | a pin: it holds a version that other work relies on, so they leave it alone |
| `update = none` | private: a clone skips it, and its folder stays empty until it is filled with `git submodule update --init --checkout <path>` |

`add-submodule` stores the address as `../<repo>.git` when the repo has the same host and owner as the one you add it to, so that a clone over HTTPS needs no SSH key.

> **Note:** marking a submodule private or public does not change who can open its repo; set that on the host, e.g. GitHub. A clone made while it was private keeps skipping it, and `update-submodules` then shows the command that fills it.

**Summary**
```bash
git_helpers scan-repos [--depth N] [--since DAYS]  # scan below CWD for dirty, unpushed, and recently active git repos
```

`--depth N` (default: 3) controls how many directory levels to descend. `--since DAYS` filters to repos with a commit in the last N days and counts commits per repo within that window; without it, only repos needing attention (dirty or unpushed) are shown.

By default, `scan-repos` does not descend into git submodules. Submodule scanning is opt-in per repo; upstream codebases often use submodules for build dependencies rather than active working trees. To opt a repo in, run this once inside it:

```bash
git config --local git-helpers.scan-submodules true
```

> **Note:** this setting is stored in `.git/config`, which git does not track, so it is not committed or pushed. Re-run it after a fresh clone.

Within an opted-in repo, individual submodules can still be excluded by adding `ignore = all` to their entry in `.gitmodules`.

**Global git configuration**
```bash
git_helpers set-global-config   # set pull.rebase=true, FF-first merge defaults, rerere, and init.defaultBranch=main in ~/.gitconfig
git_helpers show-global-config  # show the current values of the git settings this tool manages
```

---

## Built-in flags

These flags apply to any command and are placed before it:

```bash
git_helpers --dry-run <cmd>       # show each change without running it
git_helpers --hide-actions <cmd>  # leave actions off the terminal; the log still records them
```

`--dry-run` is useful for previewing what a command will do before committing to it. `sync-branch` also takes `--allow-dirty`, after the command, to skip its check for uncommitted changes to tracked files; untracked files never stop it.

"Clean" always means no staged, unstaged, or untracked changes. A worktree that is not clean is reported by kind, e.g. `1 staged, 2 untracked`.

---

## Output and log

Output comes from [huginn](https://github.com/AstroKriel/TerminalInterface). `git_helpers --help` ends with a style legend that explains each kind of line, e.g. `→ query:` for a git command that only reads the repo and `→ run:` for one that changes it. Every run is also logged to `~/.huginn_logs/git_helpers.log`, except dry runs.

---

## Run test suites

Tests are run with `pytest`, and are broken into two categories. `utests/` tests the Python logic (the command table and its arguments) without executing any git commands, and `vtests/` tests that the actual git operations produce the expected repo state.

Run the full suite from the repo root:

```bash
uv run pytest
```

To run either suite in isolation:

```bash
uv run pytest utests/
uv run pytest vtests/
```

---

## File structure

```text
GitHelpers/
├── src/
│   └── git_helpers/
│       ├── user_interface.py  # [entrypoint] the command table and main()
│       ├── repo_state.py  # [internal] repo state queries and guards
│       ├── submodule_state.py  # [internal] what .gitmodules says about each submodule, and where it is
│       ├── fetch_refs.py  # [internal] the fetch shared by commands that read a remote branch
│       ├── delete_local_branch.py  # [internal] the one place local branches are deleted
│       ├── commands/
│       │   ├── git_config.py  # global git config commands
│       │   ├── git_inspection.py  # read-only inspection commands
│       │   ├── git_branches.py  # branch management commands
│       │   ├── git_worktrees.py  # worktree management commands
│       │   ├── git_submodules.py  # submodule commands
│       │   └── git_sync.py  # push, sync, stash, and history commands
│       └── summary/
│           └── git_scan.py  # cross-repo scan command
├── utests/  # unit tests (no real git repos)
├── vtests/
│   ├── commands/  # validation tests for commands/
│   └── summary/  # validation tests for summary/
├── pyproject.toml  # package metadata; registers the git_helpers command
├── uv.lock  # pinned dependency versions
├── .gitignore
└── README.md
```

---

## License

This project is licensed under the MIT License; see the [LICENSE](./LICENSE) file for details.
