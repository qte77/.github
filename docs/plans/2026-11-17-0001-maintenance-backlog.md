# Plan 2026-11-17-0001 — Maintenance backlog

**Status:** OPEN, opened 2026-11-17 from the qte77 estate maintenance sweep. That sweep ranks open issues, alerts and
TODOs by value and effort; this plan lists this repo's rows above its cut, each checked live on 2026-11-17. The sweep
found no open PRs, alerts or TODO markers here, only issues. Lower-value open issues (#22, #29, #37) are not part of
this arc and stay in GitHub Issues.

**Updated 2026-11-29.** Shipped or closed: rows 1, 2, 4 and 5 (#35, #34 and #23 closed 2026-11-17, #63 closed as
not planned 2026-11-22) and row 6 (#44 closed 2026-11-26, after Dependabot bumped the tag-form pin in two pilot callers).
Outside the rows, `v0.1.3` was released on 2026-11-29 via #85. It ships #82 (bump-version fails when the base branch
moved, #79) and #84 (publish-release trims a trailing `---` from the notes, #83). Open: rows 3, 7 and 8.

## Start here

**What's next, in order:**

1. **Row 7, Dependabot `github-actions` updates in callers (#18).** The release-workflow pins are covered by row 6.
   What remains is `lint-md-links.yml`, which callers pin to a `main` commit: see the 2026-11-26 progress comment on
   #18 for the per-repo breakdown and the config drafts waiting for a decision.
2. **Row 3 (#70)** needs the owner to set up a GitHub App and its secrets.
3. **Row 8 (#19)** waits for the owner's call (see the default below).

Four callers were re-pinned to `v0.1.3` by hand on 2026-11-29: qte77/gha-rxiv-feed-action#267,
qte77/gha-rxiv-paper-eval#132, qte77/gha-contribution-ascii#117 and qte77/gha-llms-txt-action#36. Moving the other
callers from `v0.1.2` to `v0.1.3` is left to Dependabot. Callers' Dependabot cooldowns count from the release
date, so bump PRs are expected from early December; callers still on `v0.1.2` after that are re-pinned by hand.

**The loop:** one topic per branch and PR. Changes to `.github/workflows/` here affect every caller, so check the
callers before changing an input or a filename. Strike the row in the same PR that ships it. Merge once CI is green and the owner has given the
go-ahead for the session.

**Owner gates:** rows 3 and 8. Row 3 needs a GitHub App and secrets set up by the owner.

**Watch-outs:**

- Caller PRs touch workflow files in other repos. Those repos' own rulesets and required checks apply.
- Bump PRs opened with `GITHUB_TOKEN` start no `pull_request` workflows (row 3), so a required check may not report on
  them until the PR is closed and reopened by a person.

## Source map

| Row | Files and refs |
|---|---|
| 1 | `.github/workflows/lint-md-links.yml` `notify` job (upsert and auto-close shipped in #50, 2026-10-31); lychee step has no `GITHUB_TOKEN`. Evidence comment on #35, 2026-11-17. |
| 2 | `.github/workflows/lint-md-links.yml` uses `DavidAnson/markdownlint-cli2-action` and `lycheeverse/lychee-action`; callers allow-list both today (e.g. gha-sbom-action, green since 2026-11-13). Evidence comment on #63, 2026-11-17. |
| 3 | `.github/workflows/bump-version.yml` inputs `app_client_id` / `app_private_key` (added in #54); issue #70. |
| 4 | `.github/workflows/lint-actions.yml` (`workflow_call`: actionlint, yamllint, zizmor) is on `main`; issue #34. |
| 5 | `.github/workflows/bump-version.yml` (reusable bump, shipped in #24); issue #23 chose a reusable workflow over a Marketplace repo. |
| 6 | Issue #44 (steps 1-3, done-when; closed 2026-11-26). Tags `v0.1.2` (`aeef158f`, 2026-11-21) and `v0.1.3` (`d448a754`, 2026-11-29), cut by `bump.yml` / `release.yml`. Callers pin `@<sha>  # v<tag>`; README section "Keeping caller SHA pins fresh" (#78). |
| 7 | Issue #18 (caller list and the `dependabot.yml` snippet). |
| 8 | Issue #19; `.github/workflows/lint-md-links.yml` and every caller's `uses:` line. |

## Decisions (with defaults)

- **Row 2 (#63).** Callers already work through the allow-list. Default: keep the issue open as low priority; do it
  only if a new caller should not need the allow-list step.
- **Row 5 (#23).** Its chosen form (a reusable workflow) shipped in #24 and runs in callers. Default: close it; caller
  adoption of the reusable release workflows is tracked in the estate maintenance plan, not here.
- **Row 8 (#19).** A rename breaks every caller's `uses:` line, and Dependabot can't migrate a filename. Default: do it
  only together with a later round of caller re-pin PRs (one caller PR does both), or close it.

## Remaining work

| # | Item | Value / effort | Gate | Done when |
|---|---|---|---|---|
| ~~1~~ | ~~Close #35 (notify upsert shipped in #50), or narrow it to the optional lychee token point~~ | shipped | owner | #35 closed 2026-11-17 |
| ~~2~~ | ~~Decide #63 (pinned run steps so callers need no allow-list)~~ | closed, not planned | owner | #63 closed as not planned 2026-11-22 |
| 3 | Bump PRs run their required checks: create the estate GitHub App, store its credentials, pass them from callers (#70) | broken automation / M | owner | A bump PR opened by the reusable workflow runs every required check without a manual reopen |
| ~~4~~ | ~~Close #34 (reusable `lint-actions.yml` is on `main`)~~ | shipped | owner | #34 closed 2026-11-17 |
| ~~5~~ | ~~Close #23 per the default~~ | shipped | owner | #23 closed 2026-11-17 |
| ~~6~~ | ~~Re-pin callers to `@<sha>  # v<tag>` and confirm a Dependabot bump (#44 steps 2-3)~~ | shipped | agent | #44 closed 2026-11-26: Dependabot bumped the tag form in gha-rxiv-paper-eval#127 and gha-rxiv-feed-action#262. #44 notes three callers left out of that rollout; the estate maintenance plan follows them. Four callers moved on to `v0.1.3` by hand on 2026-11-29 (see Start here) |
| 7 | Dependabot `github-actions` updates in every caller (#18) | automation / S | agent | Each caller listed in #18 has a `github-actions` Dependabot entry; #18 closed |
| 8 | Rename `lint-md-links.yml` to `lint-md-and-links.yaml` (#19) | hygiene / M | owner | Owner decision applied: renamed with all callers migrated, or #19 closed |
