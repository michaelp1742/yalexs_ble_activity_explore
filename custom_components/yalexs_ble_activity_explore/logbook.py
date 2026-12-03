"""Describe the record lines of the Yale Access Bluetooth Activity Explore integration."""

from collections.abc import Callable
from typing import Any

from homeassistant.components.event import ATTR_EVENT_TYPE
from homeassistant.components.logbook import (
    LOGBOOK_ENTRY_ICON,
    LOGBOOK_ENTRY_MESSAGE,
    LOGBOOK_ENTRY_NAME,
)
from homeassistant.const import ATTR_DEVICE_ID, ATTR_ENTITY_ID
from homeassistant.core import Event, HomeAssistant, callback

from .const import (
    ATTR_BACKLOG,
    ATTR_ICON,
    ATTR_LOG_TYPE,
    ATTR_NAME,
    ATTR_RAW,
    ATTR_SERIAL,
    ATTR_TIMESTAMP,
    DOMAIN,
    EVENT_RECORD,
)

EVENT_TYPE_LABELS = {
    "lock_operation": "Lock operation",
    "keypad_open": "Keypad open",
    "keypad_wrong_code": "Keypad wrong code",
    "keypad_close": "Keypad close",
    "code_added": "Code added",
    "keypad_info": "Keypad info",
    "code_deleted": "Code deleted",
    "all_codes_deleted": "All codes deleted",
    "factory_reset": "Factory reset",
    "code_operation": "Code operation",
    "code_added_v2": "Code added v2",
    "code_deleted_v2": "Code deleted v2",
    "credential_added": "Credential added",
    "credential_deleted": "Credential deleted",
    "credential_operation": "Credential operation",
    "tamper": "Tamper",
    "bcm_test": "BCM test",
    "accessory_event": "Accessory event",
    "homekey_operation": "Homekey operation",
    "dps_info": "DPS info",
    "battery_info": "Battery info",
    "local_event_notification": "Local event notification",
    "product_message": "Product message",
    "matter_message": "Matter message",
    "door_state_changed": "Door state changed",
    "dialog_reboot": "Dialog reboot",
    "lock_operating_mode": "Lock operating mode",
    "wifi_info": "Wi-Fi info",
    "lock_deadbolt_jam": "Lock deadbolt jam",
    "invalid_credential_entry": "Invalid credential entry",
    "matter_event": "Matter event",
    "lock_operation_blame": "Lock operation blame",
    "out_of_schedule_credential": "Out of schedule credential",
    "bulk_operation": "Bulk operation",
    "unknown_record": "Unknown record",
}

# The keys of a line's data that are not one of the record's decoded fields.
_NOT_DECODED = {
    ATTR_BACKLOG,
    ATTR_LOG_TYPE,
    ATTR_TIMESTAMP,
    ATTR_SERIAL,
    ATTR_NAME,
    ATTR_RAW,
    ATTR_EVENT_TYPE,
    ATTR_ICON,
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
}


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[[str, str, Callable[[Event], dict[str, Any]]], None],
) -> None:
    """Describe the record line."""

    @callback
    def _async_describe(event: Event) -> dict[str, Any]:
        """Name a line by its label and name, with its decoded fields as the message."""
        data = event.data
        name = EVENT_TYPE_LABELS[data[ATTR_EVENT_TYPE]]
        if (record_name := data[ATTR_NAME]) is not None:
            name = f"{name} ({record_name})"
        fields = [
            f"{key}: {value}" for key, value in data.items() if key not in _NOT_DECODED
        ]
        return {
            LOGBOOK_ENTRY_NAME: name,
            LOGBOOK_ENTRY_MESSAGE: ", ".join(fields) or f"raw: {data[ATTR_RAW]}",
            LOGBOOK_ENTRY_ICON: data[ATTR_ICON],
        }

    async_describe_event(DOMAIN, EVENT_RECORD, _async_describe)
