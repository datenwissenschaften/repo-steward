# The maintainer loop

The gears behind every request: where work comes from, how it is checked, and when it merges.

`repo-steward inbox` is one long-running process. Every `sessions.poll_seconds` it polls its sources, starts the next session if none runs, and checks open pull requests. All state changes run on one thread, so the channel, sessions and polls never race. Once a day it posts the digest.

```mermaid
flowchart LR
    discord[Discord request or reply] --> queue
    bugsink[Bugsink alert] --> queue
    queue[One queue] --> session[Session as the agent user]
    plans[Next open plan step] -- when the queue is empty --> session
    session --> checks[Checks from the rules file]
    checks --> pull[Pull request]
    pull --> gate{Merge gate, every 2 minutes}
    gate -- green, approved if reviewed, no quiet window --> merged[Squash merge]
    gate -- red --> retry[Closed, back to the queue with its logs]
```

## Where work comes from

| Source | Becomes |
| --- | --- |
| An owner message in the Discord channel | A request, answered in a thread; a reply there continues the work |
| An open issue by `repository.owner` with `repository.issue_label` | An instruction every session reads first |
| A red CI on `main` | Top work, with the failed steps of its log |
| An open [Bugsink](https://www.bugsink.com) issue | A thread and a session that fixes it |
| An open step of a Kanso implementation plan | One session and one pull request, when nothing else waits |

One session runs at a time. Waiting requests show *⏳ Queued*.

## A session

A session is one Claude Code run in the agent's checkout, on a fresh branch `{branch_prefix}{timestamp}`, such as `maintainer/2026-12-03T0910`. Its prompt holds your brief, the team's instructions, the red CI on `main`, the steward's open pull requests and the checks to pass. It gets the shipped skills (fix-a-bug, ci-triage, focused-tdd, systematic-debugging and more), the latest [Kanso](https://github.com/datenwissenschaften/kanso) release, downloaded fresh for every session, your skills from `repository.skills`, and read access to `sessions.readable`. It has `sessions.minutes` to commit a change with a test and write a report.

Sessions run as `agent` through the [`deploy/sandbox`](https://github.com/datenwissenschaften/repo-steward/tree/main/deploy/sandbox) wrappers. The agent clones only the steward's bare mirror, never sees the GitHub token and can't push. The steward pushes the checked commit. If Kanso's release can't be downloaded, the session doesn't start and the thread says why.

## Checks, then a pull request

Before a pull request opens:

1. **A report.** No report, no pull request. The report becomes its description.
2. **The checks again.** Every command in the `## Checks` section of your rules file on `main` runs again, as listed, as `agent`. One failure drops the commit and its reason goes to the next session.

3. **A secret scan.** `gitleaks git` scans the new commits in the steward's mirror with the `.gitleaks.toml` on `main`, so a commit can't allowlist its own secret. A finding, or no gitleaks on the image, stops the push and the thread says why.

A passing commit is pushed and the thread shows *🔀 Opened*. A dropped commit is retried once with its reason. After a second failure in a row, the thread and the digest say why.

## The merge gate

Every two minutes the steward checks each open pull request from a branch of the repository: its own (`branch_prefix`) and others, such as one a local Claude session opened. Forks never merge. It squash-merges and deletes the branch only when:

- **CI passed** on the head commit;
- **no quiet window** is open;
- **the reviewer approves**, if the pull request touches a path starting with one of `review.paths`, such as `.github/` or `deploy/ops/`. `review.command` runs once per head on the diff and the verdict goes on the pull request. An objection to the steward's own pull request closes it and requeues the thread with the objection. It waits for your merge, with one mention, when the next pull request of that thread draws an objection too, when it is another session's, or when the reviewer can't run. The mention names the pull request, its paths and the one step to take, and goes away once it merges, closes or gets a new head. With `review: null` every green pull request merges.

Its own pull request with red CI is closed, the branch deleted, and the thread requeued with the failed logs. If the failure is unrelated to the change, the session fixes the tests or CI setup instead. A conflict with `main` gets the same treatment, since GitHub runs no CI for it: closed, and requeued to start from the current `main`.

Other pull requests are never closed. If one is red or conflicts, the digest says so once, with its link.

## Plans

Between requests the steward works your [Kanso](https://github.com/datenwissenschaften/kanso) plans through [kanso-runner](https://pypi.org/project/kanso-runner/). A plan is `docs/<name>-implementation-plan.md` on `main` with a `## Steps` list. Each item is one step; items tagged `(owner)` are left to you. A plan with only a `## Design` first gets a session that splits it into steps.

Every five minutes, if no request waits, no session runs, and no quiet window or usage limit holds, the steward starts a session on the next open step. The session does exactly that step and removes it from the plan in the same commit. The next step waits for that merge.

A step that fails twice pauses its plan and the digest lists it under Open, as it does the step in progress. A paused plan retries after a day, or resumes when it has no open step left, its file is gone, or you say `work on` it.

Steer plans from the channel; answers come at once:

| Command | Effect |
| --- | --- |
| `pause plans` | No plan session starts until you resume |
| `resume plans` | Plan sessions start again |
| `work on <name>` | `docs/<name>-implementation-plan.md` goes first, even if paused |

With `plans.hold_url` set, the steward asks your backend before each plan session and waits while it answers `{"paused": true}`.

## Limits and quiet windows

- **Usage limits.** When Claude reports a limit, sessions pause until the reset plus five minutes, or an hour if the reset is unknown. The digest says when they resume.
- **Quiet windows.** `quiet.starts` lists daily start times in UTC; `quiet.minutes` is the length. No merge or plan session starts inside one. Discord requests still run.

## Bugsink alerts

With a `bugsink` section, every open issue in your projects (short ids starting with one of `bugsink.projects`) becomes a thread with a short summary. A Claude session with the Bugsink tools fixes it: its request names the issue and holds the newest event's stack trace, and the fix's pull request names the issue. The thread stays until Bugsink resolves the issue. A returning issue shows *♻️ Regressed*.

Issues in `bugsink.server_projects` are outages. They post in the channel at once with a thread; other issues reach the owner in the digest. Their cause is on a server, such as a full disk or a stopped service, so they get no stack trace, no pull request names them, and the session repairs them with the ops tools. They count as fixed when the signal clears; others when a merged pull request names them.

## Server repairs through ops-gate

With an `ops` section, sessions get the verbs of your [ops-gate](https://github.com/datenwissenschaften/ops-gate) table (`ops.table` on `main`) as tools. They reach servers only through them, over SSH with the config at `/ops/ssh_config`. Every verb runs at once. A table that still has `approval` verbs stops the steward, since no owner approves steps.

Gates run only a table signed by your backend. At start and after every merge, the steward checks which table each gate runs. If one is behind main, it asks the backend to sign main's table (`POST /maintainer/ops-tables/{commit}`) and watches until the gates install it. The backend signs only a commit on `main` whose table keeps its reach, so a session can add verbs over existing programs but never widen its access. The digest reports each signing and any refusal with its reason; when the backend answers with a server error, the steward asks again ten minutes later.

## Escalations

Sessions decide on their own. Their `escalate(kind, what, step)` tool is the only way to mention the owner, for three kinds:

- `outage`: a public outage over 15 minutes it can't fix;
- `money_or_account`: anything needing money, an account, a login or a registrar;
- `security`: a security incident.

Other kinds are refused and the session decides itself. The mention is two lines, what happened and the one step only the owner can take, and goes with the request's thread.

## Tidy channel

The steward deletes its own finished messages, never the owner's or a pinned one:

- an outage and its thread once Bugsink resolves the issue, unless the owner wrote in the thread;
- an escalation when its request's thread goes; a plan session's escalation has no thread and stays;
- a held pull request's mention once it merges, closes or gets a new head;
- the last digest when the next one posts;
- a command's answer after the digest, once it is a day old.

Message ids live in the state files, so a restart keeps them.

## The digest

Once a day, at `discord.digest_hour` in `discord.time_zone`, the steward posts one Discord embed: merged, fixed, decided since the last digest, and what is open (waiting requests, open alerts, the plan step in progress, paused plans, older Bugsink issues). A merged pull request is a link by number; a request or Bugsink issue is one line with its newest outcome. Steps on the way, tool steps and relayed Bugsink comments are left out. Open alerts share one line, as do plans paused for the same reason.

`sessions.summary_model` shortens the wording. If it hits its limit, gives no answer, or drops a line, section or link, the facts go out as they are. A digest too long for one embed continues in the next. The digest mentions nobody. Afterwards, threads with nothing left to do are closed; a later reply in one starts new work there.
