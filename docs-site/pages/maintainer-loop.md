# The maintainer loop

`repo-steward inbox` is one long-running process. Every `sessions.poll_seconds` (30 at RetroSpeedLab) it polls its sources, starts the next session when none is running, and checks the open pull requests. Every change to its state runs on one thread, so the owner's channel, the sessions and the polls never race. Once a day it posts the digest.

```mermaid
flowchart LR
    discord[Discord request or reply] --> queue
    bugsink[Bugsink alert] --> queue
    queue[One queue] --> session[Session as the agent user]
    plans[Next open plan step] -- when the queue is empty --> session
    session --> checks[Checks from the rules file]
    checks --> pull[Pull request]
    pull --> gate{Merge gate, every 2 minutes}
    gate -- green, no owner path, no quiet window --> merged[Squash merge]
    gate -- red --> retry[Closed, back to the queue with its logs]
```

## Where work comes from

| Source | What it becomes |
| --- | --- |
| A message of the owner in the Discord channel | A request, answered in a thread of the message; a reply in that thread continues the work |
| An open GitHub issue by `repository.owner` with the `repository.issue_label` label | An instruction every session reads first |
| A red CI on `main` | The next most important work, with the failed steps of its log |
| An open [Bugsink](https://www.bugsink.com) issue | A thread of its own, and a session that fixes it |
| An open step of a Kanso implementation plan | One session and one pull request per step, when nothing else waits |

Only one session runs at a time. While one runs, the next request waits in the queue and its thread says *⏳ Queued*.

## A session

A session is one Claude Code run in the agent's checkout, on a fresh branch named `{branch_prefix}{timestamp}`, for example `maintainer/2026-12-03T0910`. Its prompt holds your product brief, the team's instructions, the red CI on `main`, the steward's own open pull requests, and the checks to pass. The agent gets the shipped skills (fix-a-bug, ci-triage, focused-tdd, systematic-debugging and more) plus your own from `repository.skills`, and reads the folders in `sessions.readable`. It has `sessions.minutes` to commit a change with a test and write its report.

Sessions run as the `agent` user through the [`deploy/sandbox`](https://github.com/datenwissenschaften/repo-steward/tree/main/deploy/sandbox) wrappers. The agent clones only the steward's bare mirror, never sees the GitHub token, and cannot push: the steward pushes the checked commit itself.

## Checks, then a pull request

When the session ends with a commit, the steward checks it before anyone opens a pull request:

1. **A report.** A session without a report is dropped: the report becomes the pull request's description.
2. **The checks again.** Every command of the `## Checks` section of your rules file on `main` runs again, exactly as listed, as the `agent` user. One failure drops the commit, and its reason goes back to the next session.

Every commit is Claude's, a Bugsink fix included. A commit that passes is pushed, and the pull request opens with the session's report as its body. The thread shows *🔀 Opened*. A dropped commit is retried once with its reason; after a second failure in a row the thread and the digest say why.

## The merge gate

Every two minutes the steward looks at every open pull request from a branch of the repository itself: its own, whose branch starts with `branch_prefix`, and any other, for example one a local Claude session opened. A pull request from a fork is never merged. It squash-merges one and deletes its branch only when:

- **CI passed** on its head commit;
- **no quiet window** is open;
- **the reviewer approves**, when it touches a path starting with one of `review.paths`, such as `.github/` or `deploy/ops/`. The steward runs `review.command` once per head on the diff and posts the verdict on the pull request, in its thread or the digest. An objection to one of its own closes it and queues its thread again with the objection; when the next pull request of that thread draws an objection too, when it is another session's, or when the reviewer cannot run, it waits for your merge and the steward mentions you once: the pull request, its paths and the one step, to merge or close it. That mention goes once the pull request merges, closes or gets a new head. With `review: null` the steward merges every green pull request.

A pull request of its own whose CI fails is closed, its branch deleted, and its thread queued again with the failed steps' logs, so the next session fixes the cause. When the failure has nothing to do with the change, the session is told to fix the tests or the CI setup instead.

One of its own that conflicts with `main` is handled the same way: GitHub runs no CI for it, so it would wait forever. It is closed, its branch deleted, and its thread queued again to start from the current `main`, keeping what `main` already has.

Any other pull request is never closed: it is not the steward's work. When it is red or conflicts with `main`, the digest says so once, with the pull request's link.

## Plans

Between requests, the steward works your [Kanso](https://github.com/datenwissenschaften/kanso) implementation plans through [kanso-runner](https://pypi.org/project/kanso-runner/). A plan is a file `docs/<name>-implementation-plan.md` on `main` with a `## Steps` list; each numbered or bulleted item is one step, and items tagged `(owner)` are left to you. A plan with only a `## Design` gets a first session that splits it into steps.

Every five minutes, when no request waits, no session runs, no quiet window is open and no usage limit holds, the steward takes the next open step and starts a session on it. The session implements exactly that step and removes it from the plan in the same commit. The next step waits until that pull request is merged. A step that fails twice pauses its plan, and the digest lists it under Open. A paused plan is tried again by itself after a day; it is also lifted as soon as the plan has no open step left, its file is gone, or you say `work on` it. The step in progress is listed under Open too.

You steer the plans with three commands, written in the channel like a request and answered at once:

| Command | Effect |
| --- | --- |
| `pause plans` | No plan session starts until you resume |
| `resume plans` | Plan sessions start again |
| `work on <name>` | The plan `docs/<name>-implementation-plan.md` goes first, also after it paused |

With `plans.hold_url` set, the steward asks your backend before each plan session and holds back while it answers `{"paused": true}`.

## Limits and quiet windows

- **Usage limits.** When Claude reports a usage limit, the sessions pause until its reset plus five minutes, or for an hour when the reset is unknown. The digest says when they start again.
- **Quiet windows.** `quiet.starts` lists daily start times in UTC, and `quiet.minutes` how long each lasts. No merge and no plan session starts inside one, so a nightly job runs undisturbed. Requests from Discord still run.

## Bugsink alerts

With a `bugsink` section, every open issue in your [Bugsink](https://www.bugsink.com) projects, those whose short ids start with one of `bugsink.projects`, becomes a thread with a short summary. An issue of a project in `bugsink.server_projects` is an outage: it is posted in the channel at once, with a Discord thread for its work; any other reaches the owner in the digest. A Claude session with the Bugsink tools fixes it, its request names the issue and holds the stack trace of the newest event, and the fix's pull request names the issue. The thread stays until Bugsink resolves the issue, and the digest lists the fix under Fixed: an issue of a project in `bugsink.server_projects` when its signal clears, any other once a merged pull request names it. An issue that comes back shows *♻️ Regressed*.

Issues of server projects get no stack trace and are not named in a pull request: their cause is on a server, such as a full disk or a stopped service, so the session repairs them with the ops tools.

## Server repairs through ops-gate

With an `ops` section, Claude's sessions get the verbs of your [ops-gate](https://github.com/datenwissenschaften/ops-gate) table (`ops.table` on `main`) as tools, and reach servers only through them, over SSH with the config mounted at `/ops/ssh_config`. Every verb runs at once; a table that still has verbs of the `approval` class stops the steward, since no owner approves a step.

The gates run a table only with a signature from your backend. Once at start and after every merge, the steward reads which table each gate runs; when one does not run main's, it asks the backend to sign main's table with `POST /maintainer/ops-tables/{commit}` and watches the gates until they install it. The backend signs only a commit on `main` whose table keeps its reach, so a session can add verbs over the existing programs but never widen its own access. The digest tells each enabling, and a refusal with its reason.

## Escalations

Sessions decide on their own. Their `escalate(kind, what, step)` tool is the only message that mentions the owner, for three kinds: `outage`, a public outage over 15 minutes it cannot fix; `money_or_account`, anything that needs money, an account, a login or a registrar; and `security`, a security incident. Any other kind is refused, and the session decides itself. The mention is two lines, the kind with what happened and then the one step only the owner can take, and it goes with the thread of its request.

## Tidy channel

The steward deletes its own messages once they are done, and never what the owner wrote or a message someone pinned:

- an outage and its Discord thread once Bugsink resolves the issue, unless the owner wrote in the thread;
- an escalation when the thread of its request goes; one of a plan session has no thread and stays;
- the mention of a held pull request once it merges, closes or gets a new head;
- the last digest when the next one posts;
- an answer to a command after the digest, once it is a day old.

A message someone already deleted is fine. The ids are kept in the steward's state files, so a restart keeps them.

## The digest

Once a day, at `discord.digest_hour` in `discord.time_zone`, the steward posts one Discord embed with a field for each section: what it merged, fixed and decided since the last digest, and what is still open, such as waiting requests, open alerts, the plan step in progress, paused plans and older Bugsink issues. Each merged pull request is a link by its number; each request or Bugsink issue is one line with its newest outcome, by its title or short id. Steps on the way, such as *🔧 Working on it*, tool steps and comments relayed from Bugsink are left out, open alerts share one line, and so do the plans paused for the same reason. The `sessions.summary_model` words these facts shorter; when it is at its usage limit, gives no answer, or its wording drops a line, a section or a link, the facts go out as they are. A digest too long for one embed goes on in the next, every field under its section's name, and the digest mentions nobody. After it, a thread with nothing left to do is closed; a later reply in its Discord thread starts new work there.
