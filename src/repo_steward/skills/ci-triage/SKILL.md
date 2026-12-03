---
name: ci-triage
description: Isolate the root cause of a failed check, Bugsink alert, or regression before editing.
---

Use the systematic-debugging skill. Start with the failing job at the reported SHA. Read the earliest actionable error and the surrounding stack frames. Expand the log only if the cause remains unclear.

Reproduce with the narrowest repository check. Trace the affected symbol and its callers. Change one causal factor at a time. Preserve the failing input as a regression test when it represents a new behavior.

Report the failing command, the root cause, and the check that passed afterward.
