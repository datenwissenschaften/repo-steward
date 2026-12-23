Feature: The steward works only on its own Bugsink projects
  Bugsink's team may hold other products' projects. The steward sees, polls and resolves only the issues of the
  projects whose short ids start with one of bugsink.projects, and its tools refuse every other project.

  Background:
    Given Bugsink holds the projects retro-speedlab-backend, retro-speedlab-ops and datenwissenschaften-infrastructure
    And each of them has one open issue
    And the steward's projects start with RETRO-SPEEDLAB-

  Scenario: The poll watches only the steward's projects
    When the steward polls Bugsink
    Then it watches the issues of retro-speedlab-backend and retro-speedlab-ops

  Scenario: The projects tool lists only the steward's projects
    When a session lists the projects
    Then it sees retro-speedlab-backend and retro-speedlab-ops

  Scenario Outline: A tool call on another product's project is refused and sends nothing
    When a session calls <call> on datenwissenschaften-infrastructure
    Then the call is refused, naming datenwissenschaften-infrastructure
    And nothing is sent to Bugsink

    Examples:
      | call           |
      | issues         |
      | stacktrace     |
      | resolve        |
      | resolve_fixed  |
      | create_project |

  Scenario: An issue of the steward's own project is resolved
    When a session calls resolve on retro-speedlab-ops
    Then Bugsink resolves that issue
