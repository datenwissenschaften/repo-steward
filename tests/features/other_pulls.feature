Feature: Every green pull request merges, not only the steward's
  A pull request from another branch of the repository, for example one a local Claude session opened, merges
  through the same gate. The steward never closes it: when it is red or conflicts with main, the digest tells
  the owner once.

  Background:
    Given another session opened a pull request from the branch fix/search-silence

  Scenario: Another green pull request is merged
    Given CI passed
    When the steward checks its pull requests
    Then the other pull request is merged

  Scenario: Another pull request that conflicts with main is told in the digest once
    Given the pull request conflicts with main, so CI never ran
    When the steward checks its pull requests twice
    Then the other pull request stays open
    And the digest says once that it conflicts with main

  Scenario: Another red pull request is told in the digest once
    Given CI failed
    When the steward checks its pull requests twice
    Then the other pull request stays open
    And the digest says once that its CI failed

  Scenario: Another green pull request on a reviewed path merges once Codex approves
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex approves
    When the steward checks its pull requests
    Then the other pull request is merged

  Scenario: Codex's objection to another pull request mentions the owner once
    Given CI passed
    And the pull request changes .github/workflows/ci.yml
    And Codex objects
    When the steward checks its pull requests twice
    Then the other pull request stays open
    And the owner is mentioned once with the pull request and the paths
