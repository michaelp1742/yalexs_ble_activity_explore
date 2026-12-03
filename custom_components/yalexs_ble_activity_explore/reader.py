"""The log reader of the Yale Access Bluetooth Activity Explore integration."""

from collections.abc import Callable
from dataclasses import fields
import logging
import time
from typing import TYPE_CHECKING, TypedDict

from yalexs_ble import LogRead
from yalexs_ble_activity_log import (
    Brand,
    GetLogError,
    LogRecord,
    parse_log_event_packet,
)

from homeassistant.components.event import ATTR_EVENT_TYPE
from homeassistant.const import ATTR_DEVICE_ID, ATTR_ENTITY_ID, CONF_ADDRESS
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .activity import (
    EVENT_TYPE_UNKNOWN_RECORD,
    attributes_for,
    event_type_for,
    record_name,
)
from .const import (
    ATTR_ICON,
    ATTR_NAME,
    ATTR_RAW,
    ATTR_SERIAL,
    CONF_RECORD_LINES,
    DOMAIN,
    EVENT_RECORD,
)
from .line_icon import line_icon

if TYPE_CHECKING:
    from homeassistant.components.yalexs_ble import YALEXSBLEConfigEntry

    from . import YaleXSBLEActivityExploreConfigEntry
    from .event import YaleXSBLEActivityExploreEvent
    from .sensor import YaleXSBLEActivityExploreSensor

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 1

# A record further ahead of Home Assistant's time than this is discarded.
AHEAD_LIMIT = 10
# The earliest time on a lock's first read is this long before the entry's setup.
FIRST_READ_SPAN = 86400
# A line in the same second as the previous line is placed this long after it.
LINE_STEP = 0.001


class _StoredLine(TypedDict):
    """The entry's store: the earliest time, the last line's time, and the serial of the last record fired."""

    earliest_time: float
    last_line_time: float | None
    serial: int


def store_for(hass: HomeAssistant, entry_id: str) -> Store[_StoredLine]:
    """Return the store of the entry with entry_id."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


class LogReader:
    """Fire a logbook line and trigger the record entity for each record of the lock's log that falls in the window."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: YaleXSBLEActivityExploreConfigEntry,
        owner: YALEXSBLEConfigEntry,
        device: DeviceEntry,
    ) -> None:
        """Initialize the reader of one entry's lock, whose entry of core's yalexs_ble is owner."""
        self._hass = hass
        self._owner = owner
        self._title = entry.title
        self._address: str = entry.data[CONF_ADDRESS]
        self._record_lines: bool = entry.options[CONF_RECORD_LINES]
        self.device = device
        self._store = store_for(hass, entry.entry_id)
        self._entity: YaleXSBLEActivityExploreEvent | None = None
        self._sensors: list[YaleXSBLEActivityExploreSensor] = []
        self._line: _StoredLine = {
            "earliest_time": time.time() - FIRST_READ_SPAN,
            "last_line_time": None,
            "serial": 0,
        }
        self._unsaved = False

    async def async_load(self) -> None:
        """Read the earliest time, the last line's time, and the serial number from the store."""
        if (stored := await self._store.async_load()) is not None:
            self._line = stored

    async def async_save(self) -> None:
        """Write the store now when a record fired since the last write, in place of the delayed save."""
        if self._unsaved:
            self._unsaved = False
            await self._store.async_save(self._line)

    @callback
    def _async_line_saved(self) -> _StoredLine:
        """Return the store's data for the delayed save."""
        self._unsaved = False
        return self._line

    @callback
    def async_attach(self, entity: YaleXSBLEActivityExploreEvent) -> Callable[[], None]:
        """Trigger entity for each fired record; return its remover."""
        self._entity = entity

        @callback
        def _async_detach() -> None:
            self._entity = None

        return _async_detach

    @callback
    def async_attach_sensor(
        self, sensor: YaleXSBLEActivityExploreSensor
    ) -> Callable[[], None]:
        """Call sensor with each fired record; return its remover."""
        self._sensors.append(sensor)

        @callback
        def _async_detach() -> None:
            self._sensors.remove(sensor)

        return _async_detach

    def _brand(self) -> Brand:
        """Return the brand that the runtime data of core's entry holds now, else Brand.YALE."""
        # The runtime data of core's entry may have no brand, and the records are then decoded in Yale's numbering.
        if (brand := getattr(self._owner.runtime_data, "brand", None)) is None:
            return Brand.YALE
        return Brand(brand)

    async def async_log_record(self, read: LogRead) -> None:
        """Decode the read's record and fire it; a GetLogError fires nothing."""
        record = parse_log_event_packet(read.reply, self._brand())
        if isinstance(record, GetLogError):
            return
        self._async_fire(record, read.backlog, read.times.reply_received)

    @callback
    def _async_line_time(self, record: LogRecord, read_time: float) -> float | None:
        """Return the time of the record's line, or None for a record outside the window."""
        line = self._line
        last_line_time = line["last_line_time"]
        own_time: int | None = getattr(record, "time_stamp", None)
        if own_time is None:
            return read_time if last_line_time is None else last_line_time + LINE_STEP
        if own_time < line["earliest_time"] or own_time > read_time + AHEAD_LIMIT:
            _LOGGER.debug(
                "%s: discarded %s at %s, outside the window from %s to %s",
                self._title,
                type(record).__name__,
                dt_util.utc_from_timestamp(own_time).isoformat(),
                dt_util.utc_from_timestamp(line["earliest_time"]).isoformat(),
                dt_util.utc_from_timestamp(read_time + AHEAD_LIMIT).isoformat(),
            )
            return None
        line["earliest_time"] = own_time
        if last_line_time is None:
            return own_time
        return max(own_time, last_line_time + LINE_STEP)

    @callback
    def _async_fire(self, record: LogRecord, backlog: bool, read_time: float) -> None:
        """For a record in the window, fire its line at the line's time when record_lines is on, then trigger the record entity and call the sensors."""
        if (line_time := self._async_line_time(record, read_time)) is None:
            return
        event_type = event_type_for(record)
        data = attributes_for(record, backlog)
        data[ATTR_NAME] = record_name(self._hass, self._address, record)
        # A record with no decoded field has its bytes as its only data.
        if event_type == EVENT_TYPE_UNKNOWN_RECORD or len(fields(record)) == 1:
            data[ATTR_RAW] = record.raw.hex()
        self._line["last_line_time"] = line_time
        self._line["serial"] += 1
        data[ATTR_SERIAL] = self._line["serial"]
        data[ATTR_EVENT_TYPE] = event_type
        context = Context()
        if self._record_lines:
            event_data = {
                **data,
                ATTR_ICON: line_icon(record),
                ATTR_DEVICE_ID: self.device.id,
            }
            # The logbook finds the line for the record entity by the entity_id in the event's data.
            if (
                entity_id := er.async_get(self._hass).async_get_entity_id(
                    "event", DOMAIN, f"{self._address}_record"
                )
            ) is not None:
                event_data[ATTR_ENTITY_ID] = entity_id
            self._hass.bus.async_fire(
                EVENT_RECORD, event_data, context=context, time_fired=line_time
            )
        if self._entity is not None:
            self._entity.async_record(event_type, data, context)
        for sensor in self._sensors:
            sensor.async_record(record, data[ATTR_NAME], context)
        self._unsaved = True
        self._store.async_delay_save(self._async_line_saved, SAVE_DELAY)
