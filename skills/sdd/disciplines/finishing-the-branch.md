# Discipline: Finishing the Branch

Applies after Stage 4 returns `Verdict: PASS`.

**An increment (release cut-line)** uses the same steps, with three changes:
- The menu has no discard.
- Merge and PR keep the branch and the worktree, because the next increment continues on them.
  For a PR, open it from a release branch cut at the validated commit
  (`git branch <feature>-<name> <Commit>`). That way later increments don't land in it.
- The choice is recorded in `validation-<name>.md`, and scratch is not cleaned up.

```
NO INTEGRATION BEFORE GREEN. NO DELETION WITHOUT THE TYPED WORD "discard".
```

## Steps

1. **Verify.** Run the full suite once more. If it's red, stop. The menu comes only after green.
2. **Confirm the base.** "This branch split from `<main>`. Is that right?"
3. **Present the menu exactly as written below, then wait:**

   ```
   1. Merge back to <base> locally
   2. Push and open a Pull Request
   3. Keep the branch as-is (I'll handle it later)
   Which option?
   ```
4. **Execute the choice.**
   - **Merge**:
     1. Switch to the base and merge.
     2. **Run the tests on the merged result.**
     3. Delete the branch with `git branch -d`, and remove the worktree if `/sdd` created it.
   - **PR**:
     1. Run `git push -u origin <branch>`.
     2. Open the PR with the forge CLI (for example `gh pr create`).
     3. In the PR body, include: a summary, the spec path, the evidence summary, **Rulings**,
        and **Deferred items**.
     4. Keep the worktree.
   - **Keep**: report the branch name and path. Change nothing.
   - **Discard** (only if the user asks): require them to type `discard`. Then remove the
     worktree and run `git branch -D`.
5. **Record** `Integration: merged`, `pr`, `kept` or `discarded` in `validation.md`. Commit it
   unless the branch was discarded.
6. **Clean up scratch.** Remove `.sdd/<feature>/`. Keep `docs/sdd/<feature>/`: it's the record.

## Safety rules

- **Never-committed files are not yours to delete.** Before removing a worktree, run
  `git status --porcelain -uall`. If there are untracked files, ask the user to choose: commit
  them, move them, delete them, or keep the worktree. No answer means keep the worktree.
- Never `--force` anything without explicit consent for that exact command.
- Pushing and opening PRs are outward-facing actions. Do them only on the user's menu choice.

## Rationalizations

| Excuse | Reality |
|--------|---------|
| "'Yeah, get rid of it' is confirmation" | Only the typed word `discard` authorizes deletion. |
| "Tests passed in validation, no need to re-run after merge" | A merge creates new code. Test it. |
| "I'll merge, it's obviously what they want" | Present the menu and wait. |
