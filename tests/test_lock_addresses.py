"""Initial lock addresses: new Classe 300X entries start from 20 (issue #6)."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bticino_hometouch.bticino_api import (
    BticinoApi,
    ProvisioningResult,
)
from custom_components.bticino_hometouch.const import (
    CONF_DEVICE_TYPE,
    CONF_EMAIL,
    CONF_GATEWAY_MAC,
    CONF_LOCK_ADDRESSES,
    CONF_NUM_CAMERAS,
    CONF_NUM_LOCKS,
    CONF_PASSWORD,
    DEVICE_TYPE_CLASSE300X,
    DEVICE_TYPE_HOMETOUCH,
    DOMAIN,
)

from .test_aux_activation import BASE_DATA, _setup, sent_frames  # noqa: F401

PROVISIONED = ProvisioningResult(
    plant_id="1", gateway_id="2", sip_account="u@2.bs.iotleg.com",
    sip_password="p", device_id="D", client_cert="", client_key="", ca_cert="",
    cert_expiry=datetime(2099, 1, 1, tzinfo=timezone.utc),
    sip_domain="2.bs.iotleg.com", sip_username="u",
)


async def _press(hass: HomeAssistant, lock: int) -> None:
    await hass.services.async_call(
        "button", "press",
        {"entity_id": f"button.bticino_hometouch_unlock_door_{lock}"}, blocking=True,
    )


@pytest.mark.parametrize(
    ("device_type", "stored", "frames"),
    [
        (DEVICE_TYPE_CLASSE300X, [20, 21],
         ["*8*19*20##", "*8*20*20##", "*8*19*21##", "*8*20*21##"]),
        (DEVICE_TYPE_HOMETOUCH, [],
         ["*8*19*1##", "*8*20*1##", "*8*19*2##", "*8*20*2##"]),
    ],
)
async def test_new_entry(
    hass: HomeAssistant, sent_frames, device_type, stored, frames  # noqa: F811
) -> None:
    """Run the whole setup form, then press both unlock buttons."""
    hass.http = MagicMock()
    with patch.object(BticinoApi, "provision_device", AsyncMock(return_value=PROVISIONED)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_DEVICE_TYPE: device_type,
                CONF_EMAIL: "user@example.com",
                CONF_PASSWORD: "x",
                CONF_GATEWAY_MAC: "00:03:50:00:00:00",
                CONF_NUM_CAMERAS: 1,
                CONF_NUM_LOCKS: 2,
            },
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.data[CONF_LOCK_ADDRESSES] == stored

    await _press(hass, 1)
    await _press(hass, 2)
    assert [body for _, body in sent_frames] == frames


@pytest.mark.parametrize(
    ("addresses", "frame"), [([], "*8*19*1##"), ([22, 20], "*8*19*22##")]
)
async def test_existing_300x_entry_is_untouched(
    hass: HomeAssistant, sent_frames, addresses, frame  # noqa: F811
) -> None:
    entry = await _setup(
        hass,
        {**BASE_DATA, CONF_DEVICE_TYPE: DEVICE_TYPE_CLASSE300X, CONF_LOCK_ADDRESSES: addresses},
    )
    assert entry.data[CONF_LOCK_ADDRESSES] == addresses
    await _press(hass, 1)
    assert sent_frames[0][1] == frame
