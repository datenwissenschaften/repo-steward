---
name: ops
description: How to diagnose and repair servers through the ops tools, for disk, container, deploy and service alerts. Use before any ops tool call and whenever an alert is about a server rather than code.
---

# Server operations

The `ops` tools reach each server through an ops-gate that runs only the fixed commands of the repository's verb
table. Every call and its result appear as one line in the work's thread, and so in Bugsink and the digest. You never see a shell, a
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

## A missing verb

When the fix needs a command no verb covers, add the verb to the verb table in a pull request, with tests. After the
merge the steward asks the backend to sign the new table, and the backend signs it only while the table keeps its
user, hosts, programs and guarded apps; the servers then install it within minutes. So add or change verbs over the
existing programs, say in the answer what the verb will do, and leave the alert open until a server runs it. `gate_table` shows which table a server's gate runs.
