"""The state field sensors of the Yale Access Bluetooth Activity Explore integration."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, override

from yalexs_ble_activity_log import (
    CodeOperation,
    CredentialAdded,
    CredentialDeleted,
    CredentialOperation,
    DialogReboot,
    DoorStateChanged,
    DoorStatus,
    DPSInfo,
    HomekeyOperation,
    JamState,
    KeypadInfo,
    LockDeadboltJam,
    LockOperatingMode,
    LockOperation,
    LockStatus,
    LogRecord,
    OperatingMode,
)

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    CONF_ADDRESS,
    PERCENTAGE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfElectricPotential,
)
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import YaleXSBLEActivityExploreConfigEntry
from .reader import LogReader


def _enum_state(member: Enum) -> str:
    """Return the member's name in lower case, with the value added to core's own unknown and unavailable."""
    state = member.name.lower()
    if state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return f"{state}_{member.value:02x}"
    return state


def _enum_options(enum_class: type[Enum]) -> list[str]:
    """Return the state of every value a byte can hold."""
    return [_enum_state(enum_class(value)) for value in range(0x100)]


def _enum_value(enum_class: type[Enum], value: int | Enum | None) -> str | None:
    """Return the state of value, or None for None."""
    return None if value is None else _enum_state(enum_class(value))


def _lock_state(record: LogRecord, name: str | None) -> StateType:
    match record:
        case (
            LockOperation()
            | CodeOperation()
            | CredentialOperation()
            | CredentialAdded()
            | CredentialDeleted()
            | HomekeyOperation()
        ):
            return _enum_value(LockStatus, record.current_lock_state)
        case DialogReboot():
            return _enum_value(LockStatus, record.lock_state)
    return None


def _door_state(record: LogRecord, name: str | None) -> StateType:
    match record:
        case (
            CodeOperation()
            | CredentialAdded()
            | CredentialDeleted()
            | CredentialOperation()
            | DoorStateChanged()
        ):
            return _enum_value(DoorStatus, record.current_door_state)
        case DialogReboot():
            return _enum_value(DoorStatus, record.door_state)
    return None


def _battery_voltage(record: LogRecord, name: str | None) -> StateType:
    match record:
        case (
            LockOperation()
            | CodeOperation()
            | CredentialOperation()
            | CredentialAdded()
            | CredentialDeleted()
        ):
            return record.battery_level
        case HomekeyOperation(battery_level_decivolt=decivolt) if decivolt is not None:
            return decivolt * 100
    return None


def _battery_percent(record: LogRecord, name: str | None) -> StateType:
    match record:
        case (
            LockOperation()
            | CodeOperation()
            | CredentialAdded()
            | CredentialDeleted()
            | CredentialOperation()
            | DPSInfo()
        ):
            return record.battery_level_percent
    return None


def _lock_temperature(record: LogRecord, name: str | None) -> StateType:
    match record:
        case LockOperation():
            return record.temperature
    return None


def _keypad_battery(record: LogRecord, name: str | None) -> StateType:
    match record:
        case KeypadInfo():
            return record.battery_level
    return None


def _operating_mode(record: LogRecord, name: str | None) -> StateType:
    match record:
        case LockOperatingMode():
            return _enum_value(OperatingMode, record.lock_op_mode)
    return None


def _jam_state(record: LogRecord, name: str | None) -> StateType:
    match record:
        case LockDeadboltJam():
            return _enum_value(JamState, record.jam_state)
    return None


def _user(record: LogRecord, name: str | None) -> StateType:
    return name


@dataclass(frozen=True, kw_only=True)
class RecordSensorEntityDescription(SensorEntityDescription):
    """A state field sensor, with the function that gives its value from a record and the record's name."""

    value_fn: Callable[[LogRecord, str | None], StateType]


SENSORS: tuple[RecordSensorEntityDescription, ...] = (
    RecordSensorEntityDescription(
        key="lock_state",
        translation_key="lock_state",
        device_class=SensorDeviceClass.ENUM,
        options=_enum_options(LockStatus),
        value_fn=_lock_state,
    ),
    RecordSensorEntityDescription(
        key="door_state",
        translation_key="door_state",
        device_class=SensorDeviceClass.ENUM,
        options=_enum_options(DoorStatus),
        value_fn=_door_state,
    ),
    RecordSensorEntityDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        suggested_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_battery_voltage,
    ),
    RecordSensorEntityDescription(
        key="battery_percent",
        translation_key="battery_percent",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_battery_percent,
    ),
    RecordSensorEntityDescription(
        key="lock_temperature",
        translation_key="lock_temperature",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_lock_temperature,
    ),
    RecordSensorEntityDescription(
        key="keypad_battery",
        translation_key="keypad_battery",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_keypad_battery,
    ),
    RecordSensorEntityDescription(
        key="operating_mode",
        translation_key="operating_mode",
        device_class=SensorDeviceClass.ENUM,
        options=_enum_options(OperatingMode),
        value_fn=_operating_mode,
    ),
    RecordSensorEntityDescription(
        key="jam_state",
        translation_key="jam_state",
        device_class=SensorDeviceClass.ENUM,
        options=_enum_options(JamState),
        value_fn=_jam_state,
    ),
    RecordSensorEntityDescription(
        key="user",
        translation_key="user",
        value_fn=_user,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: YaleXSBLEActivityExploreConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one sensor for each state field."""
    if TYPE_CHECKING:
        assert entry.runtime_data is not None
    async_add_entities(
        YaleXSBLEActivityExploreSensor(
            entry.data[CONF_ADDRESS], entry.runtime_data, description
        )
        for description in SENSORS
    )


class YaleXSBLEActivityExploreSensor(RestoreSensor):
    """A state field sensor, which the entry's reader writes from each record that holds its field."""

    entity_description: RecordSensorEntityDescription
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        address: str,
        reader: LogReader,
        description: RecordSensorEntityDescription,
    ) -> None:
        """Initialize the sensor on the integration's device."""
        self.entity_description = description
        self._reader = reader
        self._attr_unique_id = f"{address}_{description.key}"
        self._attr_device_info = DeviceInfo(connections=reader.device.connections)

    @override
    async def async_added_to_hass(self) -> None:
        """Restore the last value and attach the sensor to the entry's reader."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None:
            self._attr_native_value = last.native_value
        self.async_on_remove(self._reader.async_attach_sensor(self))

    @callback
    def async_record(
        self, record: LogRecord, name: str | None, context: Context
    ) -> None:
        """Write the record's value under context; a record without one writes nothing."""
        if (value := self.entity_description.value_fn(record, name)) is None:
            return
        self._attr_native_value = value
        self.async_set_context(context)
        self.async_write_ha_state()
