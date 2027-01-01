Feature: A plan's pull request that conflicts with main starts its step again
  CI never runs on a pull request that conflicts with main, and no author but the steward will resolve it, so the
  plan runner would wait on it forever and no plan would move on. The steward closes it, deletes its branch and
  works the step again from the current main; the conflict counts as one failure of the step.

  Background:
    Given a plan session opened a pull request

  Scenario: A plan's conflicting pull request is closed and its step starts again from the current main
    Given the pull request conflicts with main, so CI never ran
    When the steward polls the plans
    Then the pull request is closed and its branch is deleted
    And the next session works on the step again from the current main

  Scenario: A plan's pull request waits while GitHub still computes whether it conflicts
    Given GitHub still computes whether the pull request conflicts
    When the steward polls the plans
    Then the pull request stays open and no other session starts
