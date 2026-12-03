"""Tests for the Yale Access Bluetooth Activity Explore integration."""

from datetime import timedelta
import time
from typing import Any
from unittest.mock import Mock

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    async_fire_time_changed_exact,
    mock_integration,
    mock_platform,
)
from yalexs_ble import ExchangeTimes, LogRead

from custom_components.yalexs_ble_activity_explore.const import (
    DOMAIN,
    NAMER_PLATFORM,
    OWNER_DOMAIN,
)
from homeassistant.components.event import ATTR_EVENT_TYPES
from homeassistant.const import ATTR_FRIENDLY_NAME, CONF_ADDRESS
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

ADDRESS = "AA:BB:CC:DD:EE:FF"
TITLE = "Back Door"
FRONT_ADDRESS = "11:22:33:44:55:66"
FRONT_TITLE = "Front Door"

ENTITY_ID = "event.back_door_record"


def with_checksum(frame: str) -> bytes:
    """Return the GetLog reply in frame with byte 3 set so the 18 bytes sum to 0 modulo 256."""
    raw = bytearray.fromhex(frame)
    raw[3] = 0
    raw[3] = -sum(raw) % 256
    return bytes(raw)


# GetLog replies captured from Yale locks.
CODE_OPERATION_SLOT_1 = bytes.fromhex("bb2d001d07fc2fe06a1300470b1701000200")
AUTO_RELOCK_LOCKED = bytes.fromhex("bb2d000e000505007baddd6a2017193f0200")
DOOR_CLOSED = bytes.fromhex("bb2d00a4205daddd6a010000000000000200")
END_OF_LOG = bytes.fromhex("bb2d00de800200009aa176a3a8a176a30200")
# A GetLogError with the dirty bit set, answering a GetLog that raced a record's write.
END_OF_LOG_DIRTY = bytes.fromhex("bb2d00f0800a0000c542dd6ac542dd6a0200")

# A constructed CredentialOperation (0x0E) from a captured one, with the credential
# type PIN at byte 9, slot 3 at bytes 10 and 11, and the lock unlocked at byte 12.
PIN_SLOT_3_UNLOCKED = with_checksum("bb2d00000ef3f7e36a0003001337f2160200")
# PIN_SLOT_3_UNLOCKED with the credential type RF, slot 8, and a credential error.
RF_SLOT_8_ERROR = with_checksum("bb2d00000ef3f7e36a010800f337f2160200")
# A constructed KeypadInfo (0x04) from a captured one, with the own time of
# CODE_OPERATION_SLOT_1.
KEYPAD_INFO_AT_CODE_OPERATION_SLOT_1 = with_checksum(
    "bb2d000004fc2fe06ac30000008000000200"
)
# AUTO_RELOCK_LOCKED with the lock state secure mode at byte 6.
AUTO_RELOCK_SECUREMODE = with_checksum("bb2d000000050c007baddd6a2017193f0200")
# Constructed DoorStateChanged replies (0x20) from a captured one, with the door
# state at byte 9 ajar, and 0x00.
DOOR_AJAR = with_checksum("bb2d00002054addd6a020000000000000200")
DOOR_UNKNOWN = with_checksum("bb2d00002054addd6a000000000000000200")


def door_opened_at(time_stamp: int) -> bytes:
    """Return a constructed DoorStateChanged reply, door opened, with time_stamp at bytes 5 to 8."""
    return with_checksum(
        f"bb2d000020{time_stamp.to_bytes(4, 'little').hex()}030000000000000200"
    )


def remote_operation(lock_state: int) -> bytes:
    """Return a constructed LockOperation reply of DOOR_STATE_CHANGED, key_slot 0, and lock_state."""
    return with_checksum(f"bb2d00000000{lock_state:02x}0093aedd6a1f1719340200")


# Constructed GetLog replies, each with the time stamp 0x12345678 at bytes 5 to 8.
TIME = "1979-09-05T22:51:36+00:00"
CODE_ADDED_SLOT_5 = with_checksum("bb2d0000037856341205123456ffffff0200")


def built_frame(log_type: int) -> bytes:
    """Return a constructed GetLog reply of log_type, zero-filled after the own time 0x12345678."""
    return with_checksum(f"bb2d0000{log_type:02x}78563412" + "00" * 7 + "0200")


# A log type no brand decodes, 0x1A.
NO_DECODER = with_checksum("bb2d00001a78563412010203040506070200")
# A LockDeadboltJam, log_type 0x16 in August's numbering, with the battery level
# 6000 at bytes 9 and 10 and the jam state 1 at byte 11.
AUGUST_DEADBOLT_JAM = with_checksum("bb2d00001678563412701701000000000200")
# A constructed MatterEvent, log_type 0x18 in August's numbering, with the event type
# 1 at byte 9, the fabric index 2 at byte 10, and the fabric vendor id 0xFFF1 at bytes
# 11 and 12.
AUGUST_MATTER_EVENT = with_checksum("bb2d000018785634120102f1ff0000000200")

# A constructed LockOperationBlame, log_type 0x19 in August's numbering: an unlock
# from the keypad with the credential types PIN and RF_ID (0x06) at byte 11 and the
# user slot 3 at bytes 12 and 13.
AUGUST_LOCK_OPERATION_BLAME_PIN_RF_ID = with_checksum(
    "bb2d00001978563412010206030000000200"
)


async def async_setup_owner(
    hass: HomeAssistant, address: str = ADDRESS, title: str = TITLE
) -> MockConfigEntry:
    """Add and load an entry of core's yalexs_ble for one lock."""
    owner = MockConfigEntry(
        domain=OWNER_DOMAIN,
        title=title,
        data={CONF_ADDRESS: address},
        unique_id=address,
    )
    owner.add_to_hass(hass)
    assert await hass.config_entries.async_setup(owner.entry_id)
    return owner


async def async_setup_platform(
    hass: HomeAssistant, domain: str, **functions: Mock
) -> None:
    """Load a stand-in integration whose yalexs_ble_activity platform has functions."""
    for function in functions.values():
        function.__module__ = f"custom_components.{domain}.{NAMER_PLATFORM}"
    mock_integration(hass, MockModule(domain))
    mock_platform(
        hass, f"{domain}.{NAMER_PLATFORM}", Mock(spec_set=list(functions), **functions)
    )
    assert await async_setup_component(hass, domain, {})
    await hass.async_block_till_done()


def times_now(round_trip: float = 0.0) -> ExchangeTimes:
    """Return the times of an exchange whose reply arrives now, round_trip seconds after its request."""
    now = time.time()
    return ExchangeTimes(now - round_trip, now)


async def async_deliver(
    owner: MockConfigEntry,
    raw: bytes,
    *,
    backlog: bool = False,
    round_trip: float = 0.0,
) -> None:
    """Hand a GetLog reply arriving now to the registered reader, as the library's drain does."""
    reader = owner.runtime_data.lock.register_log_record_callback.call_args.args[0]
    await reader(LogRead(raw, backlog, times_now(round_trip)))


async def async_advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float
) -> None:
    """Move the clock on and run the timers that fall due."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed_exact(hass)
    await hass.async_block_till_done()


def record_data(state: State) -> dict[str, Any]:
    """Return the data a record triggered the record entity with: its state's attributes less the entity's own."""
    return {
        key: value
        for key, value in state.attributes.items()
        if key not in (ATTR_EVENT_TYPES, ATTR_FRIENDLY_NAME)
    }


def last_data(states: list[State]) -> dict[str, Any]:
    """Return the data of the last record among the record entity's states."""
    return record_data(states[-1])


def activity_device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    """Return the integration's device of entry."""
    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return device


def store_key(entry: MockConfigEntry) -> str:
    """Return the key of entry's store."""
    return f"{DOMAIN}.{entry.entry_id}"
