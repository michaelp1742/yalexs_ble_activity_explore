"""Tests of the state field sensors."""

from enum import Enum
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache_with_extra_data,
)
from yalexs_ble_activity_log import DoorStatus, JamState, LockStatus, OperatingMode

from custom_components.yalexs_ble_activity_explore.const import DOMAIN, EVENT_RECORD
from custom_components.yalexs_ble_activity_explore.sensor import SENSORS, _enum_state
from homeassistant.components.sensor import ATTR_OPTIONS
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er

from . import (
    ADDRESS,
    ENTITY_ID,
    RF_SLOT_8_ERROR,
    activity_device,
    async_deliver,
    async_setup_platform,
    with_checksum,
)

TIME = "78563412"
PIN_SLOT_3 = "000300"


def _frame(log_type: int, fields: str) -> bytes:
    """Return a constructed GetLog reply of log_type with the time 0x12345678 at bytes 5 to 8 and fields at bytes 9 to 15."""
    return with_checksum(f"bb2d0000{log_type:02x}{TIME}{fields}0200")


def _lock_operation(lock_state: int) -> bytes:
    """Return a LockOperation with lock_state at byte 6, 5899 mV, 25 degrees and 71 percent."""
    # A LockOperation holds its time at bytes 8 to 11, after the lock state at byte 6.
    return with_checksum(f"bb2d00000000{lock_state:02x}00{TIME}0b1719470200")


LOCK_OPERATION = _lock_operation(0x03)
# Unlocked and closed at byte 9, 71 percent at byte 11, 5899 mV at bytes 12 and 13.
CODE_OPERATION = _frame(0x07, "130047" + "0b17" + "0100")
# Unlocked and closed at byte 12, 55 percent at byte 13, 5874 mV at bytes 14 and 15.
CREDENTIAL_ADDED = _frame(0x0C, PIN_SLOT_3 + "1337f216")
CREDENTIAL_DELETED = _frame(0x0D, PIN_SLOT_3 + "1337f216")
CREDENTIAL_OPERATION = _frame(0x0E, PIN_SLOT_3 + "1337f216")
# Locked at byte 9, 58 decivolt at byte 11.
HOMEKEY_OPERATION = _frame(0x12, "05003a00000000")
# 64 percent at byte 9.
DPS_INFO = _frame(0x13, "40000000000000")
# 195 at byte 9.
KEYPAD_INFO = _frame(0x04, "c3000000000000")
# Ajar at byte 9.
DOOR_STATE_CHANGED = _frame(0x20, "02000000000000")
# Locked and opened at byte 9.
DIALOG_REBOOT = _frame(0x40, "35000000000000")
# Privacy at byte 9, in August's numbering.
LOCK_OPERATING_MODE = _frame(0x14, "02000000000000")
# 6000 at bytes 9 and 10, jammed while unlocking at byte 11, in August's numbering.
LOCK_DEADBOLT_JAM = _frame(0x16, "70170100000000")

ENUMS: dict[str, type[Enum]] = {
    "lock_state": LockStatus,
    "door_state": DoorStatus,
    "operating_mode": OperatingMode,
    "jam_state": JamState,
}


def _entity_id(hass: HomeAssistant, key: str) -> str:
    """Return the entity id of the sensor of key."""
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{ADDRESS}_{key}"
    )
    assert entity_id is not None
    return entity_id


def _state(hass: HomeAssistant, key: str) -> str:
    """Return the state of the sensor of key."""
    state = hass.states.get(_entity_id(hass, key))
    assert state is not None
    return state.state


@pytest.mark.usefixtures("loaded_entry")
@pytest.mark.parametrize(
    ("frame", "brand", "key", "expected"),
    [
        (LOCK_OPERATION, "yale", "lock_state", "unlocked"),
        (CODE_OPERATION, "yale", "lock_state", "unlocked"),
        (CREDENTIAL_OPERATION, "yale", "lock_state", "unlocked"),
        (CREDENTIAL_ADDED, "yale", "lock_state", "unlocked"),
        (CREDENTIAL_DELETED, "yale", "lock_state", "unlocked"),
        (HOMEKEY_OPERATION, "yale", "lock_state", "locked"),
        (DIALOG_REBOOT, "yale", "lock_state", "locked"),
        (CODE_OPERATION, "yale", "door_state", "closed"),
        (CREDENTIAL_ADDED, "yale", "door_state", "closed"),
        (CREDENTIAL_DELETED, "yale", "door_state", "closed"),
        (CREDENTIAL_OPERATION, "yale", "door_state", "closed"),
        (DOOR_STATE_CHANGED, "yale", "door_state", "ajar"),
        (DIALOG_REBOOT, "yale", "door_state", "opened"),
        (LOCK_OPERATION, "yale", "battery_voltage", "5.899"),
        (CODE_OPERATION, "yale", "battery_voltage", "5.899"),
        (CREDENTIAL_OPERATION, "yale", "battery_voltage", "5.874"),
        (CREDENTIAL_ADDED, "yale", "battery_voltage", "5.874"),
        (CREDENTIAL_DELETED, "yale", "battery_voltage", "5.874"),
        (HOMEKEY_OPERATION, "yale", "battery_voltage", "5.8"),
        (LOCK_OPERATION, "yale", "battery_percent", "71"),
        (CODE_OPERATION, "yale", "battery_percent", "71"),
        (CREDENTIAL_ADDED, "yale", "battery_percent", "55"),
        (CREDENTIAL_DELETED, "yale", "battery_percent", "55"),
        (CREDENTIAL_OPERATION, "yale", "battery_percent", "55"),
        (DPS_INFO, "yale", "battery_percent", "64"),
        (LOCK_OPERATION, "yale", "lock_temperature", "25"),
        (KEYPAD_INFO, "yale", "keypad_battery", "195"),
        (LOCK_OPERATING_MODE, "august", "operating_mode", "privacy"),
        (LOCK_DEADBOLT_JAM, "august", "jam_state", "occurs_during_unlocking"),
        (CODE_OPERATION, "yale", "user", "Guest"),
        (KEYPAD_INFO, "yale", "user", "Guest"),
        (LOCK_DEADBOLT_JAM, "august", "user", "Guest"),
    ],
)
async def test_each_record_class_writes_its_sensor(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    frame: bytes,
    brand: str,
    key: str,
    expected: str,
) -> None:
    """A record of each class that holds the field writes the field's sensor."""
    owner_entry.runtime_data.brand = brand
    await async_setup_platform(
        hass, "namer", async_record_name=Mock(return_value="Guest")
    )
    assert _state(hass, key) == STATE_UNKNOWN

    await async_deliver(owner_entry, frame)

    assert _state(hass, key) == expected


@pytest.mark.usefixtures("loaded_entry")
@pytest.mark.parametrize(
    ("first", "second", "key", "expected"),
    [
        (CODE_OPERATION, DOOR_STATE_CHANGED, "lock_state", "unlocked"),
        (CODE_OPERATION, RF_SLOT_8_ERROR, "lock_state", "unlocked"),
        (CODE_OPERATION, RF_SLOT_8_ERROR, "door_state", "closed"),
        (CODE_OPERATION, KEYPAD_INFO, "battery_voltage", "5.899"),
    ],
)
async def test_a_record_without_the_field_leaves_the_sensor_unchanged(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    first: bytes,
    second: bytes,
    key: str,
    expected: str,
) -> None:
    """A record that does not hold the field, or holds None in it, leaves the field's sensor unchanged."""
    await async_deliver(owner_entry, first)
    await async_deliver(owner_entry, second)

    assert _state(hass, key) == expected


@pytest.mark.usefixtures("loaded_entry")
async def test_a_record_with_no_name_leaves_the_user_unchanged(
    hass: HomeAssistant, owner_entry: MockConfigEntry
) -> None:
    """A record that no namer names leaves the user sensor unchanged."""
    namer = Mock(return_value="Guest")
    await async_setup_platform(hass, "namer", async_record_name=namer)
    await async_deliver(owner_entry, CODE_OPERATION)

    namer.return_value = None
    await async_deliver(owner_entry, CODE_OPERATION)

    assert _state(hass, "user") == "Guest"


@pytest.mark.usefixtures("loaded_entry")
@pytest.mark.parametrize("key", list(ENUMS))
async def test_the_enum_options_hold_every_byte_value(
    hass: HomeAssistant, key: str
) -> None:
    """The options hold one state for each of the 256 byte values, and neither of core's unknown and unavailable."""
    state = hass.states.get(_entity_id(hass, key))
    assert state is not None
    options = state.attributes[ATTR_OPTIONS]

    assert len(set(options)) == 256
    # Only LockStatus and DoorStatus name a member UNKNOWN, at 0x00.
    assert ("unknown_00" in options) == (key in ("lock_state", "door_state"))
    assert "unknown" not in options
    assert "unavailable" not in options


@pytest.mark.usefixtures("loaded_entry")
@pytest.mark.parametrize(
    ("lock_state", "expected"), [(0x08, "unknown_08"), (0x00, "unknown_00")]
)
async def test_a_lock_state_with_no_name_or_named_unknown_takes_its_number(
    hass: HomeAssistant, owner_entry: MockConfigEntry, lock_state: int, expected: str
) -> None:
    """A lock state with no member, and the member named unknown, are written with the value."""
    await async_deliver(owner_entry, _lock_operation(lock_state))

    assert _state(hass, "lock_state") == expected


def _capture_in_order(hass: HomeAssistant) -> list[Event]:
    """Return the record lines and the state changes of records fired from now on, in order."""
    events: list[Event] = []

    @callback
    def _async_capture(event: Event) -> None:
        events.append(event)

    hass.bus.async_listen(EVENT_RECORD, _async_capture)
    hass.bus.async_listen(EVENT_STATE_CHANGED, _async_capture)
    return events


@pytest.mark.usefixtures("loaded_entry")
async def test_the_line_comes_first_and_shares_its_context(
    hass: HomeAssistant, owner_entry: MockConfigEntry
) -> None:
    """For one record, the line fires first, and the record entity and each written sensor take the line's context."""
    await async_setup_platform(
        hass, "namer", async_record_name=Mock(return_value="Guest")
    )
    events = _capture_in_order(hass)

    await async_deliver(owner_entry, CODE_OPERATION)

    assert events[0].event_type == EVENT_RECORD
    changed = {event.data["entity_id"] for event in events[1:]}
    assert changed == {
        ENTITY_ID,
        *(
            _entity_id(hass, key)
            for key in (
                "lock_state",
                "door_state",
                "battery_voltage",
                "battery_percent",
                "user",
            )
        ),
    }
    assert {event.context.id for event in events} == {events[0].context.id}


@pytest.mark.usefixtures("loaded_entry")
@pytest.mark.parametrize("record_lines", [False])
async def test_with_record_lines_off_the_entities_are_still_written(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    record_lines_events: list[Event],
    record_states: list[State],
) -> None:
    """With record_lines off no line fires, and the record entity and the sensors are written."""
    await async_deliver(owner_entry, CODE_OPERATION)

    assert record_lines_events == []
    assert len(record_states) == 1
    assert _state(hass, "lock_state") == "unlocked"
    assert _state(hass, "battery_percent") == "71"


async def test_a_sensor_restores_its_last_value(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    config_entry: MockConfigEntry,
) -> None:
    """A sensor takes its last value back across a restart."""
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State("sensor.back_door_lock_state", "locked"),
                {"native_value": "locked", "native_unit_of_measurement": None},
            )
        ],
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert _entity_id(hass, "lock_state") == "sensor.back_door_lock_state"
    assert _state(hass, "lock_state") == "locked"


async def test_each_sensor_is_on_the_integrations_device(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """Each sensor has the unique id of its key and sits on the integration's device."""
    registry = er.async_get(hass)
    device = activity_device(hass, loaded_entry)

    for description in SENSORS:
        entry = registry.async_get(_entity_id(hass, description.key))
        assert entry is not None
        assert entry.unique_id == f"{ADDRESS}_{description.key}"
        assert entry.device_id == device.id


async def test_only_the_battery_voltage_has_a_display_precision(
    hass: HomeAssistant, loaded_entry: MockConfigEntry
) -> None:
    """The battery voltage shows three decimal places, and no other sensor has a display precision."""
    registry = er.async_get(hass)

    for description in SENSORS:
        entry = registry.async_get(_entity_id(hass, description.key))
        assert entry is not None
        assert entry.options.get("sensor", {}).get("suggested_display_precision") == (
            3 if description.key == "battery_voltage" else None
        )


def test_the_translations_name_each_sensor_and_each_enum_member() -> None:
    """Each key has a name, and each enum sensor's states are its enumeration's members in state form."""
    sensors = json.loads(
        (
            Path(__file__).parents[1]
            / "custom_components"
            / DOMAIN
            / "translations"
            / "en.json"
        ).read_text()
    )["entity"]["sensor"]

    assert {description.key for description in SENSORS} == set(sensors)
    assert all(sensors[key]["name"] for key in sensors)
    for key, enum_class in ENUMS.items():
        assert set(sensors[key]["state"]) == {
            _enum_state(member) for member in enum_class
        }
