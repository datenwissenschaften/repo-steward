Feature: The console is one conversation with the maintainer
  Threads, alerts, approvals, plan news, reports and the cards of other services arrive as messages.
  What needs the owner comes first, then what is running, then what is done, and each message is short.

  Scenario: What needs the owner is pinned above what runs and what is done
    Given a thread that needs the owner, a thread in work and a finished thread
    When the console shows the conversation
    Then the messages come as Needs you, Working on it and Done
    And the side list names each thread with its section and its headline

  Scenario: A message shows one button and keeps the rest in its menu
    Given a thread that needs the owner, a thread in work and a finished thread
    When the console shows the conversation
    Then the thread that needs the owner shows Retry and a menu with Done, check again and Dismiss
    And the thread in work shows no button
    And the finished thread shows Dismiss and a menu with Work on it again

  Scenario: An approval keeps Approve and Deny in sight
    Given a thread that needs the owner, a thread in work and a finished thread
    And a session proposed retire on main in the thread in work
    When the console shows the conversation
    Then the thread in work moves to Needs you with Approve and Deny in sight

  Scenario: Beside an approval the thread's own buttons wait in its menu
    Given a thread that needs the owner, a thread in work and a finished thread
    And a session proposed retire on main in the thread that needs the owner
    When the console shows the conversation
    Then the thread that needs the owner shows Approve and Deny and a menu with Retry, Done, check again and Dismiss

  Scenario: A Bugsink alert reads as a title with its id in small text
    Given a Bugsink alert "RETRO-SPEEDLAB-OPS-3 · error · Relay down on main"
    When the console shows the conversation
    Then its message is titled "Relay down on main" with "RETRO-SPEEDLAB-OPS-3 · error" in small text

  Scenario: Links read as chips instead of raw addresses
    Given a thread that needs the owner, a thread in work and a finished thread
    And the thread in work opened pull request 41 "feat: a bigger HUD clock" with CI running
    When the console shows the conversation
    Then the thread in work shows the chip "PR #41 · feat: a bigger HUD clock · CI running"
    And its thread shows the note as "🔀 Opened [PR #41](https://github.com/acme/game/pull/41)"

  Scenario: Times read as relative in the owner's time zone
    Given a thread that needs the owner, a thread in work and a finished thread
    And the finished thread's last note is 2 hours old
    When the console shows the conversation
    Then the finished thread says "2 h ago"

  Scenario: A long text is summarized, never cut, and the rest is behind More
    Given a thread whose answer is "📋 Website on Reflex: port web/site (home, games, records, the shop and the blog), same brand look (palette, fonts, robots), and one deploy for both.\nThe old site stays until the switch.\n- every page keeps its address"
    When the console opens that thread
    Then the note reads "📋 Website on Reflex" with "The old site stays until the switch." below it
    And its More holds the whole text without an ellipsis

  Scenario: Plan news arrives as a message and there is no Plans box
    Given the plan "python-web" works on "2. Website on Reflex: port web/site (home, games, records), same brand look"
    When the console shows the conversation
    Then a message in Working on it reads "📋 python-web: 2. Website on Reflex"
    And no surface is a Plans box
    And the input's menu holds Pause plans

  Scenario: Paused plans ask the owner to resume them
    Given the owner paused the plans
    When the console shows the conversation
    Then a message in Needs you reads "⏸️ Plans are paused." with the one button Resume plans

  Scenario: A thread opens as its own conversation with the reply at the bottom
    Given a thread that needs the owner, a thread in work and a finished thread
    When the console opens the thread that needs the owner
    Then its notes come oldest first, the owner's on one side and the maintainer's on the other
    And its state and buttons follow the notes, and the reply input comes last

  Scenario: Without shortcuts no chips show above the input
    Given a thread that needs the owner, a thread in work and a finished thread
    When the console shows the conversation
    Then the input has no chips above it
