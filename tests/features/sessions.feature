Feature: Claude builds, CI decides
  Every session is a Claude Code session, a fix for a Bugsink alert included. A commit that passes the repository's
  checks becomes a pull request, which merges once CI is green; a commit that fails them never becomes one.

  Background:
    Given a thread for an issue of a code component in Bugsink

  Scenario: A Bugsink alert is fixed in a Claude session and its commit becomes a pull request
    Given the commit passes the repository's checks
    When the steward works on the thread
    Then a Claude session with the Bugsink tools gets the issue and the stack trace of its newest event
    And the session can escalate to the owner and is told when to
    And the pull request names the issue once

  Scenario: A fix that fails a check never becomes a pull request
    Given the commit fails the check "uv run pytest"
    When the steward works on the thread
    Then no pull request opens and the thread hears why
