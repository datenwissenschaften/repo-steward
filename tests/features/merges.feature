Feature: CI decides, Codex reviews the keys
  The steward merges its own pull request once CI passed on its head and no quiet window runs. One that touches a
  reviewed path merges only after Codex approves its diff; an objection goes back to the thread once, and the owner
  is mentioned only when the objection stays or Codex cannot review. That mention goes once the pull request merges,
  closes or gets a new head.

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

  Scenario: A green change to a reviewed path merges once Codex approves
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex approves
    When the steward checks its pull requests
    Then the pull request is merged and its thread is told
    And the pull request and its thread carry Codex's verdict once
    And the owner is not mentioned

  Scenario: Codex's objection goes back to the thread
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex objects
    When the steward checks its pull requests
    Then the pull request is closed and the thread is queued again with Codex's objection
    And the owner is not mentioned

  Scenario: An objection that stays after the fix mentions the owner once
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex objects
    When the steward checks its pull requests
    And the thread's next pull request draws an objection too
    Then the pull request is not merged
    And the owner is mentioned once with the pull request and the paths

  Scenario: A reviewed path waits for the owner when Codex cannot review
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex cannot run
    When the steward checks its pull requests twice
    Then the pull request is not merged
    And the thread hears once that it needs the owner's merge
    And the owner is mentioned once with the pull request and the paths

  Scenario: Without a review a green change to CI merges
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And the repository names no review
    When the steward checks its pull requests
    Then the pull request is merged and its thread is told

  Scenario: A quiet window holds the merge
    Given CI passed
    And a quiet window began ten minutes ago
    When the steward checks its pull requests
    Then the pull request is not merged

  Scenario Outline: The owner's mention goes once the held pull request <moves>
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex cannot run
    And the steward checked its pull requests
    When the pull request <moves>
    And the steward checks its pull requests again
    Then the owner's mention of the held head is deleted

    Examples:
      | moves             |
      | is merged by hand |
      | gets a new head   |

  Scenario: A restart keeps the held head, so the owner is not mentioned again
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex cannot run
    And the steward checked its pull requests
    When the steward restarts and checks its pull requests
    Then the pull request is not merged
    And the owner is not mentioned
