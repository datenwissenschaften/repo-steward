---
name: ops
description: How to diagnose and repair servers through the ops tools, for disk, container, deploy and service alerts. Use before any ops tool call and whenever an alert is about a server rather than code.
---

# Server operations

The `ops` tools reach each server through an ops-gate that runs only the fixed commands of the repository's verb
table. Every call and its result appear as one line in the item's thread, and so in Bugsink. You never see a shell, a
key or sudo; a refused call says why. Each tool's description names its hosts and its hourly limit.

## Diagnose first

Read before you change anything: the read verbs show disks, containers, an app's status and logs, and a system unit's
journal. Name the one number that matters (free space, space freed) in the answer; the full numbers go in the report.

## Repair narrowly

Repairs are rate-limited per server, so pick the one that frees the most for the least risk.

- Disk alerts: prune first, the build cache, old images or stopped containers, whichever the numbers show is large.
  Read the disk again afterwards and report the space freed.
- Restart an app only when its status and logs show it is stuck or crashed and a restart is the fix. Never restart
  blindly, never to "see if it helps". The gate refuses to restart the steward itself and the guarded apps.

## Propose what is destructive

A verb of the approval class needs the owner. Call `propose_action(host, verb, arguments, reason)` with a reason that
names the evidence, for example "the journal holds 4.1 GB of the 3.9 GB left on /". The owner gets Approve and Deny on
the item's card: Approve runs it once. A step the thread shows as denied never runs: do not propose it again, find
another way or say what is left in the answer.

## A missing verb

When the fix needs a command no verb covers, add the verb to the verb table in a pull request, with tests. The servers
only learn it once the owner approves enabling it on the card after the merge, so say in the answer what the verb will
do and leave the alert open. `gate_table` shows which table a server's gate runs.
