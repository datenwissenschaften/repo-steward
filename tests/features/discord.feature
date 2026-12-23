Feature: Discord is the owner's only surface
  The owner writes requests in their Discord channel and reads the answer in a thread of their message. Everything
  else the steward did reaches them in one daily digest; only an outage it works on goes out at once, and only an
  escalation mentions the owner.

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
