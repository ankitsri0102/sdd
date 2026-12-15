# Discipline: Workspace Isolation

Applies before the first code edit of Stage 3. It protects the user's current branch and
gives the work a clean baseline.

```
NEVER IMPLEMENT ON A MAIN BRANCH WITHOUT EXPLICIT CONSENT
```

## New project (no repository, or no commits yet)

`assess-sdd-state.py` warns "Not a git repository" or "no commits yet". Branches and worktrees
need a first commit, so do this first:

1. Ask once: "This folder isn't a git repository. Initialise one here?" Creating a repo in the
   user's folder is their decision.
2. `git init -b main`
3. Write `.gitignore` with `.sdd/` and `.worktrees/`, plus the stack's usual ignores if it's
   known already.
4. Commit: `chore: initialise repository`.

After that, continue with the steps below. A branch (`git switch -c sdd/<feature>`) is enough
on a new project; there's no other work to protect, so skip the worktree question.

A folder that already holds code but isn't a repository is still existing code: `assess` finds
the source files and manifests by walking the folder (skipping `node_modules/`, `vendor/`,
virtualenvs, build output), so the project map, Impact section and baseline all apply. Without
git, though, the baseline and pins can't prove the code was untouched when they ran, and there is
no base to diff or roll back to. That is why the repository comes first.

## Steps

1. **Detect the current state.**
   ```
   git branch --show-current
   git rev-parse --git-dir --git-common-dir   # different values = already in a linked worktree
   git status --porcelain
   ```
   If you're already on a feature branch or worktree for this feature, skip to step 4.
2. **Ask once:** "Set up an isolated worktree for `<feature>`, or work on a new branch here?"
   Recommend the worktree when the user has other uncommitted work in progress.
3. **Create it.** Prefer the harness's native worktree tool if there is one. Otherwise:
   - **Worktree**:
     1. Use `.worktrees/` unless the project already has a convention.
     2. Check it's ignored with `git check-ignore -q .worktrees`. If it isn't, add it to
        `.gitignore` and commit.
     3. Run `git worktree add .worktrees/<feature> -b sdd/<feature>`.
   - **Branch**: `git switch -c sdd/<feature>`.
   - Make sure `.sdd/` is git-ignored too, since it holds scratch briefs, logs and diffs.
4. **Set up the project.** Detect the stack and install: `npm ci`, `pip install -e .` / `uv sync`,
   `cargo build`, `go mod download`, and so on.
5. **Check the baseline.** Record it with `sdd-task.py baseline <feature>` (it runs
   `project.md`'s Test command, or `--test`). Report: "Workspace ready at `<path>` on
   `<branch>`: baseline green (`<last line>`)." If the baseline is red, stop and ask; don't build
   on it. On a new project with no test runner yet, the baseline is "none", which `start`
   records by itself. Phase 1 Setup creates the runner (`stages/3-implementation.md`).

## Rationalizations

| Excuse | Reality |
|--------|---------|
| "They said 'implement it', so main is fine" | That was a request to do the work, not to choose where it goes. Branch first. |
| "It's a tiny change" | Tiny changes on main are still unreviewed changes on main. |
| "The baseline failures aren't mine" | Then you can't tell which failures you caused. Ask first. |
