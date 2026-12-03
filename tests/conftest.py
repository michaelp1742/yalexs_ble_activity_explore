"""Fixtures for the Yale Access Bluetooth Activity Explore tests."""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, create_autospec

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    async_capture_events,
    mock_config_flow,
    mock_integration,
    mock_platform,
)
from yalexs_ble import PushLock

from custom_components.yalexs_ble_activity_explore.const import (
    CONF_READ_ACTIVITY_LOG,
    CONF_RECORD_LINES,
    DOMAIN,
    EVENT_RECORD,
    OWNER_DOMAIN,
)
from homeassistant.config_entries import ConfigEntry, ConfigFlow
from homeassistant.const import CONF_ADDRESS, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import async_track_state_change_event

from . import ADDRESS, ENTITY_ID, TITLE, async_setup_owner, store_key


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in every test."""


async def _async_setup_owner_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load core's entry with the brand yale and a new PushLock; core makes a new PushLock on every load."""
    lock = create_autospec(PushLock, instance=True, address=entry.data[CONF_ADDRESS])
    entry.runtime_data = SimpleNamespace(lock=lock, brand="yale")
    return True


class _OwnerConfigFlow(ConfigFlow):
    """Stand in for the config flow of core's yalexs_ble."""


@pytest.fixture(autouse=True)
def mock_owner_integration(hass: HomeAssistant) -> Iterator[None]:
    """Stand in for core's yalexs_ble, which needs Bluetooth."""
    mock_integration(
        hass,
        MockModule(
            OWNER_DOMAIN,
            async_setup_entry=_async_setup_owner_entry,
            async_unload_entry=AsyncMock(return_value=True),
        ),
    )
    mock_platform(hass, f"{OWNER_DOMAIN}.config_flow")
    with mock_config_flow(OWNER_DOMAIN, _OwnerConfigFlow):
        yield


@pytest.fixture
async def owner_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a loaded entry of core's yalexs_ble."""
    return await async_setup_owner(hass)


@pytest.fixture
def read_activity_log() -> bool:
    """Return the read_activity_log option of the activity entry."""
    return True


@pytest.fixture
def record_lines() -> bool:
    """Return the record_lines option of the activity entry."""
    return True


@pytest.fixture
def stored_line() -> dict[str, Any] | None:
    """Return the activity entry's store at its setup, or None for nothing stored."""
    # An earliest time of 0 puts no captured or constructed reply before the
    # window's start.
    return {"earliest_time": 0, "last_line_time": None, "serial": 0}


@pytest.fixture
def config_entry(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    read_activity_log: bool,
    record_lines: bool,
    stored_line: dict[str, Any] | None,
) -> MockConfigEntry:
    """Return the activity entry for the lock, not yet set up, with stored_line in its store."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=TITLE,
        data={CONF_ADDRESS: ADDRESS},
        options={
            CONF_READ_ACTIVITY_LOG: read_activity_log,
            CONF_RECORD_LINES: record_lines,
        },
        unique_id=ADDRESS,
    )
    entry.add_to_hass(hass)
    if stored_line is not None:
        hass_storage[store_key(entry)] = {"version": 1, "data": stored_line}
    return entry


@pytest.fixture
def record_lines_events(hass: HomeAssistant) -> list[Event]:
    """Return the record line events fired from now on."""
    return async_capture_events(hass, EVENT_RECORD)


@pytest.fixture
def record_states(hass: HomeAssistant) -> list[State]:
    """Return the states the record entity takes from now on, one for each record it is triggered with."""
    states: list[State] = []

    @callback
    def _async_state_changed(event: Event[EventStateChangedData]) -> None:
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]
        # The entity's addition, its removal, and its restore after a reload are
        # not records.
        if (
            old_state is None
            or new_state is None
            or old_state.state == STATE_UNAVAILABLE
            or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        ):
            return
        states.append(new_state)

    async_track_state_change_event(hass, ENTITY_ID, _async_state_changed)
    return states


@pytest.fixture
async def loaded_entry(
    hass: HomeAssistant, owner_entry: MockConfigEntry, config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Return the activity entry, loaded with the option on."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
