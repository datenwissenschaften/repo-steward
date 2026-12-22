---
name: fix-a-bug
description: Find the root cause of an error from Bugsink, an alert, a red CI run or the owner's report, and fix it with the smallest tested change. Use for any bug.
---

# Fix a bug

1. **Read the evidence.** Take the full stack trace from Bugsink, the alert text or the failed CI log. Note when it started, how often it happens, and which deploy came just before.
2. **Find the cause, not the symptom.** Read the code on the stack. Grep every caller of the function you will touch. Fix once, in the shared code that is wrong.
3. **Prove it.** Write a test that fails before the fix and passes after it, as small as the bug allows.
4. **Smallest complete change.** Change the callers, tests and fixtures the fix breaks. Add nothing that was not asked.
5. **Checks.** Run every check of the repository until all pass.
6. **Close the loop.** Name the Bugsink issue the change fixes with resolve_fixed, and name the commit; it resolves once the pull request is merged. An issue that needs no change, because main already fixes it or its cause is gone, you resolve yourself with resolve and the reason.

Never hand a bug off as a GitHub issue. If the fix does not fit the run, write in the report exactly what is done, what is missing and where, so the next run continues it.

The product's own skills may add the failure patterns its code has had; read them when they fit.
