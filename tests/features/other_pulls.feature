Feature: Every green pull request merges, not only the steward's
  A pull request from another branch of the repository, for example one a local Claude session opened, merges
  through the same gate. The steward never closes it: when it is red or conflicts with main, the console tells
  the owner once.

  Background:
    Given another session opened a pull request from the branch fix/search-silence

  Scenario: Another green pull request is merged
    Given CI passed
    When the steward checks its pull requests
    Then the other pull request is merged

  Scenario: Another pull request that conflicts with main is shown to the owner once
    Given the pull request conflicts with main, so CI never ran
    When the steward checks its pull requests twice
    Then the other pull request stays open
    And the console says once that it conflicts with main

  Scenario: Another red pull request is shown to the owner once
    Given CI failed
    When the steward checks its pull requests twice
    Then the other pull request stays open
    And the console says once that its CI failed
