# CO3219 project guidance

- Read README.md for ownership and the integration milestone.
- Read docs/coursework-setup-log.md for architecture and verified infrastructure evidence. Later checkpoints supersede earlier pending items.
- Use docs/siji-cloud3-setup.txt as a historical reference for cloud3 provisioning.
- Record verified coursework infrastructure results in docs/coursework-setup-log.md. Label proposals and unverified results. Keep credentials and join tokens outside Git.
- Use an individual branch and pull request for changes. Coordinate deployment to the shared K3s namespace before applying changes.

## Shared setup log workflow

- The authoritative shared log is this clone's `docs/coursework-setup-log.md`.
  Merged `origin/main` is the shared baseline. Branch entries are pending until
  their PR merges. ChatGPT Sources and files outside this repository are snapshots.
- At the start of a session, check `git status --short --branch` and fetch origin.
  Read this file, README.md and the latest log. On your individual branch, merge
  `origin/main` when the worktree is clean. If dirty, preserve and inspect existing
  work before syncing; do not automatically stash, reset or discard it. Do not
  switch branches in another active session's worktree; use a separate worktree.
- Append dated entries with author and evidence. Record what changed, the result,
  test environment, relevant command/output or evidence path, and remaining limits.
  Distinguish observed results, user-reported results, proposals and pending work.
  Use `## YYYY-MM-DD HH:MM TZ - Jayden or Siji - Subject` for new entries.
- Keep historical entries intact. Correct or supersede an earlier result with a
  new entry. Avoid rewriting the entire log or changing the other contributor's
  entries just to refresh a summary. Do not infer peer completion from a plan.
- Commit related log entries with code/test changes on your own branch. Before
  finalising a PR, fetch again, merge updated main and review the combined diff.
  Resolve overlapping log edits by preserving both valid entries and their
  evidence. Never choose an entire `ours` or `theirs` file to resolve a log conflict.
  If entries disagree, retain their provenance and mark the discrepancy unresolved.
- Push your branch and use a PR. Merge only when authorised; after merge, both
  contributors must fetch and merge main into their next working branches.
- Keep credentials and real Secret values out of entries and screenshots.
- Export an upload snapshot with `python3 scripts/export_setup_log.py DESTINATION`
  after fetching. The exporter reads merged `origin/main`, not unmerged local
  changes. Include separately uploaded images if a web chat needs screenshot
  content. Exporting does not update ChatGPT Sources or notify the other member.
- Do not independently edit a snapshot in the ChatGPT folder. Put the update in
  the repository log, merge it through a PR, then export again. If the exporter
  detects an edited snapshot, reconcile its changes into Git before replacing it.
