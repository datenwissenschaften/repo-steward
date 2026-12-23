Feature: One validated configuration
  Everything product-specific lives in one YAML file, loaded once; private values come from the environment.

  Scenario: RetroSpeedLab's real setup loads
    Given the vault has set the private values
    When the steward loads examples/retrospeedlab/steward.yaml
    Then it maintains datenwissenschaften/retro-speedlab-suite
    And a pull request that touches deploy/ops/ merges only after Codex approves
    And it reads the owner and their Discord channel from the environment

  Scenario: A repository without a review loads
    Given the vault has set the private values
    And the config names no review
    When the steward loads the config
    Then a pull request that touches deploy/ops/ merges once green

  Scenario: A private value the environment lacks stops the steward
    Given the vault has not set DISCORD_OWNER_ID
    When the steward loads examples/retrospeedlab/steward.yaml
    Then it refuses to start, naming DISCORD_OWNER_ID

  Scenario: A key the steward does not know stops the steward
    Given the vault has set the private values
    And the config carries the old key lab_starts
    When the steward loads the config
    Then it refuses to start, naming lab_starts

  Scenario: An unquoted quiet-window start stops the steward
    Given the vault has set the private values
    And the quiet window starts at 1:35 without quotes
    When the steward loads the config
    Then it refuses to start, naming the quoted time

  Scenario: A quiet window holds back merges while it lasts
    Given a quiet window that starts at 13:35 for 45 minutes
    Then 14:19 is quiet
    And 14:20 is not quiet
    And 01:40 is not quiet

  Scenario: The digest's hour and time zone load with the config
    Given the vault has set the private values
    When the steward loads examples/retrospeedlab/steward.yaml
    Then the digest goes out at 8 in Africa/Johannesburg

  Scenario: A digest hour past the day stops the steward
    Given the vault has set the private values
    And the digest hour is 24
    When the steward loads the config
    Then it refuses to start, naming digest_hour

  Scenario: A time zone that does not exist stops the steward
    Given the vault has set the private values
    And the owner's time zone is Mars/Olympus
    When the steward loads the config
    Then it refuses to start, naming Mars/Olympus

  Scenario: The console section of 0.6 stops the steward
    Given the vault has set the private values
    And the config carries the old key console
    When the steward loads the config
    Then it refuses to start, naming console
