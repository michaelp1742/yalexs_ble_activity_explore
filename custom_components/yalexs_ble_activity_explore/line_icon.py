"""The icon that yalexs_ble_activity gives a record, for the record's logbook line."""

from yalexs_ble_activity_log import (
    AllCodesDeleted,
    BatteryInfo,
    BCMTest,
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
    DoorStatus,
    DPSInfo,
    FactoryReset,
    HomekeyOperation,
    KeypadClose,
    KeypadInfo,
    KeypadOpen,
    KeypadWrongCode,
    LocalEventNotification,
    LockOperation,
    LockStatus,
    LogRecord,
    MatterMessage,
    ProductMessage,
    Tamper,
)

_LOCK_STATE_ICONS = {
    LockStatus.LOCKED: "mdi:lock",
    LockStatus.UNLOCKED: "mdi:lock-open-variant",
    LockStatus.SECUREMODE: "mdi:shield-lock",
    LockStatus.UNLATCHED: "mdi:lock-open-variant",
    LockStatus.JAMMED: "mdi:lock-alert",
}
_OTHER_LOCK_STATE_ICON = "mdi:lock-question"
_CREDENTIAL_ERROR_ICON = "mdi:key-alert"
_DOOR_ICONS = {
    DoorStatus.OPENED: "mdi:door-open",
    DoorStatus.CLOSED: "mdi:door-closed",
    DoorStatus.AJAR: "mdi:door-open",
}
_OTHER_DOOR_ICON = "mdi:door"
_RECORD_ICONS: dict[type[LogRecord], str] = {
    CodeAdded: "mdi:key-plus",
    CodeDeleted: "mdi:key-minus",
    CodeAddedv2: "mdi:key-plus",
    CodeDeletedv2: "mdi:key-minus",
    CredentialAdded: "mdi:key-plus",
    CredentialDeleted: "mdi:key-minus",
    KeypadOpen: "mdi:dialpad",
    KeypadWrongCode: "mdi:key-alert",
    KeypadClose: "mdi:dialpad",
    KeypadInfo: "mdi:dialpad",
    AllCodesDeleted: "mdi:key-remove",
    FactoryReset: "mdi:restore",
    Tamper: "mdi:alert-circle",
    BCMTest: "mdi:test-tube",
    DPSInfo: "mdi:information-outline",
    BatteryInfo: "mdi:battery",
    LocalEventNotification: "mdi:bell-outline",
    ProductMessage: "mdi:message-text-outline",
    MatterMessage: "mdi:message-text-outline",
    DialogReboot: "mdi:restart",
}
_UNKNOWN_RECORD_ICON = "mdi:help-circle-outline"


def line_icon(record: LogRecord) -> str:
    """Return the icon of the record's logbook line in yalexs_ble_activity."""
    match record:
        case (
            LockOperation(current_lock_state=lock_state)
            | CodeOperation(current_lock_state=lock_state)
            | CredentialOperation(current_lock_state=lock_state)
            | HomekeyOperation(current_lock_state=lock_state)
        ) if lock_state is not None:
            return _LOCK_STATE_ICONS.get(lock_state, _OTHER_LOCK_STATE_ICON)
        case CredentialOperation():
            return _CREDENTIAL_ERROR_ICON
        case DoorStateChanged(current_door_state=door_state):
            return _DOOR_ICONS.get(door_state, _OTHER_DOOR_ICON)
    # yalexs_ble_activity types a record by its nearest class with a row.
    for record_class in type(record).__mro__:
        if (icon := _RECORD_ICONS.get(record_class)) is not None:
            return icon
    return _UNKNOWN_RECORD_ICON
