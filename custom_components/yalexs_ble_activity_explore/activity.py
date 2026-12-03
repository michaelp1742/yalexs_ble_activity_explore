"""The event type, the attributes, and the name of an activity log record."""

from collections.abc import Callable
from dataclasses import fields
from enum import Enum, Flag
import logging
from types import ModuleType
from typing import Any

from yalexs_ble_activity_log import (
    AccessoryEvent,
    AllCodesDeleted,
    BatteryInfo,
    BCMTest,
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
)

from homeassistant.components.event import ATTR_EVENT_TYPE
from homeassistant.const import ATTR_DEVICE_ID, ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.integration_platform import (
    async_process_integration_platforms,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import (
    ATTR_BACKLOG,
    ATTR_ICON,
    ATTR_LOG_TYPE,
    ATTR_NAME,
    ATTR_SERIAL,
    ATTR_TIMESTAMP,
    DOMAIN,
    NAMER_PLATFORM,
)

_LOGGER = logging.getLogger(__name__)

type RecordNamer = Callable[[HomeAssistant, str, LogRecord], str | None]

DATA_NAMERS: HassKey[list[RecordNamer]] = HassKey(f"{DOMAIN}_namers")

EVENT_TYPE_UNKNOWN_RECORD = "unknown_record"

RECORD_EVENT_TYPES: dict[type[LogRecord], str] = {
    LockOperation: "lock_operation",
    KeypadOpen: "keypad_open",
    KeypadWrongCode: "keypad_wrong_code",
    KeypadClose: "keypad_close",
    CodeAdded: "code_added",
    KeypadInfo: "keypad_info",
    CodeDeleted: "code_deleted",
    AllCodesDeleted: "all_codes_deleted",
    FactoryReset: "factory_reset",
    CodeOperation: "code_operation",
    CodeAddedv2: "code_added_v2",
    CodeDeletedv2: "code_deleted_v2",
    CredentialAdded: "credential_added",
    CredentialDeleted: "credential_deleted",
    CredentialOperation: "credential_operation",
    Tamper: "tamper",
    BCMTest: "bcm_test",
    AccessoryEvent: "accessory_event",
    HomekeyOperation: "homekey_operation",
    DPSInfo: "dps_info",
    BatteryInfo: "battery_info",
    LocalEventNotification: "local_event_notification",
    ProductMessage: "product_message",
    MatterMessage: "matter_message",
    DoorStateChanged: "door_state_changed",
    DialogReboot: "dialog_reboot",
    LockOperatingMode: "lock_operating_mode",
    WifiInfo: "wifi_info",
    LockDeadboltJam: "lock_deadbolt_jam",
    InvalidCredentialEntry: "invalid_credential_entry",
    MatterEvent: "matter_event",
    LockOperationBlame: "lock_operation_blame",
    OutOfScheduleCredential: "out_of_schedule_credential",
    BulkOperation: "bulk_operation",
}

EVENT_TYPES = (*RECORD_EVENT_TYPES.values(), EVENT_TYPE_UNKNOWN_RECORD)


def event_type_for(record: LogRecord) -> str:
    """Return the event type of the record's exact class, else unknown_record."""
    return RECORD_EVENT_TYPES.get(type(record), EVENT_TYPE_UNKNOWN_RECORD)


# A record field with one of these names is published as record_<name>, so that the
# event has the field's value and an attribute of that name is always its own.
_EVENT_ATTRIBUTES = {
    ATTR_BACKLOG,
    ATTR_LOG_TYPE,
    ATTR_TIMESTAMP,
    ATTR_SERIAL,
    ATTR_EVENT_TYPE,
    ATTR_NAME,
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    ATTR_ICON,
}


def _named(value: Enum) -> bool:
    """Return whether value is a member its enum defines; a member the enum makes for a value it does not define is not in __members__."""
    return value.name in type(value).__members__


def _attribute_value(value: Any) -> Any:
    """Return a decoded field as an attribute value: a member's name in lower case, or a combination of flags as its number."""
    match value:
        case Flag() if not _named(value):
            return value.value
        case Enum():
            return value.name.lower()
        case tuple():
            return list(value)
    return value


def attributes_for(record: LogRecord, backlog: bool) -> dict[str, Any]:
    """Return the event attributes of a record: backlog, its log type, its lock time, and its decoded fields."""
    attributes: dict[str, Any] = {
        ATTR_BACKLOG: backlog,
        ATTR_LOG_TYPE: record.log_type,
    }
    for field in fields(record):
        value = getattr(record, field.name)
        if field.name == "time_stamp":
            attributes[ATTR_TIMESTAMP] = dt_util.utc_from_timestamp(value).isoformat()
        elif field.name != "raw":
            name = (
                f"record_{field.name}"
                if field.name in _EVENT_ATTRIBUTES
                else field.name
            )
            attributes[name] = _attribute_value(value)
    return attributes


@callback
def _async_process_platform(
    hass: HomeAssistant, domain: str, platform: ModuleType
) -> None:
    """Collect the async_record_name of an integration's yalexs_ble_activity platform."""
    if (namer := getattr(platform, "async_record_name", None)) is None:
        _LOGGER.warning(
            "The %s platform of %s has no async_record_name, so %s names no record",
            NAMER_PLATFORM,
            domain,
            domain,
        )
        return
    hass.data[DATA_NAMERS].append(namer)


async def async_collect_namers(hass: HomeAssistant) -> None:
    """Collect the yalexs_ble_activity platforms of the integrations loaded now and later, once per run."""
    if DATA_NAMERS in hass.data:
        return
    hass.data[DATA_NAMERS] = []
    await async_process_integration_platforms(
        hass, NAMER_PLATFORM, _async_process_platform
    )


@callback
def record_name(hass: HomeAssistant, address: str, record: LogRecord) -> str | None:
    """Return the first name a collected async_record_name gives the record, or None; every namer is asked."""
    name: str | None = None
    for namer in hass.data[DATA_NAMERS]:
        try:
            given = namer(hass, address, record)
        except Exception:
            # One broken namer must not lose the event or another namer's name.
            _LOGGER.exception(
                "async_record_name in %s raised an exception", namer.__module__
            )
            continue
        if name is None:
            name = given
    return name
