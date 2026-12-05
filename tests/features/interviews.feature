Feature: A running session interviews the owner in its thread
  Claude asks one to four questions with two to four options each, its recommendation first.
  The owner answers in the thread, and the answers go back to the same run at once.

  Scenario: The owner's answer reaches the running session at once
    Given a session works on the thread "Keep the leaderboard"
    When the session asks "Which database keeps the leaderboard?" with SQLite first and Postgres
    Then the thread needs the owner and shows the question with SQLite first, each with its description
    And the side list names the question as the thread's headline
    And the thread view asks the question once, in the card that takes the answer
    And the owner's phone gets a push that asks "Which database keeps the leaderboard?"
    When the owner picks "SQLite"
    Then the session hears "SQLite" in the same run
    And the thread keeps the question and the owner's answer
    And the interview leaves the thread

  Scenario: The owner answers in their own words
    Given a session works on the thread "Keep the leaderboard"
    When the session asks "Which database keeps the leaderboard?" with SQLite first and Postgres
    And the owner answers "A JSON file in the bucket" under Other
    Then the session hears "A JSON file in the bucket" in the same run

  Scenario: Several questions go back once each has an answer
    Given a session works on the thread "Keep the leaderboard"
    When the session asks two questions
    And the owner picks "SQLite"
    Then the session still waits and the picked option is marked
    When the owner picks "Daily"
    Then the session hears "SQLite" and "Daily" in the same run

  Scenario: Without an answer in time the session goes on with its recommendation
    Given a session works on the thread "Keep the leaderboard"
    And the session waits only a moment for answers
    When the session asks "Which database keeps the leaderboard?" with SQLite first and Postgres
    And the owner does not answer in time
    Then the session hears to go on with its recommendation SQLite
    And the thread says the session went on with its recommendation
    And a late answer is told the interview is over

  Scenario: An interview outside the rules is refused
    Given a session works on the thread "Keep the leaderboard"
    When the session asks a question with only one option
    Then the tool refuses it, naming the rule, and the thread shows no interview
