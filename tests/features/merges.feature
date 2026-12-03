Feature: CI decides, the owner keeps the keys
  The steward merges its own pull request only when CI passed, Codex approved its exact head commit,
  no quiet window runs and it touches none of the owner's paths.

  Background:
    Given the steward opened a pull request for the owner's thread

  Scenario: A green pull request Codex approved is merged
    Given CI passed
    When the steward checks its pull requests
    Then the pull request is merged and its thread is told

  Scenario: A red pull request goes back to work with its failure log
    Given CI failed
    When the steward checks its pull requests
    Then the pull request is closed and the thread is queued again with the log

  Scenario: An approval of an older commit does not count
    Given CI passed
    And the review approved an older commit
    When the steward checks its pull requests
    Then the pull request is not merged

  Scenario: Only Codex's approval counts
    Given CI passed
    And the pull request names an approval by Claude instead of Codex
    When the steward checks its pull requests
    Then the pull request is not merged

  Scenario: The owner's paths wait for the owner's merge
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    When the steward checks its pull requests
    Then the pull request is not merged
    And the thread hears once that it needs the owner's merge

  Scenario: A quiet window holds the merge
    Given CI passed
    And a quiet window began ten minutes ago
    When the steward checks its pull requests
    Then the pull request is not merged
