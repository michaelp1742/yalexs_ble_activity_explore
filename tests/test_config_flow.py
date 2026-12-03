"""Tests for the Yale Access Bluetooth Activity Explore config flow."""

from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yalexs_ble_activity_explore.const import (
    CONF_READ_ACTIVITY_LOG,
    CONF_RECORD_LINES,
    DOMAIN,
    OWNER_DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import Event, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from . import (
    ADDRESS,
    CODE_OPERATION_SLOT_1,
    FRONT_ADDRESS,
    FRONT_TITLE,
    TITLE,
    async_deliver,
    async_setup_owner,
)


def _listed_locks(result: dict[str, Any]) -> list[dict[str, str]]:
    """Return the locks the form offers."""
    return result["data_schema"].schema[CONF_ADDRESS].config["options"]


async def test_user_flow_adds_each_loaded_lock_once(hass: HomeAssistant) -> None:
    """Each loaded lock gets one entry with the activity option off and record_lines on, and none left aborts."""
    await async_setup_owner(hass)
    await async_setup_owner(hass, FRONT_ADDRESS, FRONT_TITLE)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert _listed_locks(result) == [
        {"value": ADDRESS, "label": TITLE},
        {"value": FRONT_ADDRESS, "label": FRONT_TITLE},
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == TITLE
    assert result["data"] == {CONF_ADDRESS: ADDRESS}
    assert result["options"] == {
        CONF_READ_ACTIVITY_LOG: False,
        CONF_RECORD_LINES: True,
    }
    assert result["result"].unique_id == ADDRESS

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert _listed_locks(result) == [{"value": FRONT_ADDRESS, "label": FRONT_TITLE}]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: FRONT_ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == FRONT_TITLE

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_locks"


async def test_user_flow_lists_only_loaded_locks(hass: HomeAssistant) -> None:
    """A lock whose entry of core's yalexs_ble is not loaded is not listed."""
    await async_setup_owner(hass)
    MockConfigEntry(
        domain=OWNER_DOMAIN,
        title=FRONT_TITLE,
        data={CONF_ADDRESS: FRONT_ADDRESS},
        unique_id=FRONT_ADDRESS,
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    assert _listed_locks(result) == [{"value": ADDRESS, "label": TITLE}]


async def test_user_flow_aborts_for_a_lock_another_flow_took(
    hass: HomeAssistant,
) -> None:
    """A flow submitted after another flow added an entry for the lock aborts."""
    await async_setup_owner(hass)
    first = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    second = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.config_entries.flow.async_configure(
        first["flow_id"], {CONF_ADDRESS: ADDRESS}
    )

    result = await hass.config_entries.flow.async_configure(
        second["flow_id"], {CONF_ADDRESS: ADDRESS}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize("read_activity_log", [False])
async def test_options_flow_turns_the_option_on_and_reloads(
    hass: HomeAssistant, owner_entry: MockConfigEntry, config_entry: MockConfigEntry
) -> None:
    """The options flow shows the stored options, and a change reloads the entry."""
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.runtime_data is None

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    read_field, record_lines_field = result["data_schema"].schema
    assert read_field == CONF_READ_ACTIVITY_LOG
    assert read_field.default() is False
    assert record_lines_field == CONF_RECORD_LINES
    assert record_lines_field.default() is True

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_READ_ACTIVITY_LOG: True, CONF_RECORD_LINES: True}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        CONF_READ_ACTIVITY_LOG: True,
        CONF_RECORD_LINES: True,
    }
    assert config_entry.state is ConfigEntryState.LOADED
    owner_entry.runtime_data.lock.register_log_record_callback.assert_called_once_with(
        config_entry.runtime_data.async_log_record
    )


async def test_options_flow_turns_record_lines_off_and_reloads(
    hass: HomeAssistant,
    owner_entry: MockConfigEntry,
    loaded_entry: MockConfigEntry,
    record_lines_events: list[Event],
) -> None:
    """The options flow turns record_lines off, and the reloaded reader fires no line."""
    first_reader = loaded_entry.runtime_data

    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_READ_ACTIVITY_LOG: True, CONF_RECORD_LINES: False}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded_entry.options == {
        CONF_READ_ACTIVITY_LOG: True,
        CONF_RECORD_LINES: False,
    }
    assert loaded_entry.state is ConfigEntryState.LOADED
    assert loaded_entry.runtime_data is not first_reader
    await async_deliver(owner_entry, CODE_OPERATION_SLOT_1)
    assert record_lines_events == []
