"""Tests for the record line event of the Yale Access Bluetooth Activity Explore integration."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yalexs_ble_activity_explore.const import EVENT_RECORD
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er

from . import (
    CODE_OPERATION_SLOT_1,
    ENTITY_ID,
    activity_device,
    async_deliver,
    last_data,
    record_data,
)

# The own time of CODE_OPERATION_SLOT_1.
CODE_OPERATION_SLOT_1_TIME = 1793077244


async def test_a_record_line_has_the_entitys_data_with_its_icon_device_and_entity(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
    record_states: list[State],
) -> None:
    """A CodeOperation's line has the record entity's data, its icon, the integration's device, and the record entity, at the record's own time."""
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (event,) = record_lines_events
    assert event.data == {
        **last_data(record_states),
        "icon": "mdi:lock-open-variant",
        "device_id": activity_device(hass, loaded_entry).id,
        "entity_id": ENTITY_ID,
    }
    assert event.time_fired_timestamp == CODE_OPERATION_SLOT_1_TIME


async def test_a_record_line_has_no_entity_when_the_entity_is_not_registered(
    entity_registry: er.EntityRegistry,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """With the record entity's registry entry removed, the line has no entity_id."""
    entity_registry.async_remove(ENTITY_ID)

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (event,) = record_lines_events
    assert "entity_id" not in event.data


@pytest.mark.parametrize("record_lines", [False])
async def test_with_record_lines_off_only_the_entity_is_triggered(
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
    record_states: list[State],
) -> None:
    """With record_lines off, a record fires no line and still triggers the record entity."""
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    assert record_lines_events == []
    assert last_data(record_states)["event_type"] == "code_operation"


async def test_the_line_is_fired_before_the_entity_under_one_context(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
) -> None:
    """The line is fired before the record entity takes its new state, and both have one context id."""
    fired: list[Event] = []

    @callback
    def _async_fired(event: Event) -> None:
        if event.event_type == EVENT_RECORD or event.data["entity_id"] == ENTITY_ID:
            fired.append(event)

    hass.bus.async_listen(EVENT_RECORD, _async_fired)
    hass.bus.async_listen(EVENT_STATE_CHANGED, _async_fired)

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    line, state_changed = fired
    assert line.event_type == EVENT_RECORD
    new_state = state_changed.data["new_state"]
    assert record_data(new_state)["serial"] == 1
    assert new_state.context.id == line.context.id
