"""Tests for the Yale Access Bluetooth Activity Explore logbook descriptions."""

from collections.abc import Callable
import json
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yalexs_ble_activity_explore.const import DOMAIN, EVENT_RECORD
from custom_components.yalexs_ble_activity_explore.logbook import (
    EVENT_TYPE_LABELS,
    async_describe_events,
)
from homeassistant.core import Event, HomeAssistant

from . import (
    AUGUST_DEADBOLT_JAM,
    AUTO_RELOCK_LOCKED,
    AUTO_RELOCK_SECUREMODE,
    CODE_ADDED_SLOT_5,
    CODE_OPERATION_SLOT_1,
    DOOR_AJAR,
    DOOR_CLOSED,
    DOOR_UNKNOWN,
    NO_DECODER,
    RF_SLOT_8_ERROR,
    async_deliver,
    async_setup_platform,
    built_frame,
    door_opened_at,
    remote_operation,
)


def _describer(hass: HomeAssistant) -> Callable[[Event], dict[str, Any]]:
    """Return the logbook's describer of the record line event."""
    describers: dict[tuple[str, str], Callable[[Event], dict[str, Any]]] = {}
    async_describe_events(
        hass,
        lambda domain, event_type, describe: describers.update(
            {(domain, event_type): describe}
        ),
    )
    return describers[DOMAIN, EVENT_RECORD]


async def test_a_named_record_is_named_by_its_label_and_name(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """A CodeOperation that a namer names Guest is named by its label, then Guest in parentheses."""
    await async_setup_platform(
        hass, "keypad", async_record_name=Mock(return_value="Guest")
    )

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (event,) = record_lines_events
    assert _describer(hass)(event)["name"] == "Code operation (Guest)"


async def test_a_record_with_no_name_is_named_by_its_label(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """A record that no namer names is named by its label alone."""
    await async_deliver(owner_entry, AUTO_RELOCK_LOCKED)

    (event,) = record_lines_events
    assert _describer(hass)(event)["name"] == "Lock operation"


async def test_the_message_is_the_decoded_fields_in_order(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """A CodeOperation's message is its decoded fields as published, in order."""
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (event,) = record_lines_events
    assert _describer(hass)(event)["message"] == (
        "current_lock_state: unlocked, current_door_state: closed, slot: 1, "
        "error: 0, battery_level: 5899, battery_level_percent: 71"
    )


async def test_the_message_of_an_undecoded_record_is_its_raw_bytes(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """A record of a log_type no brand decodes has its raw bytes as its message."""
    await async_deliver(owner_entry, NO_DECODER)

    (event,) = record_lines_events
    assert _describer(hass)(event)["message"] == f"raw: {NO_DECODER.hex()}"


async def test_the_line_of_a_record_with_no_decoded_field_is_its_raw_bytes(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """With the brand august, a WifiInfo's line is named by its label and has its raw bytes as its message."""
    owner_entry.runtime_data.brand = "august"
    frame = built_frame(0x15)

    await async_deliver(owner_entry, frame)

    (event,) = record_lines_events
    line = _describer(hass)(event)
    assert line["name"] == "Wi-Fi info"
    assert line["message"] == f"raw: {frame.hex()}"


@pytest.mark.parametrize(
    ("brand", "raw", "icon"),
    [
        pytest.param("yale", AUTO_RELOCK_LOCKED, "mdi:lock", id="locked"),
        pytest.param(
            "yale", CODE_OPERATION_SLOT_1, "mdi:lock-open-variant", id="unlocked"
        ),
        pytest.param("yale", AUTO_RELOCK_SECUREMODE, "mdi:shield-lock", id="secured"),
        pytest.param(
            "yale", remote_operation(0x0A), "mdi:lock-open-variant", id="unlatched"
        ),
        pytest.param("yale", remote_operation(0x07), "mdi:lock-alert", id="jammed"),
        pytest.param(
            "yale", remote_operation(0x08), "mdi:lock-question", id="other_lock_state"
        ),
        pytest.param("yale", RF_SLOT_8_ERROR, "mdi:key-alert", id="refused_credential"),
        pytest.param(
            "yale", door_opened_at(0x12345678), "mdi:door-open", id="door_opened"
        ),
        pytest.param("yale", DOOR_CLOSED, "mdi:door-closed", id="door_closed"),
        pytest.param("yale", DOOR_AJAR, "mdi:door-open", id="door_ajar"),
        pytest.param("yale", DOOR_UNKNOWN, "mdi:door", id="other_door_state"),
        pytest.param("yale", CODE_ADDED_SLOT_5, "mdi:key-plus", id="code_added"),
        pytest.param("yale", built_frame(0x04), "mdi:dialpad", id="keypad_info"),
        pytest.param("yale", built_frame(0x40), "mdi:restart", id="dialog_reboot"),
        pytest.param("yale", NO_DECODER, "mdi:help-circle-outline", id="no_decoder"),
        pytest.param(
            "yale", built_frame(0x11), "mdi:help-circle-outline", id="accessory_event"
        ),
        pytest.param(
            "august",
            AUGUST_DEADBOLT_JAM,
            "mdi:help-circle-outline",
            id="august_deadbolt_jam",
        ),
    ],
)
async def test_the_line_has_the_icon_yalexs_ble_activity_gives_the_record(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
    brand: str,
    raw: bytes,
    icon: str,
) -> None:
    """A record's line has the icon of its lock state, its credential error, its door state, or its kind, else the unknown record's icon."""
    owner_entry.runtime_data.brand = brand

    await async_deliver(owner_entry, raw)

    (event,) = record_lines_events
    assert _describer(hass)(event)["icon"] == icon


def test_the_labels_are_the_translations_event_type_states() -> None:
    """EVENT_TYPE_LABELS equals the translations' state names of the record entity's event types."""
    translations = json.loads(
        (
            Path(__file__).parents[1]
            / "custom_components"
            / DOMAIN
            / "translations"
            / "en.json"
        ).read_text()
    )

    record = translations["entity"]["event"]["record"]
    assert record["state_attributes"]["event_type"]["state"] == EVENT_TYPE_LABELS
