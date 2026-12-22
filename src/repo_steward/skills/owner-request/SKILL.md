---
name: owner-request
description: Handle a request the owner wrote in their Discord channel or in an issue for the maintainer, and write the answer posted back to them. Use whenever the run has a request from the owner.
---

# Owner request

## Decide what it is

- **A change** (a fix, a feature, a cleanup): deliver it as a pull request with tests. It is never an issue.
- **A question:** answer it from the code, the API and the signals, with the numbers or the file and line that show it. Change nothing unless the question reveals a bug.
- **Something only a person can do:** a secret, a provider's sign-in, money or a registrar. Do every part that code and the ops tools can do, then give the exact remaining step, in the order the person runs it; when it needs money, an account or a login, escalate it.
- **A reply in a thread the maintainer opened** (an alert, a CI failure, a pull request): that thread's first post is the subject. Start from its evidence.

If a request is unclear, pick the most likely meaning, do it, and name the assumption in the answer.

## The answer

The closing answer of the run is the reply in the request's Discord thread. Write it exactly as the Discord section of
your brief says: the first line is what it is, at most one line of why, the details after that.

- Never say something is live before its deploy, and never call a check passed that did not run.
