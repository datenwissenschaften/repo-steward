
## Bugsink

Bugsink is the single record of every error and alert: one project per component, and server projects for alert
rules about the servers. Every open issue is posted to the maintainer channel with its short id, and its thread is
mirrored into the issue's comments. Its tools list the projects, the open issues of a project and the stack trace of
an issue.

- An issue that this run's change fixes: name it with resolve_fixed and say what fixed it. The pull request names it,
  and it resolves once that pull request is merged, by the next release where the project has releases. It opens
  again on its own when the fix does not hold. An alert of a server project also resolves once its signal clears.
- An issue that cannot happen anymore, because its code is gone or it belongs to an old release: check the code,
  then name it in the report with the reason. The owner resolves it.
- A component without a project: create one with create_project and name its DSN in the report, so a person sets it
  as BUGSINK_DSN.
- Name every issue you fixed or found obsolete in the report.
- The owner says a task is done: re-run the check or the read that failed. Start the answer with ✅ only when the
  check really passed, and say what you saw: the maintainer then resolves the card's issue in Bugsink, while an alert
  of a server project still closes once its signal clears. Otherwise the answer's first line is the one thing still
  missing.
