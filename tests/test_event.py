"""Tests for the Yale Access Bluetooth Activity Explore record entity."""

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator
from yalexs_ble_activity_log import (
    AccessoryEvent,
    AllCodesDeleted,
    BatteryInfo,
    BCMTest,
    Brand,
    BulkOperation,
    CodeAdded,
    CodeAddedv2,
    CodeDeleted,
    CodeDeletedv2,
    CodeOperation,
    CredentialAdded,
    CredentialDeleted,
    CredentialOperation,
    DialogReboot,
    DoorStateChanged,
    DPSInfo,
    FactoryReset,
    HomekeyOperation,
    InvalidCredentialEntry,
    KeypadClose,
    KeypadInfo,
    KeypadOpen,
    KeypadWrongCode,
    LocalEventNotification,
    LockDeadboltJam,
    LockOperatingMode,
    LockOperation,
    LockOperationBlame,
    LogRecord,
    MatterEvent,
    MatterMessage,
    OutOfScheduleCredential,
    ProductMessage,
    Tamper,
    WifiInfo,
    parse_log_event_packet,
)

from custom_components.yalexs_ble_activity_explore.activity import EVENT_TYPES
from custom_components.yalexs_ble_activity_explore.const import DOMAIN, NAMER_PLATFORM
from homeassistant.components.config import device_registry as config_device_registry
from homeassistant.components.event import ATTR_EVENT_TYPE, ATTR_EVENT_TYPES
from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.integration_platform import DATA_INTEGRATION_PLATFORMS

from . import (
    ADDRESS,
    AUGUST_DEADBOLT_JAM,
    AUGUST_LOCK_OPERATION_BLAME_PIN_RF_ID,
    AUGUST_MATTER_EVENT,
    CODE_ADDED_SLOT_5,
    CODE_OPERATION_SLOT_1,
    END_OF_LOG,
    END_OF_LOG_DIRTY,
    ENTITY_ID,
    NO_DECODER,
    TIME,
    TITLE,
    activity_device,
    async_deliver,
    async_setup_platform,
    built_frame,
    last_data,
    remote_operation,
)

# The attributes of CODE_OPERATION_SLOT_1 that attributes_for gives.
CODE_OPERATION_SLOT_1_ATTRIBUTES = {
    "backlog": False,
    "timestamp": "2026-10-27T05:00:44+00:00",
    "log_type": 7,
    "current_lock_state": "unlocked",
    "current_door_state": "closed",
    "slot": 1,
    "error": 0,
    "battery_level": 5899,
    "battery_level_percent": 71,
}

# Each record class with its event type, its label, and the brand and log_type of
# a built frame that decodes to it.
RECORD_CLASSES: list[tuple[type[LogRecord], str, str, str, int]] = [
    (LockOperation, "lock_operation", "Lock operation", "yale", 0x00),
    (KeypadOpen, "keypad_open", "Keypad open", "yale", 0x01),
    (KeypadWrongCode, "keypad_wrong_code", "Keypad wrong code", "yale", 0x02),
    (KeypadClose, "keypad_close", "Keypad close", "yale", 0x08),
    (CodeAdded, "code_added", "Code added", "yale", 0x03),
    (KeypadInfo, "keypad_info", "Keypad info", "yale", 0x04),
    (CodeDeleted, "code_deleted", "Code deleted", "yale", 0x05),
    (AllCodesDeleted, "all_codes_deleted", "All codes deleted", "yale", 0x06),
    (FactoryReset, "factory_reset", "Factory reset", "yale", 0x09),
    (CodeOperation, "code_operation", "Code operation", "yale", 0x07),
    (CodeAddedv2, "code_added_v2", "Code added v2", "yale", 0x0A),
    (CodeDeletedv2, "code_deleted_v2", "Code deleted v2", "yale", 0x0B),
    (CredentialAdded, "credential_added", "Credential added", "yale", 0x0C),
    (CredentialDeleted, "credential_deleted", "Credential deleted", "yale", 0x0D),
    (
        CredentialOperation,
        "credential_operation",
        "Credential operation",
        "yale",
        0x0E,
    ),
    (Tamper, "tamper", "Tamper", "yale", 0x0F),
    (BCMTest, "bcm_test", "BCM test", "yale", 0x10),
    (AccessoryEvent, "accessory_event", "Accessory event", "yale", 0x11),
    (HomekeyOperation, "homekey_operation", "Homekey operation", "yale", 0x12),
    (DPSInfo, "dps_info", "DPS info", "yale", 0x13),
    (BatteryInfo, "battery_info", "Battery info", "yale", 0x15),
    (
        LocalEventNotification,
        "local_event_notification",
        "Local event notification",
        "yale",
        0x16,
    ),
    (ProductMessage, "product_message", "Product message", "yale", 0x17),
    (MatterMessage, "matter_message", "Matter message", "yale", 0x18),
    (DoorStateChanged, "door_state_changed", "Door state changed", "yale", 0x20),
    (DialogReboot, "dialog_reboot", "Dialog reboot", "yale", 0x40),
    (
        LockOperatingMode,
        "lock_operating_mode",
        "Lock operating mode",
        "august",
        0x14,
    ),
    (WifiInfo, "wifi_info", "Wi-Fi info", "august", 0x15),
    (LockDeadboltJam, "lock_deadbolt_jam", "Lock deadbolt jam", "august", 0x16),
    (
        InvalidCredentialEntry,
        "invalid_credential_entry",
        "Invalid credential entry",
        "august",
        0x17,
    ),
    (MatterEvent, "matter_event", "Matter event", "august", 0x18),
    (
        LockOperationBlame,
        "lock_operation_blame",
        "Lock operation blame",
        "august",
        0x19,
    ),
    (
        OutOfScheduleCredential,
        "out_of_schedule_credential",
        "Out of schedule credential",
        "august",
        0x1D,
    ),
    (BulkOperation, "bulk_operation", "Bulk operation", "august", 0x1E),
]


def _collected_platforms(hass: HomeAssistant) -> list[str]:
    """Return the integration platform names Home Assistant collects."""
    return [
        platform.platform_name
        for platform in hass.data.get(DATA_INTEGRATION_PLATFORMS, [])
    ]


@pytest.mark.parametrize(
    ("record_class", "event_type", "brand", "log_type"),
    [
        pytest.param(record_class, event_type, brand, log_type, id=event_type)
        for record_class, event_type, _, brand, log_type in RECORD_CLASSES
    ],
)
@pytest.mark.usefixtures("loaded_entry")
async def test_each_record_class_triggers_its_event_type(
    owner_entry: MockConfigEntry,
    record_states: list[State],
    record_class: type[LogRecord],
    event_type: str,
    brand: str,
    log_type: int,
) -> None:
    """A record of each class in the table triggers the record entity with the class's event type."""
    raw = built_frame(log_type)
    assert type(parse_log_event_packet(raw, Brand(brand))) is record_class
    owner_entry.runtime_data.brand = brand

    await async_deliver(owner_entry, raw)

    assert last_data(record_states)[ATTR_EVENT_TYPE] == event_type


@pytest.mark.usefixtures("loaded_entry")
async def test_a_record_with_no_decoder_triggers_unknown_record_with_its_bytes(
    owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """A record of a log_type no brand decodes triggers unknown_record with its raw bytes."""
    await async_deliver(owner_entry, NO_DECODER)

    assert last_data(record_states) == {
        "backlog": False,
        "log_type": 0x1A,
        "raw": NO_DECODER.hex(),
        "name": None,
        "serial": 1,
        ATTR_EVENT_TYPE: "unknown_record",
    }


class _LaterCodeAdded(CodeAdded):
    """Stand in for a subclass of CodeAdded that a later version of the library adds."""


@pytest.mark.usefixtures("loaded_entry")
async def test_a_subclass_of_a_record_class_triggers_unknown_record_with_its_fields_and_bytes(
    owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """A record of a subclass of a record class triggers unknown_record with its decoded fields and its raw bytes."""
    with patch(
        "custom_components.yalexs_ble_activity_explore.reader.parse_log_event_packet",
        side_effect=lambda raw, brand: _LaterCodeAdded.decode(raw),
    ):
        await async_deliver(owner_entry, CODE_ADDED_SLOT_5)

    assert last_data(record_states) == {
        "backlog": False,
        "log_type": 0x03,
        "timestamp": TIME,
        "slot": 5,
        "code": "123456FFFFFFFFFF",
        "raw": CODE_ADDED_SLOT_5.hex(),
        "name": None,
        "serial": 1,
        ATTR_EVENT_TYPE: "unknown_record",
    }


@pytest.mark.usefixtures("loaded_entry")
async def test_a_code_operation_sets_the_entity_attributes(
    hass: HomeAssistant, owner_entry: MockConfigEntry
) -> None:
    """A CodeOperation sets the entity's attributes to its record attributes, name None, the first serial, its event type, the event types, and the friendly name, with no source and no raw bytes."""
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    assert hass.states.get(ENTITY_ID).attributes == {
        **CODE_OPERATION_SLOT_1_ATTRIBUTES,
        "name": None,
        "serial": 1,
        ATTR_EVENT_TYPE: "code_operation",
        ATTR_EVENT_TYPES: list(EVENT_TYPES),
        ATTR_FRIENDLY_NAME: f"{TITLE} Record",
    }


@pytest.mark.parametrize("raw", [END_OF_LOG, END_OF_LOG_DIRTY])
@pytest.mark.usefixtures("loaded_entry")
async def test_a_get_log_error_triggers_nothing_and_takes_no_serial(
    owner_entry: MockConfigEntry, record_states: list[State], raw: bytes
) -> None:
    """A GetLogError, with its dirty bit clear or set, triggers nothing and takes no serial."""
    await async_deliver(owner_entry, raw)

    assert record_states == []
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)
    assert [state.attributes["serial"] for state in record_states] == [1]


@pytest.mark.usefixtures("loaded_entry")
async def test_the_namers_are_collected_under_the_yalexs_ble_activity_platform_name(
    hass: HomeAssistant,
) -> None:
    """The namers are collected once under the platform name yalexs_ble_activity, and never under this integration's domain."""
    assert _collected_platforms(hass).count(NAMER_PLATFORM) == 1
    assert DOMAIN not in _collected_platforms(hass)


@pytest.mark.usefixtures("loaded_entry")
async def test_a_namers_name_reaches_the_record(
    hass: HomeAssistant, owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """The name a namer gives the record is the record's name."""
    namer = Mock(return_value="Michael")
    await async_setup_platform(hass, "keypad", async_record_name=namer)

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    assert last_data(record_states)["name"] == "Michael"
    namer.assert_called_once_with(
        hass, ADDRESS, parse_log_event_packet(CODE_OPERATION_SLOT_1, Brand.YALE)
    )


@pytest.mark.usefixtures("loaded_entry")
async def test_every_namer_is_asked_in_order_and_the_first_name_not_none_is_the_name(
    hass: HomeAssistant, owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """Every namer is asked in the order collected, and the first name that is not None is the record's name."""
    first = Mock(return_value=None)
    second = Mock(return_value="Guest")
    await async_setup_platform(hass, "first", async_record_name=first)
    await async_setup_platform(hass, "second", async_record_name=second)

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    assert last_data(record_states)["name"] == "Guest"

    first.return_value = "Michael"
    second.reset_mock()
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    assert last_data(record_states)["name"] == "Michael"
    second.assert_called_once_with(
        hass, ADDRESS, parse_log_event_packet(CODE_OPERATION_SLOT_1, Brand.YALE)
    )


@pytest.mark.usefixtures("loaded_entry")
async def test_a_namer_that_raises_is_logged_and_passed_over(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
    owner_entry: MockConfigEntry,
    record_states: list[State],
) -> None:
    """A namer that raises is logged with its module, and the next namer names the record."""
    raising = Mock(side_effect=RuntimeError("broken"))
    second = Mock(return_value="Guest")
    await async_setup_platform(hass, "raising", async_record_name=raising)
    await async_setup_platform(hass, "second", async_record_name=second)

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    assert last_data(record_states)["name"] == "Guest"
    (record,) = [
        record
        for record in caplog.records
        if record.name.startswith(f"custom_components.{DOMAIN}")
    ]
    assert record.levelno == logging.ERROR
    assert "async_record_name" in record.getMessage()
    assert f"custom_components.raising.{NAMER_PLATFORM}" in record.getMessage()
    assert record.exc_info[0] is RuntimeError
    second.assert_called_once_with(
        hass, ADDRESS, parse_log_event_packet(CODE_OPERATION_SLOT_1, Brand.YALE)
    )


@pytest.mark.usefixtures("loaded_entry")
async def test_a_platform_without_the_function_warns_and_names_nothing(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
    owner_entry: MockConfigEntry,
    record_states: list[State],
) -> None:
    """A platform module without async_record_name is logged at warning, and the record has name None."""
    await async_setup_platform(hass, "broken")

    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)

    (record,) = [
        record
        for record in caplog.records
        if record.name.startswith(f"custom_components.{DOMAIN}")
    ]
    assert record.levelno == logging.WARNING
    assert "broken" in record.getMessage()
    assert NAMER_PLATFORM in record.getMessage()
    assert "async_record_name" in record.getMessage()
    assert last_data(record_states)["name"] is None


@pytest.mark.usefixtures("loaded_entry")
async def test_the_brand_august_decodes_a_lock_deadbolt_jam(
    owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """With the brand august, log_type 0x16 decodes as a LockDeadboltJam and triggers lock_deadbolt_jam with its decoded fields."""
    owner_entry.runtime_data.brand = "august"

    await async_deliver(owner_entry, AUGUST_DEADBOLT_JAM)

    assert last_data(record_states) == {
        "backlog": False,
        "log_type": 0x16,
        "timestamp": TIME,
        "battery_level": 6000,
        "jam_state": "occurs_during_unlocking",
        "name": None,
        "serial": 1,
        ATTR_EVENT_TYPE: "lock_deadbolt_jam",
    }


@pytest.mark.usefixtures("loaded_entry")
async def test_a_matter_events_event_type_is_published_as_record_event_type(
    owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """With the brand august, a MatterEvent's event_type field is published as record_event_type beside its other decoded fields."""
    owner_entry.runtime_data.brand = "august"

    await async_deliver(owner_entry, AUGUST_MATTER_EVENT)

    assert last_data(record_states) == {
        "backlog": False,
        "log_type": 0x18,
        "timestamp": TIME,
        "record_event_type": "fabric_added",
        "fabric_index": 2,
        "fabric_vendor_id": 0xFFF1,
        "registration_status": None,
        "name": None,
        "serial": 1,
        ATTR_EVENT_TYPE: "matter_event",
    }


@pytest.mark.usefixtures("loaded_entry")
async def test_a_record_with_no_decoded_field_has_its_bytes_as_raw(
    owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """With the brand august, a WifiInfo, which has no decoded field, triggers wifi_info with its raw bytes."""
    owner_entry.runtime_data.brand = "august"
    frame = built_frame(0x15)

    await async_deliver(owner_entry, frame)

    data = last_data(record_states)
    assert data[ATTR_EVENT_TYPE] == "wifi_info"
    assert data["raw"] == frame.hex()


async def test_a_combination_of_credential_type_flags_is_published_as_its_number(
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_states: list[State],
) -> None:
    """With the brand august, a LockOperationBlame whose credential types are PIN and RF_ID publishes them as their number."""
    owner_entry.runtime_data.brand = "august"

    await async_deliver(owner_entry, AUGUST_LOCK_OPERATION_BLAME_PIN_RF_ID)

    assert last_data(record_states)["op_lock_cred_types"] == 6


async def test_a_record_decodes_in_yales_numbering_when_cores_entry_has_no_brand(
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_states: list[State],
) -> None:
    """With no brand in the runtime data of core's entry, log_type 0x15 decodes in Yale's numbering, as a BatteryInfo."""
    owner_entry.runtime_data = SimpleNamespace(lock=owner_entry.runtime_data.lock)

    await async_deliver(owner_entry, built_frame(0x15))

    assert last_data(record_states)["event_type"] == "battery_info"


@pytest.mark.usefixtures("loaded_entry")
async def test_a_lock_state_with_no_name_is_published_as_unknown_08(
    owner_entry: MockConfigEntry, record_states: list[State]
) -> None:
    """A LockOperation whose lock state 0x08 has no name publishes it as unknown_08."""
    await async_deliver(owner_entry, remote_operation(0x08))

    data = last_data(record_states)
    assert data[ATTR_EVENT_TYPE] == "lock_operation"
    assert data["current_lock_state"] == "unknown_08"


async def test_the_entity_is_enabled_on_a_device_linked_to_cores(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    owner_entry: MockConfigEntry,
    config_entry: MockConfigEntry,
) -> None:
    """A new entry's record entity is enabled, on the integration's device, created at setup with the PushLock's address and the entry's title."""
    lock = owner_entry.runtime_data.lock
    # A lower-case lock.address fails the test if the device connection takes
    # the entry's address, which core's device connection does not use.
    lock.address = ADDRESS.lower()
    core_device = device_registry.async_get_or_create(
        config_entry_id=owner_entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, lock.address)},
        identifiers={("yalexs_ble", "serial")},
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity = entity_registry.async_get(ENTITY_ID)
    assert entity.unique_id == f"{ADDRESS}_record"
    assert entity.disabled_by is None
    assert hass.states.get(ENTITY_ID) is not None
    device = activity_device(hass, config_entry)
    assert entity.device_id == device.id
    assert device.connections == {(dr.CONNECTION_BLUETOOTH, lock.address)}
    assert device.name == TITLE
    config_device_registry.async_setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "config/device_registry/list_linked_devices",
            "device_id": core_device.id,
        }
    )
    msg = await client.receive_json()
    assert msg["result"]["linked_devices"] == [device.id]


def test_the_translations_label_exactly_the_event_types() -> None:
    """The translations name the entity Record and label each event type with its label in the table, and no other type."""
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
    assert record["name"] == "Record"
    labels = record["state_attributes"]["event_type"]["state"]
    assert labels == {
        **{event_type: label for _, event_type, label, _, _ in RECORD_CLASSES},
        "unknown_record": "Unknown record",
    }
    assert labels.keys() == set(EVENT_TYPES)
    assert record["state_attributes"].keys() == {"event_type"}


def test_event_types_list_each_type_once() -> None:
    """EVENT_TYPES lists each table row's event type once, in the table's order, then unknown_record."""
    assert list(EVENT_TYPES) == [
        *(event_type for _, event_type, _, _, _ in RECORD_CLASSES),
        "unknown_record",
    ]
    assert len(set(EVENT_TYPES)) == len(EVENT_TYPES)
