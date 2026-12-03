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
