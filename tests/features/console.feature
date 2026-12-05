Feature: The owner talks to the steward in their own console
  The console signs in only the owner through Discord, turns their actions into sessions,
  sends approvals to the backend that holds the signing key, pushes to their phone,
  and shows cards that other services put in.

  Scenario: The owner signs in with Discord
    Given the steward's console
    When the owner signs in with Discord
    Then the console has a session for the owner

  Scenario: A stranger is refused
    Given the steward's console
    When a stranger signs in with Discord
    Then the console refuses them with 403
    And the stranger has no session

  Scenario: A request from the console starts a session
    Given the owner signed in to the console
    When the owner sends "Make the HUD clock bigger" from the console
    Then a session works on it in a new thread
    And its card says the steward is working on it

  Scenario: An action from another site is refused
    Given the owner signed in to the console
    When another site sends an action with the owner's cookie
    Then the console refuses it with 403 and nothing is queued

  Scenario: An approval goes through the backend and comes back signed
    Given the owner signed in to the console
    And a session proposed retire on main
    Then the card's Approve opens the backend's decision on that proposal
    When the backend sends the owner back with the approval
    Then the steward runs the step once with the backend's signature

  Scenario: An answer reaches the owner's phone
    Given the owner signed in to the console
    And the owner's phone subscribed to pushes
    When a session answers a thread with "✅ The disk has room again."
    Then the phone gets a push that opens that thread

  Scenario: Another service's card is approved
    Given the owner signed in to the console
    And the owner's phone subscribed to pushes
    When the article pipeline puts a card with its API key
    Then the console shows the card and the phone gets a push
    When the owner presses the card's Publish
    Then the article pipeline takes the owner's action once

  Scenario: A card without the API key is refused
    Given the steward's console
    When a card is put without the API key
    Then the console refuses it with 401

  Scenario: A form shortcut opens a thread with its filled-in request
    Given the owner signed in to the console
    When the owner presses the shortcut "New A/B test"
    Then the New request card shows the form's fields
    When the owner sends the form with "Hero headline", "Watch live", "Beat the AI" and "click"
    Then a session works on the filled-in request in a new thread
    And the form closes

  Scenario: A form with an empty field is not sent
    Given the owner signed in to the console
    When the owner presses the shortcut "New A/B test"
    And the owner sends the form with "Hero headline", "", "Beat the AI" and "click"
    Then the console asks for every field and nothing is queued

  Scenario: A report shortcut shows yesterday's numbers as a card
    Given the owner signed in to the console
    And the numbers service answers with its report
    When the owner presses the shortcut "Yesterday's numbers"
    Then a card shows each number with its 7-day average and its change
    And a good move is green, a bad move is red and a flat one is grey
    And a missing value shows as a dash and a rise from zero shows its arrow without a percentage
    And the numbers service was asked with its bearer key

  Scenario: A table report shows a line per row
    Given the owner signed in to the console
    And the numbers service answers with a table of running tests
    When the owner presses the shortcut "Yesterday's numbers"
    Then the card shows each row with its column names

  Scenario: A report that cannot be fetched says so on its card
    Given the owner signed in to the console
    And the numbers service is down
    When the owner presses the shortcut "Yesterday's numbers"
    Then its card says the report could not be loaded and why

  Scenario: The theme's heading font is served by the steward under its strict policy
    Given the owner's console has RetroSpeedLab's theme
    When the page loads its theme
    Then the theme names the heading font the steward serves and turns the scanlines on
    And the font comes from the steward itself as woff2
