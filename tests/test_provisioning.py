"""Provisioning with a SIP account longer than 64 characters (issue #7)."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from cryptography import x509
from cryptography.x509.oid import NameOID

from custom_components.bticino_hometouch.bticino_api import BticinoApi

DOMAIN_PART = "1234567.bs.iotleg.com"


def _account(email: str) -> str:
    return f"{email.replace('@', '-').replace('.', '-')}-0123456789AB@{DOMAIN_PART}"


@pytest.mark.parametrize("reuse", [True, False])
@pytest.mark.parametrize(
    "email", ["user@example.com", "a.very.long.first.and.last.name@example.com"]
)
async def test_certificate_request_uses_full_account(email: str, reuse: bool) -> None:
    account = _account(email)
    user = {
        "DeviceName": "HomeAssistant", "SipAccount": account,
        "SipPassword": "p", "IdDevice": "0123456789AB",
    }
    api = BticinoApi(email, "x", prj_name="C3X")
    sign = AsyncMock(return_value=(b"cert", b"ca", datetime(2099, 1, 1, tzinfo=timezone.utc)))
    create = AsyncMock(return_value=True)
    with (
        patch.object(api, "login", AsyncMock()),
        patch.object(api, "get_plants", AsyncMock(return_value=[{"PlantId": 1}])),
        patch.object(api, "get_gateways", AsyncMock(return_value=[{"GatewayId": 1234567}])),
        patch.object(api, "get_sip_users", AsyncMock(side_effect=[[user] if reuse else [], [user]])),
        patch.object(api, "create_sip_user", create),
        patch.object(api, "request_certificate", sign),
        patch("custom_components.bticino_hometouch.bticino_api.secrets.token_hex",
              return_value="0123456789ab"),
    ):
        result = await api.provision_device(device_name="HomeAssistant")

    # A client left behind by a failed attempt is reused, not duplicated
    assert create.await_count == (0 if reuse else 1)
    assert result.sip_account == account
    common_name, csr_text = sign.await_args.args
    assert common_name == account
    header, footer = "-----BEGIN CERTIFICATE REQUEST-----", "-----END CERTIFICATE REQUEST-----"
    body = csr_text.replace(header, "").replace(footer, "").split()
    csr = x509.load_pem_x509_csr("\n".join([header, *body, footer, ""]).encode())
    assert csr.is_signature_valid
    assert csr.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == account
