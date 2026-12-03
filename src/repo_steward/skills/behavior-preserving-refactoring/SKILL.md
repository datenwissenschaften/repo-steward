---
name: behavior-preserving-refactoring
description: Refactor existing code without introducing new behavior or compatibility paths.
---

Identify the behavior that callers rely on. Trace callers and side effects with semantic or structural search where available. Reuse an existing implementation before introducing a new boundary. For a seam shared across modules, verify behavior at the public entry point before and after moving code. Keep behavioral changes in a separate change.
