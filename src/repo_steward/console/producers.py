import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from a2ui.core.basic_catalog.v1_0 import AnyComponent
from pydantic import BaseModel, ConfigDict, Field

from repo_steward.console.a2ui import IDENTIFIER, Surface, dumped
from repo_steward.state import loaded, saved

CARDS_FILE = "producer-cards.json"
ACTIONS_FILE = "producer-actions.json"
SURFACE = "producer-{card}"
CARD = r"^[a-z0-9][a-z0-9-]{0,63}$"
ROOT = "root"


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    title: str = Field(min_length=1, max_length=200)
    notify: bool
    components: list[AnyComponent] = Field(min_length=1)
    data: dict[str, Any]


@dataclass(slots=True, frozen=True)
class ProducerCard:
    id: str
    title: str
    components: list[dict[str, Any]]
    data: dict[str, Any]


@dataclass(slots=True, frozen=True)
class Taken:
    id: int
    card: str
    action: dict[str, Any]


def cards_of(found: dict[str, Any]) -> dict[str, ProducerCard]:
    return {key: ProducerCard(**kept) for key, kept in found.items()}


def card_of(card: str, upload: Upload) -> ProducerCard:
    components = [dumped(component) for component in upload.components]
    ids = [component["id"] for component in components]
    if ROOT not in ids or len(set(ids)) != len(ids):
        raise ValueError(f"the components need unique ids and one named {ROOT}")
    if not all(IDENTIFIER.fullmatch(id) for id in ids):
        raise ValueError(f"component ids are identifiers that match {IDENTIFIER.pattern}")
    return ProducerCard(card, upload.title, components, upload.data)


class Producers:
    """Cards that other services put into the console, and the owner's actions on them until they are taken."""

    def __init__(self, folder: Path) -> None:
        self.cards_path = folder / CARDS_FILE
        self.actions_path = folder / ACTIONS_FILE
        self.cards = loaded(self.cards_path, cards_of, dict[str, ProducerCard]())
        self.actions = loaded(self.actions_path, lambda found: [Taken(**kept) for kept in found], list[Taken]())

    def put(self, card: ProducerCard) -> None:
        self.cards[card.id] = card
        saved(self.cards_path, json.dumps({key: asdict(kept) for key, kept in self.cards.items()}))

    def remove(self, card: str) -> bool:
        if self.cards.pop(card, None) is None:
            return False
        saved(self.cards_path, json.dumps({key: asdict(kept) for key, kept in self.cards.items()}))
        return True

    def surfaces(self) -> tuple[Surface, ...]:
        return tuple(
            Surface(SURFACE.format(card=card.id), tuple(card.components), card.data) for card in self.cards.values()
        )

    def act(self, card: str, action: dict[str, Any]) -> None:
        number = max((taken.id for taken in self.actions), default=0) + 1
        self.actions.append(Taken(number, card, action))
        self.save_actions()

    def taken(self, number: int) -> bool:
        kept = [taken for taken in self.actions if taken.id != number]
        found, self.actions = len(kept) != len(self.actions), kept
        self.save_actions()
        return found

    def save_actions(self) -> None:
        saved(self.actions_path, json.dumps([asdict(taken) for taken in self.actions]))
