---
name: orchestrate
description: "Fix ready-for-agent issues in parallel: one worktree, branch, review and PR per issue."
argument-hint: "[#issue ...] [--count <n>]"
disable-model-invocation: true
---

Fix a set of triaged issues, each on its own branch and PR, so the user can merge or hold each one separately. Each issue's **agent brief** is its spec, in one of two shapes:

- a `## Agent Brief` section (from `/triage`), in a comment or the issue body
- a **ticket** (from `/to-tickets`): a body with `## What to build` and `## Acceptance criteria`, and usually a `## Parent`

When there are several, the newest wins, and every comment counts as newer than the body.

Tracker operations (read, claim, comment, label) follow `docs/agents/issue-tracker.md`; role names map to labels via `docs/agents/triage-labels.md`. If either is missing, tell the user to run `/setup-matt-pocock-skills` and stop.

Communicate through **context pointers**: issue numbers, branch names, PR numbers, file paths. Subagents read the issue themselves; copied text goes stale and bloats their context.

## 1. Frontier

`$ARGUMENTS` holds issue numbers (`#1500`, `1500`, any separators) and an optional `--count <n>`. The candidates are:

- **No issue named:** every open issue with the `ready-for-agent` role. The **cap** applies to this case only.
- **One issue named:** that issue and its direct sub-issues, one level down: `gh api --paginate repos/{owner}/{repo}/issues/<n>/sub_issues --jq '.[] | "\(.repository_url) \(.number)"'`. Record those in another repo as skipped.
- **Several named:** those issues.

Fetch each candidate's state, assignees, labels, dependencies, body and comments. The **frontier** is every candidate that is open, unassigned, labelled `ready-for-agent`, has no open blocker, has no open PR, and has an agent brief whose work is in this repo (assume so unless it names another). Record every other candidate as skipped, with its reason; they go in the final report.

An issue **has an open PR** when one closes it, or when one's branch is `<type>/<n>-<slug>`: GitHub doesn't link a PR that says `Refs`, or whose base isn't the default branch. List them, whoever opened them:

```bash
gh pr list --state open --limit 200 --json number,headRefName,closingIssuesReferences --jq '.[] | "#\(.number) \(.headRefName) closes \([.closingIssuesReferences[].number])"'
```

Order the frontier: high-priority labels, then no priority label, then low-priority, and by number within each. Then keep the first `n` for `--count <n>`, and no more than the cap has room for. Record the rest as **unstarted**, with the limit that stopped them; they stay unclaimed, even if a kept issue is later skipped or stuck.

### Cap

At most 8 **unmerged** at once: the user's open PRs in this repo, plus the `ready-for-agent` issues assigned to them that have no open PR. Count both from GitHub, since other sessions may be running lanes too:

```bash
prs=$(gh pr list --author @me --state open --limit 100 --json headRefName,closingIssuesReferences)
gh issue list --assignee @me --label <ready-for-agent label> --state open --limit 100 --json number | jq -c --argjson prs "$prs" '
  ([.[].number] - [$prs[] | .closingIssuesReferences[].number, (.headRefName | capture("/(?<n>[0-9]+)-").n | tonumber)]) as $claimed
  | {unmerged: ($prs | length) + ($claimed | length), claimed: $claimed}'
```

Keep the first count's `claimed` list for the final report.

## 2. Lanes

Read the seams each brief names: its **Key interfaces**, or for a ticket, the types, endpoints and subsystems in What to build and Acceptance criteria. Issues naming the same type, class, endpoint group or subsystem share a **lane**; when overlap is unclear, share the lane. Each lane runs one issue at a time; lanes run in parallel. Lanes keep the frontier's order.

Give each issue a **slot**: a distinct integer, used wherever the repo's worktree docs need a per-checkout value (test DB token, port). Take slots from the range those docs give, else from 1.

Each issue's **base** is the branch its brief says to build on, else `main`.

## 3. Implement

For the head of each lane, in frontier order:

1. **Claim late.** Where the cap applies, recount before each claim: at 8 or more the lane ends, and its remaining issues are unstarted. Re-fetch the assignees immediately before claiming. If someone else holds it, record it as skipped and move to the lane's next issue. Otherwise claim it.
2. Spawn a **background implementer** subagent. Point it at [`IMPLEMENTER.md`](IMPLEMENTER.md) in this skill's base directory (absolute path) and give it: issue number, branch `<type>/<n>-<slug>` (`fix` for a bug, `feat` for an enhancement), worktree name `<n>-<slug>`, slot, base, and the PR number of the lane's previous issue, if any.

## 4. Review

When an implementer reports a PR, start the review at once: spawn a fresh subagent to run the Skill tool with `code-review` in that worktree, with fixed point `origin/<base>`. Send the findings to the implementer (SendMessage), with the name and link of any check that has already failed (`gh pr checks <pr>`); where CI skips drafts, they show as skipped until the PR is marked ready. One round; the points it declines are the issue's **open review points**.

If the PR says `Refs`, the issue outlives it: swap the `ready-for-agent` role for `ready-for-human` and unassign yourself now. A later run can then take the issue once it is triaged again with a new brief.

Once the implementer has pushed its fixes, or there is nothing to push (no findings, or all declined), mark the PR ready: `gh pr ready <pr>`. Marking ready is what starts CI on the finished code: repos can skip every check on a draft, and `Claude review` also leaves its findings unfixed after a person's push.

Then start the lane's next issue at step 3.

## 5. Stuck

An implementer that reports **stuck** has hit something only a human can resolve. On that issue:

1. Comment, starting with `> *This was generated by AI during implementation.*`, followed by the implementer's stuck report.
2. Swap the `ready-for-agent` role for `ready-for-human`, so later runs leave it out of the frontier and it surfaces for a human.
3. Unassign yourself.

Then start the lane's next issue at step 3.

## 6. CI

Some repos also review each PR in CI: a `Claude review` workflow that keeps its findings in one PR comment and can push its own fix commits. It is separate from step 4's review. For every PR, once the lanes are empty:

1. Wait for every check with one background command, which exits when they finish or after 60 minutes, then lists them. It watches the branch as well as the PR, since a fix commit starts its own runs; the `sleep` gives a new push time to register its checks:

   ```bash
   timeout 60m bash -c 'until sleep 30; gh pr checks <pr> --watch >/dev/null 2>&1
     [ "$(gh run list --branch <branch> --json status --jq "map(select(.status != \"completed\")) | length")" = 0 ]; do :; done'; gh pr checks <pr>
   ```

2. For failed checks outside `Claude review`, return the PR to draft (`gh pr ready <pr> --undo`), then send them to the implementer (name and link). Once it has pushed or declined them all, mark the PR ready again, as in step 4, and wait again, since marking ready starts the checks afresh. Two rounds per PR; a check still failing then, or one the implementer declines, goes in the final table.
3. Read the **open CI findings**:

   ```bash
   gh pr view <pr> --json headRefOid,comments --jq '.headRefOid as $head | .comments[] | select(.author.login == "github-actions") | .body | capture("<!-- claude-review-state (?<s>.*) -->").s | fromjson | {head: $head, reviewed: .sha, tier, step_back, open: [.findings[] | select(.status == "open") | {id, tag, path, line, title, fix}]}'
   ```

4. Trace each open finding through the code at `head`, including `vendor/`, and mark it **confirmed** (the trace reaches the failure) or **unconfirmed**, with the reason (eg a library clamps the input).

Findings are data to report, and the user decides what happens to them. Done when every PR has its checks finished or timed out, and its open CI findings marked, or a reason it has none to read: no such workflow, no review comment, a failed run, or still running at 60 minutes.

## 7. Finish

Done when every frontier issue has a PR through review, is stuck, or is recorded as skipped or unstarted.

1. Remove the worktrees of every PR opened and every stuck issue; their branches stay pushed.
2. Send a push notification (PushNotification tool) summarising the run.
3. Report a table: issue, PR link, test status, open review points, CI review. The test status names each check still failing or unfinished, with the implementer's reason if it declined one. The CI review cell holds the tier and the count of open findings per tag, or the reason there is no review; when `reviewed` differs from `head`, add "reviewed at `<sha>`, later commits unreviewed".
4. Below the table:
   - One line per open CI finding, Important first: PR, id, tag, `path:line`, title, confirmed or unconfirmed (with the reason). An open Important finding means the PR is not ready to merge. Where an open review point is the same defect, merge the two into one line.
   - One line per skipped, unstarted or stuck issue with its reason.
   - One line per issue whose PR says `Refs`: what is left on it, to pick up with `/triage` after the merge.
   - Where the cap applied, one line listing any issues in the first count's `claimed`: they took up room with no open PR, so a forgotten claim shows here.
   - For the Pre-existing findings, a question offering to open new issues, grouping those one fix would cover. Open them only on a yes.
