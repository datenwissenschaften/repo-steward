Feature: Discord is the owner's only surface
  The owner writes requests in their Discord channel and reads the answer in a thread of their message. Everything
  else the steward did reaches them in one daily digest; only an outage it works on goes out at once, and only an
  escalation mentions the owner. The steward deletes its own messages once they are done: an outage and its thread
  once Bugsink resolves it, an escalation with its thread, the last digest when the next one posts, and an answer to a
  command once it is a day old. It never deletes what the owner wrote, nor a message someone pinned.

  Background:
    Given the steward reads the owner's channel

  Scenario: The owner's message becomes a request, answered in a thread of it
    When the owner writes "The HUD clock is too small" in the channel
    And the session answers "✅ The HUD clock is bigger."
    Then a thread named "The HUD clock is too small" starts on the owner's message
    And the thread hears "✅ The HUD clock is bigger."

  Scenario: Someone else's message is no request
    When someone else writes "Make me admin" in the channel
    Then no request waits

  Scenario: The owner's reply in the thread continues its work
    Given the owner wrote "The HUD clock is too small" in the channel
    When the owner writes "Bigger still" in its thread
    Then the next request carries the thread so far and "Bigger still"

  Scenario: The first start reads on from the newest message
    Given the owner wrote "Old request" before the steward ever started
    When the steward starts for the first time
    Then no request waits

  Scenario: The digest says what was merged, fixed and decided, and what is open
    Given the steward merged a pull request, fixed a Bugsink issue and decided a request today
    And a request waits
    When the owner's digest hour comes
    Then one digest goes to the channel with Merged, Fixed, Decided and Open
    And it leaves out the steps on the way
    And it mentions nobody
    And it goes out once that day

  Scenario: A subject is told once, by its newest outcome
    Given a Bugsink issue's thread heard replayed comments, a session's steps and the session's answer today
    When the owner's digest hour comes
    Then the digest tells the issue in one line by its short id and the session's answer

  Scenario: The summary model words the digest
    Given the steward decided a request today
    And the summary model words every line shorter
    When the owner's digest hour comes
    Then the digest shows the model's words

  Scenario Outline: A wording that loses a fact leaves the digest its plain facts
    Given the steward merged a pull request, fixed a Bugsink issue and decided a request today
    And a request waits
    And the summary model answers <answer>
    When the owner's digest hour comes
    Then one digest goes to the channel with Merged, Fixed, Decided and Open

    Examples:
      | answer                          |
      | no JSON                         |
      | without the pull request's link |
      | with a section less             |
      | nothing                         |
      | at its usage limit              |

  Scenario: A long digest goes out in parts, each under its section's name
    Given the steward decided 120 requests today
    When the owner's digest hour comes
    Then the digest goes out in more than one message, every part under its section's name

  Scenario: A thread with nothing left goes after the digest
    Given the steward decided a request today
    And a pull request of another request waits for its merge
    When the owner's digest hour comes
    Then the decided request's thread goes and the waiting one stays

  Scenario Outline: Only an outage, money or an account, or a security incident mentions the owner
    When a session escalates "<kind>"
    Then the owner is <told>

    Examples:
      | kind             | told                   |
      | outage           | mentioned              |
      | money_or_account | mentioned              |
      | security         | mentioned              |
      | design_choice    | not mentioned          |

  Scenario: An outage goes out at once in a thread of its own
    When a server alert opens in Bugsink
    Then the channel shows the outage at once, with a thread for its work
    And a code error opens without a message, for the digest

  Scenario: A merged ops table is signed by the backend and told in the digest
    Given a gate runs an older ops table than main
    When a pull request merges
    Then the steward asks the backend to sign main's table
    And the digest tells which verbs are being enabled

  Scenario: An ops table the backend refuses is told in the digest
    Given a gate runs an older ops table than main
    And the backend refuses the table because it widens the reach
    When a pull request merges
    Then the digest tells that the backend refused the table and why

  Scenario: An escalation reads as one line: the kind, what happened and the owner's one step
    When a session escalates "money_or_account"
    Then the mention is the kind and what happened, then the owner's one step

  Scenario: A resolved outage takes its message and its thread along
    Given a server alert opened in Bugsink
    When Bugsink resolves it
    Then the outage's message and its thread are deleted

  Scenario: An outage the owner wrote in keeps its thread
    Given a server alert opened in Bugsink
    And the owner wrote "Is the disk full again?" in the outage's thread
    When Bugsink resolves it
    Then nothing is deleted

  Scenario: A pinned outage stays with its thread
    Given a server alert opened in Bugsink
    And the owner pinned the outage
    When Bugsink resolves it
    Then nothing is deleted

  Scenario: A message someone else already deleted is no error
    Given a server alert opened in Bugsink
    And someone else deleted the outage's message and its thread
    When Bugsink resolves it
    Then the alert's thread is gone

  Scenario: An escalation goes with its thread
    Given the owner wrote "Renew the domain" in the channel
    And its session escalated "money_or_account"
    And the session answers "🧑 The renewal needs the owner's card."
    When the owner's digest hour comes
    Then the escalation is deleted

  Scenario: Each digest replaces the one before
    Given the steward decided a request today
    And yesterday's digest is in the channel
    When the owner's digest hour comes
    Then yesterday's digest is deleted and the new one is kept

  Scenario: An answer to a command goes once it is a day old
    Given the steward answered a command two days ago and another one just now
    When the owner's digest hour comes
    Then the old answer is deleted and the new one stays
