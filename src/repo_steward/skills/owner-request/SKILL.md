---
name: owner-request
description: Handle a request the owner sent from their console or wrote in an issue for the maintainer, and write the answer posted back to them. Use whenever the run has a request from the owner.
---

# Owner request

## Decide what it is

- **A change** (a fix, a feature, a cleanup): deliver it as a pull request with tests. It is never an issue.
- **A question:** answer it from the code, the API and the signals, with the numbers or the file and line that show it. Change nothing unless the question reveals a bug.
- **Something only a person can do:** a secret, a provider console, a server, a deploy that does not run from main. Do every part that code can do, then give the exact remaining step, in the order the person runs it.
- **A reply in a thread the maintainer opened** (an alert, a CI failure, a pull request): that thread's first post is the subject. Start from its evidence.

If a request is unclear, pick the most likely meaning, do it, and name the assumption in the answer.

## The answer

The closing answer of the run is the reply in the request's thread of the owner's console, and a push to their phone.
Write it exactly as the Console section of your brief says: the first line is what it is and what the owner needs to
do, at most one line of why, the details after that.

- Never say something is live before its deploy, and never call a check passed that did not run.
