import asyncio
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from repo_steward.state import new_id
from repo_steward.threads import Threads

ASKS = "🧑 {question}"
MORE_QUESTIONS = "{count} more questions wait below it."
WENT_ON = "⏱️ No answer in time: going on with {labels}."
ANSWERED = "{question} {answer}"
OVER = "That interview is over: the session went on without it."
UNANSWERED = "Write the answer first."

Work = Callable[[], None]


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Option(Shape):
    label: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=200)


class Question(Shape):
    question: str = Field(min_length=1, max_length=200)
    header: str = Field(min_length=1, max_length=30)
    options: tuple[Option, ...] = Field(min_length=2, max_length=4)


class Asked(Shape):
    questions: tuple[Question, ...] = Field(min_length=1, max_length=4)


@dataclass(slots=True)
class Interview:
    id: str
    thread: str
    questions: tuple[Question, ...]
    answers: dict[int, str]
    done: threading.Event


def asks(asked: Asked) -> str:
    first = ASKS.format(question=asked.questions[0].question)
    rest = len(asked.questions) - 1
    return first if rest == 0 else f"{first}\n{MORE_QUESTIONS.format(count=rest)}"


class Interviews:
    """A running session's questions to the owner, open in its thread until every one has an answer or time runs out."""

    def __init__(self, call: Callable[[Work], None], threads: Threads, wait: timedelta) -> None:
        self.call = call
        self.threads = threads
        self.wait = wait
        self.lock = threading.Lock()
        self.open: dict[str, Interview] = {}

    # from the session's thread: its notes reach the inbox through the steward's loop
    def ask(self, thread: str, asked: Asked) -> Interview:
        interview = Interview(new_id(), thread, asked.questions, {}, threading.Event())
        with self.lock:
            self.open[interview.id] = interview
        self.call(partial(self.threads.note, thread, asks(asked)))
        logger.info(f"Thread {thread} interviews the owner: {asked.questions[0].question}")
        return interview

    # the answers in the order of the questions, or None once the wait is over without them
    def answers(self, interview: Interview) -> list[str] | None:
        answered = interview.done.wait(self.wait.total_seconds())
        with self.lock:
            self.open.pop(interview.id, None)
        if answered:
            return [interview.answers[index] for index in range(len(interview.questions))]
        labels = ", ".join(question.options[0].label for question in interview.questions)
        self.call(partial(self.threads.note, interview.thread, WENT_ON.format(labels=labels)))
        return None

    def open_in(self, thread: str) -> Interview | None:
        with self.lock:
            return next((interview for interview in self.open.values() if interview.thread == thread), None)

    # from the console on the steward's loop; a notice when the answer cannot be taken
    def answer(self, id: str, question: int, text: str) -> str | None:
        with self.lock:
            interview = self.open.get(id)
            if interview is None or interview.done.is_set():
                return OVER
            if not text.strip():
                return UNANSWERED
            if question not in range(len(interview.questions)):
                raise ValueError(f"interview {id} has no question {question}")
            interview.answers[question] = text.strip()
            complete = len(interview.answers) == len(interview.questions)
        if complete:
            self.threads.said(interview.thread, "\n".join(answered(interview.questions, interview.answers)))
            interview.done.set()
        return None


def answered(questions: tuple[Question, ...], answers: dict[int, str]) -> list[str]:
    return [ANSWERED.format(question=asked.question, answer=answers[index]) for index, asked in enumerate(questions)]


SERVER_NAME = "owner"
TOOL_NAME = "interview"
ALLOWED_TOOLS = [f"mcp__{SERVER_NAME}__{TOOL_NAME}"]
ABOUT = (
    "Ask the owner 1 to 4 questions in this thread while you work, each with 2 to 4 options and your recommendation "
    "first. It waits for the owner's answers and returns them; the owner may also answer in their own words. Only for "
    "real product decisions, never for routine work."
)
OPTION_SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string"}, "description": {"type": "string"}},
    "required": ["label", "description"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "minItems": 1,
            "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "header": {"type": "string", "maxLength": 30},
                    "options": {"type": "array", "minItems": 2, "maxItems": 4, "items": OPTION_SCHEMA},
                },
                "required": ["question", "header", "options"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["questions"],
    "additionalProperties": False,
}
HEARD = "The owner answered:\n{lines}"
TIMED_OUT = "The owner did not answer in time. Go on with your recommendation and say so in your answer:\n{lines}"


def told(text: str, error: bool) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "is_error": error}


def interview_tool(interviews: Interviews, thread: str) -> SdkMcpTool[Any]:
    async def interview(arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            asked = Asked.model_validate(arguments)
        except ValidationError as error:
            return told(str(error), True)
        answers = await asyncio.to_thread(interviews.answers, interviews.ask(thread, asked))
        if answers is None:
            recommended = {index: question.options[0].label for index, question in enumerate(asked.questions)}
            return told(TIMED_OUT.format(lines=listed(asked.questions, recommended)), False)
        return told(HEARD.format(lines=listed(asked.questions, dict(enumerate(answers)))), False)

    return tool(TOOL_NAME, ABOUT, SCHEMA)(interview)


def listed(questions: tuple[Question, ...], answers: dict[int, str]) -> str:
    return "\n".join(f"- {line}" for line in answered(questions, answers))


def interview_server(interviews: Interviews, thread: str) -> McpSdkServerConfig:
    return create_sdk_mcp_server(name=SERVER_NAME, tools=[interview_tool(interviews, thread)])
