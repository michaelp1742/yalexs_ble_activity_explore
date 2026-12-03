"""Tests of the record lines as core's logbook returns them from the recorder."""

from unittest.mock import Mock

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.yalexs_ble_activity_explore.const import DOMAIN, EVENT_RECORD
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from . import (
    ADDRESS,
    CODE_OPERATION_SLOT_1,
    ENTITY_ID,
    activity_device,
    async_deliver,
    async_setup_platform,
)

MESSAGE = (
    "current_lock_state: unlocked, current_door_state: closed, slot: 1, "
    "error: 0, battery_level: 5899, battery_level_percent: 71"
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_db_url: str, auto_enable_custom_integrations: None
) -> None:
    """Prepare the test database before the conftest's fixture creates hass."""


@pytest.mark.usefixtures("recorder_mock")
async def test_the_logbook_of_the_integrations_device_returns_the_line_at_its_time(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """The logbook asked for the integration's device returns a record's line, alone, at its line's time, with its name, message, and icon."""
    # The test environment has no frontend package, which the logbook needs only
    # to register its panel.
    hass.config.components.add("frontend")
    assert await async_setup_component(hass, "logbook", {})
    await hass.async_block_till_done()

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (event,) = record_lines_events
    await async_wait_recording_done(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "logbook/get_events",
            "start_time": "2000-01-01T00:00:00+00:00",
            "device_ids": [activity_device(hass, loaded_entry).id],
        }
    )
    msg = await client.receive_json()

    assert msg["success"]
    assert msg["result"] == [
        {
            "name": "Code operation",
            "message": MESSAGE,
            "domain": DOMAIN,
            "when": event.time_fired_timestamp,
            "icon": "mdi:lock-open-variant",
        }
    ]


@pytest.mark.usefixtures("recorder_mock")
async def test_the_device_pages_logbook_returns_the_line_then_the_entity_changes(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """The logbook asked as the device page asks returns the line, then the entity changes the logbook keeps, each with the line as its context."""
    hass.config.components.add("frontend")
    assert await async_setup_component(hass, "logbook", {})
    await async_setup_platform(
        hass, "namer", async_record_name=Mock(return_value="Guest")
    )
    await hass.async_block_till_done()

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (event,) = record_lines_events
    await async_wait_recording_done(hass)
    device = activity_device(hass, loaded_entry)
    registry = er.async_get(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "logbook/get_events",
            "start_time": "2000-01-01T00:00:00+00:00",
            "device_ids": [device.id],
            "entity_ids": [
                entry.entity_id
                for entry in er.async_entries_for_device(registry, device.id)
            ],
        }
    )
    msg = await client.receive_json()

    def _when(entity_id: str) -> float:
        state = hass.states.get(entity_id)
        assert state is not None
        return state.last_changed_timestamp

    def _sensor(key: str) -> str:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{ADDRESS}_{key}")
        assert entity_id is not None
        return entity_id

    context = {
        "context_event_type": EVENT_RECORD,
        "context_domain": DOMAIN,
        "context_name": "Code operation (Guest)",
        "context_message": MESSAGE,
    }
    assert msg["success"]
    assert msg["result"] == [
        {
            "name": "Code operation (Guest)",
            "message": MESSAGE,
            "domain": DOMAIN,
            "when": event.time_fired_timestamp,
            "icon": "mdi:lock-open-variant",
        },
        {
            "entity_id": ENTITY_ID,
            "state": hass.states.get(ENTITY_ID).state,
            "attributes": {"event_type": "code_operation"},
            "when": _when(ENTITY_ID),
            **context,
        },
        *(
            {
                "entity_id": _sensor(key),
                "state": state,
                "when": _when(_sensor(key)),
                **context,
            }
            for key, state in (
                ("lock_state", "unlocked"),
                ("door_state", "closed"),
                ("user", "Guest"),
            )
        ),
    ]
