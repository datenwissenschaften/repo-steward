Feature: Claude builds, Codex reviews
  Every session is a Claude Code session, a fix for a Bugsink alert included, and Codex reviews its exact commit.
  A commit Codex rejects never becomes a pull request.

  Background:
    Given a card for an issue of a code component in Bugsink

  Scenario: A Bugsink alert is fixed in a Claude session that Codex reviews
    Given Codex approves the commit
    When the steward works on the card
    Then a Claude session with the Bugsink tools gets the issue and the stack trace of its newest event
    And the session can interview the owner in the card's thread and is told when to
    And Codex reviewed the commit
    And the pull request names the issue once

  Scenario: A fix Codex rejects never becomes a pull request
    Given Codex rejects the commit
    When the steward works on the card
    Then no pull request opens and the card hears why
