"""Stair light / auxiliary activation: options, buttons and OpenWebNet frames.

Fully offline: the SIP client is never connected, only its MESSAGE sender is
mocked, so the test checks the exact frames that would go on the wire.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bticino_hometouch.config_flow import parse_aux_addresses
from custom_components.bticino_hometouch.const import (
    CONF_AUX_ADDRESSES,
    CONF_CA_CERT,
    CONF_CLIENT_CERT,
    CONF_CLIENT_KEY,
    CONF_EMAIL,
    CONF_GATEWAY_ADDRESS,
    CONF_LOCK_ADDRESSES,
    CONF_NUM_CAMERAS,
    CONF_NUM_LOCKS,
    CONF_PASSWORD,
    CONF_SIP_DOMAIN,
    CONF_SIP_PASSWORD,
    CONF_SIP_PORT,
    CONF_SIP_SERVER,
    CONF_SIP_USERNAME,
    DOMAIN,
)
from custom_components.bticino_hometouch.coordinator import BticinoCoordinator
from custom_components.bticino_hometouch.sip_client import SIPClient, SIPConfig

BASE_DATA = {
    CONF_EMAIL: "user@example.com",
    CONF_PASSWORD: "x",
    CONF_NUM_CAMERAS: 1,
    CONF_NUM_LOCKS: 2,
    CONF_LOCK_ADDRESSES: [20, 21],
    CONF_SIP_SERVER: "sip.invalid",
    CONF_SIP_PORT: 5228,
    CONF_SIP_USERNAME: "u",
    CONF_SIP_PASSWORD: "p",
    CONF_SIP_DOMAIN: "plant.example",
    CONF_GATEWAY_ADDRESS: "",
    CONF_CLIENT_CERT: "",
    CONF_CLIENT_KEY: "",
    CONF_CA_CERT: "",
}


def _sip_client() -> SIPClient:
    return SIPClient(
        SIPConfig(
            server="sip.invalid", port=5228, username="u", password="p",
            domain="plant.example", gateway_address="", client_cert="",
            client_key="", ca_cert="",
        )
    )


@pytest.fixture
def sent_frames():
    """Capture SIP MESSAGE bodies instead of sending them; SIP looks healthy."""
    frames: list[tuple[str, str]] = []

    async def fake_send(self, to_uri, body):
        frames.append((to_uri, body))
        return True

    async def fake_start_sip(self):
        self._sip_client = _sip_client()
        return True

    with (
        patch.object(SIPClient, "_send_message_with_auth", fake_send),
        patch.object(SIPClient, "is_healthy", new_callable=PropertyMock, return_value=True),
        patch.object(BticinoCoordinator, "async_start_sip", fake_start_sip),
        patch("custom_components.bticino_hometouch._configure_go2rtc_streams", AsyncMock()),
        patch("custom_components.bticino_hometouch._register_frontend_card", AsyncMock()),
        patch("custom_components.bticino_hometouch.audio_websocket.setup_audio_websocket"),
    ):
        yield frames


async def _setup(hass: HomeAssistant, data: dict) -> MockConfigEntry:
    hass.http = MagicMock()
    entry = MockConfigEntry(domain=DOMAIN, data=data, version=2, unique_id="user@example.com")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_parse_aux_addresses() -> None:
    assert parse_aux_addresses("") == []
    assert parse_aux_addresses(" 20 ") == [20]
    assert parse_aux_addresses("20, 25,20,") == [20, 25]
    for bad in ("20, abc", "-1", "2.0", "*8*21*20##"):
        with pytest.raises(ValueError):
            parse_aux_addresses(bad)


async def test_send_door_unlock_type_b_frames() -> None:
    client = _sip_client()
    client._send_message_with_auth = AsyncMock(return_value=True)
    assert await client.send_door_unlock(20, "B")
    bodies = [c.args[1] for c in client._send_message_with_auth.await_args_list]
    assert bodies == ["*8*21*20##", "*8*22*20##"]


async def test_stair_light_button_sends_21_22(hass: HomeAssistant, sent_frames) -> None:
    await _setup(hass, {**BASE_DATA, CONF_AUX_ADDRESSES: [20]})

    state = hass.states.get("button.bticino_hometouch_stair_light_1")
    assert state is not None
    assert state.name == "BTicino Hometouch Stair light 1"
    assert state.attributes["address"] == 20
    ent = er.async_get(hass).async_get("button.bticino_hometouch_stair_light_1")
    assert ent.unique_id.endswith("_aux_20")

    await hass.services.async_call(
        "button", "press",
        {"entity_id": "button.bticino_hometouch_stair_light_1"}, blocking=True,
    )
    assert [b for _, b in sent_frames] == ["*8*21*20##", "*8*22*20##"]
    assert sent_frames[0][0] == "sip:MHT@plant.example"

    # Locks still use the *8*19 / *8*20 pair on their own addresses
    sent_frames.clear()
    await hass.services.async_call(
        "button", "press",
        {"entity_id": "button.bticino_hometouch_unlock_door_2"}, blocking=True,
    )
    assert [b for _, b in sent_frames] == ["*8*19*21##", "*8*20*21##"]


async def test_no_stair_light_without_option(hass: HomeAssistant, sent_frames) -> None:
    await _setup(hass, BASE_DATA)
    assert not [
        s for s in hass.states.async_entity_ids("button") if "stair_light" in s
    ]


async def test_options_add_and_remove_stair_lights(hass: HomeAssistant, sent_frames) -> None:
    entry = await _setup(hass, BASE_DATA)
    registry = er.async_get(hass)
    form = {CONF_NUM_CAMERAS: 1, CONF_NUM_LOCKS: 2, CONF_LOCK_ADDRESSES: "20, 21"}

    # Invalid input: form error, nothing saved
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**form, CONF_AUX_ADDRESSES: "20, luce"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_AUX_ADDRESSES: "invalid_aux_addresses"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**form, CONF_AUX_ADDRESSES: "20, 25"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()  # scheduled reload

    assert entry.data[CONF_AUX_ADDRESSES] == [20, 25]
    assert hass.states.get("button.bticino_hometouch_stair_light_1") is not None
    assert hass.states.get("button.bticino_hometouch_stair_light_2").attributes["address"] == 25

    # Field cleared (frontend omits the key): buttons removed from the registry
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.data[CONF_AUX_ADDRESSES] == []
    assert registry.async_get("button.bticino_hometouch_stair_light_1") is None
    assert registry.async_get("button.bticino_hometouch_stair_light_2") is None
    assert hass.states.get("button.bticino_hometouch_unlock_door_1") is not None



async def test_reload_keeps_http_views_on_live_coordinator(
    hass: HomeAssistant, sent_frames
) -> None:
    """Saving the options reloads: HTTP views must not stack or go stale."""
    from custom_components.bticino_hometouch import Go2RTCWebRTCProxyView
    from custom_components.bticino_hometouch.audio_websocket import AudioWebSocketView
    from homeassistant.components.http import HomeAssistantHTTP

    registered: list[object] = []
    real_register_view = HomeAssistantHTTP.register_view

    def spy(self, view):
        registered.append(view)
        return real_register_view(self, view)

    def ours() -> int:
        return sum(isinstance(v, Go2RTCWebRTCProxyView) for v in registered)

    with patch.object(HomeAssistantHTTP, "register_view", spy):
        entry = await _setup(hass, BASE_DATA)
        assert ours() == 1
        old = hass.data[DOMAIN][entry.entry_id]
        view = AudioWebSocketView(hass, old)
        assert view._coordinator is old

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {CONF_NUM_CAMERAS: 1, CONF_NUM_LOCKS: 2, CONF_LOCK_ADDRESSES: "20, 21",
             CONF_AUX_ADDRESSES: "20"},
        )
        await hass.async_block_till_done()  # scheduled reload

    new = hass.data[DOMAIN][entry.entry_id]
    assert new is not old
    assert ours() == 1  # not registered a second time on reload
    assert view._coordinator is new  # first-registered view follows the reload
