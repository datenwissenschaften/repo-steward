Feature: One validated configuration
  Everything product-specific lives in one YAML file, loaded once; private values come from the environment.

  Scenario: RetroSpeedLab's real setup loads
    Given the vault has set the private values
    When the steward loads examples/retrospeedlab/steward.yaml
    Then it maintains datenwissenschaften/retro-speedlab-suite
    And a pull request that touches deploy/ waits for the owner's merge
    And the console admits only the owner from the environment

  Scenario: A repository without owner paths loads
    Given the vault has set the private values
    And the config names no owner paths
    When the steward loads the config
    Then a pull request that touches deploy/ merges once green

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

  Scenario: A form whose request names a field it lacks stops the steward
    Given the vault has set the private values
    And a form shortcut's request names the field budget that the form lacks
    When the steward loads the config
    Then it refuses to start, naming budget

  Scenario: The console's look and time zone load with the config
    Given the vault has set the private values
    When the steward loads examples/retrospeedlab/steward.yaml
    Then the console's heading font is the woff2 file beside the config
    And the console says times in Africa/Johannesburg

  Scenario: A heading font that is no woff2 file stops the steward
    Given the vault has set the private values
    And the theme names the heading font fonts/missing.woff2
    When the steward loads the config
    Then it refuses to start, naming fonts/missing.woff2

  Scenario: A time zone that does not exist stops the steward
    Given the vault has set the private values
    And the console's time zone is Mars/Olympus
    When the steward loads the config
    Then it refuses to start, naming Mars/Olympus
