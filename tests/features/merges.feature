Feature: CI decides, the owner keeps the keys
  The steward merges its own pull request once CI passed on its head, no quiet window runs and it touches none of
  the owner's paths. No review stands between a green pull request and its merge.

  Background:
    Given the steward opened a pull request for the owner's thread

  Scenario: A green pull request is merged
    Given CI passed
    When the steward checks its pull requests
    Then the pull request is merged and its thread is told

  Scenario: A green pull request without any review in its description is merged
    Given CI passed
    And the pull request's description names no review
    When the steward checks its pull requests
    Then the pull request is merged and its thread is told

  Scenario: A pull request whose CI still runs waits
    Given CI still runs
    When the steward checks its pull requests
    Then the pull request is not merged

  Scenario: A red pull request goes back to work with its failure log
    Given CI failed
    When the steward checks its pull requests
    Then the pull request is closed and the thread is queued again with the log

  Scenario: A pull request that conflicts with main starts again from the current main
    Given the pull request conflicts with main, so CI never ran
    When the steward checks its pull requests
    Then the pull request is closed and the thread is queued again to start from the current main

  Scenario: The owner's paths wait for the owner's merge
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    When the steward checks its pull requests
    Then the pull request is not merged
    And the thread hears once that it needs the owner's merge
    And the owner is mentioned once with the pull request and the paths

  Scenario: Without owner paths a green change to CI merges
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And the repository names no owner paths
    When the steward checks its pull requests
    Then the pull request is merged and its thread is told

  Scenario: A quiet window holds the merge
    Given CI passed
    And a quiet window began ten minutes ago
    When the steward checks its pull requests
    Then the pull request is not merged
