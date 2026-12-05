Feature: A paused plan's thread follows the plan
  A plan whose step failed twice pauses in a thread of its own. The pause and its thread go together: when the plan
  has no open step left, when its file is gone, when the owner says work on it, and after a day, when the plan is
  tried again by itself.

  Background:
    Given the suite plan paused in a thread an hour ago

  Scenario: A paused plan without open steps loses its pause and its thread
    Given the plan's steps moved out of its Steps
    When the steward polls the plans
    Then the plan is no longer paused and its thread is deleted

  Scenario: A deleted paused plan loses its pause and its thread
    Given the plan's file is deleted
    When the steward polls the plans
    Then the plan is no longer paused and its thread is deleted

  Scenario: Work on a paused plan deletes its thread
    When the owner says "work on suite"
    Then the plan is no longer paused and its thread is deleted

  Scenario: A plan paused less than a day ago stays paused
    When the steward polls the plans
    Then the plan stays paused in its thread and no session starts

  Scenario: A paused plan is tried again after a day
    Given a day has passed since the plan paused
    When the steward polls the plans
    Then the plan is no longer paused and its thread is deleted
    And a session works on the plan's next step

  Scenario: A plan tried again that fails twice pauses again in a new thread
    Given a day has passed since the plan paused
    And the plan's step keeps failing
    When the steward polls the plans twice
    Then the plan is paused again in a new thread

  Scenario: An inbox saved by repo-steward 0.4 loads with its paused plans and their threads
    Given an inbox saved by repo-steward 0.4 with six paused plans and their threads
    When the steward loads it
    Then each paused plan keeps its thread and counts as paused since the load
    And the paused plans whose steps moved out lose their threads on the first poll
