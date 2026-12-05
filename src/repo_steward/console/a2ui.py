import re
from dataclasses import dataclass
from typing import Any, Literal

from a2ui.core.basic_catalog.v1_0 import (
    ButtonComponent,
    CardComponent,
    ChoicePickerComponent,
    ColumnComponent,
    ModalComponent,
    RowComponent,
    TextComponent,
    TextFieldComponent,
)
from a2ui.core.schema.v1_0.agent_to_renderer import (
    CreateSurface,
    CreateSurfaceMessage,
    DeleteSurface,
    DeleteSurfaceMessage,
    UpdateComponents,
    UpdateComponentsMessage,
    UpdateDataModel,
    UpdateDataModelMessage,
)
from a2ui.core.schema.v1_0.common_types import (
    ActionEvent,
    ActionEventWrapper,
    ActionFunctionCallWrapper,
    DataBinding,
    FunctionCall,
    SingleReference,
)
from pydantic import BaseModel

# A2UI protocol v1.0 with its basic catalog, as @a2ui/web_core 0.17 renders it
CATALOG = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
LABEL = "{id}_label"
# the console opens a menu or the whole text itself; the steward never hears this action
OPEN_MODAL = "modal"
MENU = "menu"
MENU_ITEMS = "menu_items"
MORE = "more"
MORE_TEXT = "more_text"
# the renderer accepts only UAX #31 identifiers as component ids, so no hyphens
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

Component = dict[str, Any]
Message = dict[str, Any]
Variant = Literal["default", "primary", "borderless"]
FieldVariant = Literal["shortText", "longText"]


@dataclass(slots=True, frozen=True)
class Surface:
    id: str
    components: tuple[Component, ...]
    data: dict[str, Any]


def dumped(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def bound(path: str) -> DataBinding:
    return DataBinding.model_validate({"@path": path})


def text(id: str, content: str, variant: Literal["caption", "body"]) -> Component:
    return dumped(TextComponent(id=SingleReference(id), text=content, variant=variant))


def column(id: str, children: list[str]) -> Component:
    return dumped(ColumnComponent(id=SingleReference(id), children=[SingleReference(child) for child in children]))


def row(id: str, children: list[str]) -> Component:
    return dumped(
        RowComponent(
            id=SingleReference(id),
            children=[SingleReference(child) for child in children],
            justify="start",
            align="center",
        )
    )


def card(id: str, child: str) -> Component:
    return dumped(CardComponent(id=SingleReference(id), child=SingleReference(child)))


def field(id: str, label: str, path: str, variant: FieldVariant) -> Component:
    return dumped(TextFieldComponent(id=SingleReference(id), label=label, value=bound(path), variant=variant))


def choice(id: str, label: str, options: tuple[str, ...], path: str) -> Component:
    picker = ChoicePickerComponent.model_validate(
        {
            "id": id,
            "label": label,
            "options": [{"label": option, "value": option} for option in options],
            "value": bound(path),
            "variant": "mutuallyExclusive",
        }
    )
    return dumped(picker)


def event_button(id: str, label: str, variant: Variant, name: str, context: dict[str, Any]) -> list[Component]:
    action = ActionEventWrapper(event=ActionEvent(name=name, context=context))
    button = ButtonComponent(
        id=SingleReference(id), child=SingleReference(LABEL.format(id=id)), variant=variant, action=action
    )
    return [dumped(button), text(LABEL.format(id=id), label, "body")]


def modal(id: str, trigger: str, content: str) -> Component:
    shown = ModalComponent(id=SingleReference(id), trigger=SingleReference(trigger), content=SingleReference(content))
    return dumped(shown)


# a quiet button that opens a dialog with the given content
def opener(id: str, label: str, described: str, content: str) -> list[Component]:
    trigger = f"{id}_button"
    button = ButtonComponent.model_validate(
        {
            "id": trigger,
            "child": LABEL.format(id=trigger),
            "variant": "borderless",
            "action": {"event": {"name": OPEN_MODAL, "context": {}}},
            "@accessibility": {"label": described},
        }
    )
    return [modal(id, trigger, content), dumped(button), text(LABEL.format(id=trigger), label, "body")]


def menu(items: list[list[Component]]) -> list[Component]:
    listed = column(MENU_ITEMS, [item[0]["id"] for item in items])
    return [*opener(MENU, "⋯", "More actions", MENU_ITEMS), listed, *(part for item in items for part in item)]


def more(whole: str) -> list[Component]:
    return [*opener(MORE, "More", "The whole text", MORE_TEXT), text(MORE_TEXT, whole, "body")]


def link_button(id: str, label: str, variant: Variant, url: str) -> list[Component]:
    opened = FunctionCall.model_validate({"@call": "openUrl", "args": {"url": url}})
    button = ButtonComponent(
        id=SingleReference(id),
        child=SingleReference(LABEL.format(id=id)),
        variant=variant,
        action=ActionFunctionCallWrapper(functionCall=opened),
    )
    return [dumped(button), text(LABEL.format(id=id), label, "body")]


def created(surface: Surface) -> Message:
    shown = CreateSurface(
        surfaceId=surface.id, catalogId=CATALOG, components=list(surface.components), dataModel=surface.data
    )
    return dumped(CreateSurfaceMessage(createSurface=shown))


def updated(surface: Surface) -> list[Message]:
    components = UpdateComponents(surfaceId=surface.id, components=list(surface.components))
    data = UpdateDataModel(surfaceId=surface.id, path="/", value=surface.data)
    return [
        dumped(UpdateComponentsMessage(updateComponents=components)),
        dumped(UpdateDataModelMessage(updateDataModel=data)),
    ]


def deleted(surface: str) -> Message:
    return dumped(DeleteSurfaceMessage(deleteSurface=DeleteSurface(surfaceId=surface)))
