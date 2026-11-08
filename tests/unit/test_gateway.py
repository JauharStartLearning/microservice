import pytest
from fastapi import Depends

from app.core.gateway_auth import get_consumer, require_groups
from app.core.logging import consumer_id_context

URL = "/api/v1/products"


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({"X-Gateway-Secret": "wrong"}, 401, "GATEWAY_UNTRUSTED"),
        ({"X-Consumer-ID": ""}, 401, "UNAUTHORIZED"),
        ({"X-Anonymous-Consumer": "true"}, 401, "UNAUTHORIZED"),
        ({"X-Anonymous-Consumer": "maybe"}, 401, "GATEWAY_UNTRUSTED"),
        ({"X-Consumer-ID": "x" * 256}, 401, "GATEWAY_UNTRUSTED"),
        ({"X-Consumer-Groups": "products:read"}, 403, "FORBIDDEN"),
        ({"X-Consumer-Groups": ""}, 403, "FORBIDDEN"),
        ({"X-Consumer-Groups": "products:write-extra"}, 403, "FORBIDDEN"),
    ],
)
async def test_gateway_rejects_bad_identity(client, headers, payload, changes, status, code):
    response = await client.post(URL, headers={**headers, **changes}, json=payload)
    assert response.status_code == status
    assert response.json()["error_code"] == code


async def test_no_headers(client):
    response = await client.get(URL)
    assert response.status_code == 401
    assert response.json()["error_code"] == "GATEWAY_UNTRUSTED"


async def test_read_without_write_group(client, headers, payload):
    headers["X-Consumer-Groups"] = "products:read"
    assert (await client.get(URL, headers=headers)).status_code == 200
    assert (await client.post(URL, headers=headers, json=payload)).status_code == 403


async def test_valid_groups_and_header_fields(client, application, headers, payload):
    @application.get("/_consumer")
    async def identity(consumer=Depends(get_consumer)):
        assert consumer_id_context.get() == consumer.id
        return consumer

    response = await client.get(
        "/_consumer",
        headers={
            **headers,
            "X-Consumer-Groups": " products:write, products:read, products:write, ",
            "X-Consumer-Username": "writer",
            "X-Consumer-Custom-ID": "custom",
            "X-Credential-Identifier": "credential",
        },
    )
    data = response.json()
    assert data["groups"] == ["products:write", "products:read"]
    assert (data["username"], data["custom_id"], data["credential_id"]) == (
        "writer",
        "custom",
        "credential",
    )
    assert (await client.post(URL, headers=headers, json=payload)).status_code == 201
    assert consumer_id_context.get() is None


async def test_duplicate_identity_header(client, headers):
    response = await client.get(URL, headers=[*headers.items(), ("X-Consumer-ID", "attacker")])
    assert response.status_code == 401


async def test_dev_bypass(client, settings, payload):
    settings.auth_dev_bypass = True
    response = await client.post(URL, json=payload)
    assert response.status_code == 201
    assert response.json()["data"]["created_by"] == "local-developer"


async def test_optional_consumer_and_no_secret(client, settings, application):
    settings.gateway_shared_secret = None

    @application.get("/_optional")
    async def optional(consumer=Depends(get_consumer)):
        return {"consumer": consumer}

    assert (await client.get("/_optional")).json() == {"consumer": None}
    assert (await client.get(URL)).json()["error_code"] == "UNAUTHORIZED"


async def test_header_overrides(client, settings):
    settings.gateway_header_secret = "X-Trusted-Secret"
    settings.gateway_header_consumer_id = "X-Trusted-ID"
    response = await client.get(
        URL, headers={"X-Trusted-Secret": "test-gateway-secret", "X-Trusted-ID": "other"}
    )
    assert response.status_code == 200


async def test_all_requested_groups_required(client, application, headers):
    @application.get("/_groups", dependencies=[Depends(require_groups("products:write", "admin"))])
    async def restricted():
        return {"success": True}

    assert (await client.get("/_groups", headers=headers)).status_code == 403
    headers["X-Consumer-Groups"] += ",admin"
    assert (await client.get("/_groups", headers=headers)).status_code == 200


async def test_public_live_and_docs(client):
    assert (await client.get("/health/live")).json()["data"]["status"] == "alive"
    assert (await client.get("/docs")).status_code == 200
