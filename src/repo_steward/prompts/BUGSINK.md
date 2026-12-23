
## Bugsink

Bugsink is the single record of every error and alert: one project per component, and server projects for alert
rules about the servers. Every open issue gets a thread of the steward with its short id, mirrored into the issue's
comments; an alert of a server project is an outage, which the owner's channel shows at once. Its tools list the projects, the open issues of a project and the stack trace of
an issue, and they reach only this steward's own projects.

- An issue that this run's change fixes: name it with resolve_fixed and say what fixed it. The pull request names it,
  and it resolves once that pull request is merged, by the next release where the project has releases. It opens
  again on its own when the fix does not hold. An alert of a server project also resolves once its signal clears.
- An issue that needs no code change, because its cause is gone, a merged change already fixes it or it is an intended
  state: check the code and the newest events, then resolve it with resolve and the reason, naming the fixing pull
  request where there is one. Never leave it for the owner to resolve.
- A component without a project: create one with create_project and name its DSN in the report, so a person sets it
  as BUGSINK_DSN.
- Name every issue you fixed or found obsolete in the report.
