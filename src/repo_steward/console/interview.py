from typing import Any

from a2ui.core.basic_catalog.v1_0 import ButtonComponent

from repo_steward.console.a2ui import Component, bound, column, dumped, event_button, field, row, text
from repo_steward.interviews import Interview, Option

OTHER = "/other/{question}"
ANSWER = "answer"


# an option is a button with its label and its description; the picked one stands out
def option(id: str, picked: bool, choice: Option, context: dict[str, Any]) -> list[Component]:
    button = ButtonComponent.model_validate(
        {
            "id": id,
            "child": f"{id}_body",
            "variant": "primary" if picked else "default",
            "action": {"event": {"name": ANSWER, "context": {**context, ANSWER: choice.label}}},
        }
    )
    about = [text(f"{id}_label", f"**{choice.label}**", "body"), text(f"{id}_about", choice.description, "caption")]
    return [dumped(button), column(f"{id}_body", [part["id"] for part in about]), *about]


def question_parts(interview: Interview, index: int) -> list[Component]:
    asked, picked = interview.questions[index], interview.answers.get(index)
    context = {"interview": interview.id, "question": index}
    options = [
        option(f"q{index}_o{number}", choice.label == picked, choice, context)
        for number, choice in enumerate(asked.options)
    ]
    other = OTHER.format(question=index)
    send = event_button(f"q{index}_send", "Send", "default", ANSWER, {**context, ANSWER: bound(other)})
    return [
        text(f"q{index}", f"**{asked.question}**", "body"),
        column(f"q{index}_options", [shown[0]["id"] for shown in options]),
        *(part for shown in options for part in shown),
        row(f"q{index}_answer", [f"q{index}_other", f"q{index}_send"]),
        field(f"q{index}_other", "Other", other, "shortText"),
        *send,
    ]


# every question of an open interview, and the data its Other fields write to
def interview_parts(interview: Interview | None) -> tuple[list[Component], dict[str, Any]]:
    if interview is None:
        return [], {}
    parts = [part for index in range(len(interview.questions)) for part in question_parts(interview, index)]
    return parts, {"other": {str(index): "" for index in range(len(interview.questions))}}
