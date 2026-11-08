from uuid import uuid7

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException

from app.shared.exceptions import BadRequest, ErrorDetail

URL = "/api/v1/products"


async def test_api_envelope_and_partial_update(client, headers, payload):
    response = await client.post(URL + "/", headers=headers, json=payload)
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"success", "message", "data", "meta"}
    assert body["success"] is True and body["meta"] is None
    product_id = body["data"]["public_id"]
    assert body["data"]["price"] == "12.50"
    assert "id" not in body["data"]
    response = await client.patch(URL + "/" + product_id, headers=headers, json={"stock": 0})
    assert response.json()["data"]["stock"] == 0
    assert response.json()["data"]["price"] == "12.50"
    response = await client.get(URL + "/", headers=headers, params={"size": 1})
    assert response.json()["meta"] == {"page": 1, "size": 1, "total": 1, "total_pages": 1}
    response = await client.delete(URL + "/" + product_id, headers=headers)
    assert response.status_code == 200 and response.json()["data"] is None
    assert (await client.get(URL + "/" + product_id, headers=headers)).status_code == 404


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("price", "-1"),
        ("price", "NaN"),
        ("price", "1.001"),
        ("price", 12.5),
        ("price", "10000000000.00"),
        ("stock", -1),
        ("stock", 2147483648),
        ("name", " "),
        ("sku", "x" * 65),
    ],
)
async def test_validation_envelope(client, headers, payload, field, value):
    response = await client.post(URL, headers=headers, json={**payload, field: value})
    body = response.json()
    assert response.status_code == 422
    assert body["error_code"] == "VALIDATION_ERROR"
    assert body["errors"][0]["field"] == field
    assert set(body["errors"][0]) == {"field", "message", "code"}
    assert body["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("field", ["price", "stock", "name", "sku", "is_active"])
async def test_patch_cannot_null_required_column(client, headers, payload, field):
    product_id = (await client.post(URL, headers=headers, json=payload)).json()["data"]["public_id"]
    response = await client.patch(URL + "/" + product_id, headers=headers, json={field: None})
    assert response.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"size": 101},
        {"sort": "id; DROP TABLE products"},
        {"min_price": "10", "max_price": "5"},
        {"extra": "no"},
    ],
)
async def test_invalid_query(client, headers, params):
    response = await client.get(URL, headers=headers, params=params)
    assert response.status_code == 422
    assert all(not item["field"].startswith("query.") for item in response.json()["errors"])


async def test_404_409_and_405(client, headers, payload):
    missing = await client.get(URL + "/" + str(uuid7()), headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "PRODUCT_NOT_FOUND"
    await client.post(URL, headers=headers, json=payload)
    duplicate = await client.post(URL, headers=headers, json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error_code"] == "SKU_ALREADY_EXISTS"
    assert (await client.get("/missing")).json()["error_code"] == "HTTP_404"
    assert (await client.put(URL, headers=headers)).json()["error_code"] == "HTTP_405"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (RuntimeError("private-stack-detail"), 500, "INTERNAL_ERROR"),
        (IntegrityError("hidden SQL", {}, Exception(1062, "hidden value")), 409, "DUPLICATE_ENTRY"),
        (IntegrityError("hidden SQL", {}, Exception(1451, "hidden value")), 409, "FK_VIOLATION"),
        (IntegrityError("hidden SQL", {}, Exception(1452, "hidden value")), 409, "FK_VIOLATION"),
        (IntegrityError("hidden SQL", {}, Exception(4025, "hidden value")), 500, "INTERNAL_ERROR"),
        (OperationalError("hidden SQL", {}, Exception("hidden value")), 503, "DB_UNAVAILABLE"),
        (
            HTTPException(401, "Authenticate", headers={"WWW-Authenticate": "Bearer"}),
            401,
            "HTTP_401",
        ),
        (
            BadRequest("Invalid operation", errors=[ErrorDetail("x", "bad", "custom")]),
            400,
            "BAD_REQUEST",
        ),
    ],
)
async def test_error_handlers_preserve_envelope(client, application, error, status, code):
    @application.get("/_error")
    async def broken():
        raise error

    response = await client.get("/_error", headers={"X-Request-ID": "error-test"})
    assert response.status_code == status
    assert response.json()["error_code"] == code
    assert response.json()["request_id"] == response.headers["X-Request-ID"] == "error-test"
    assert response.json()["success"] is False
    assert "hidden" not in response.text and "private-stack-detail" not in response.text
    if isinstance(error, HTTPException):
        assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_openapi_envelopes(client):
    document = (await client.get("/openapi.json")).json()
    operation = document["paths"][URL]["post"]
    assert {"400", "401", "403", "404", "409", "422", "500", "503"} <= operation["responses"].keys()
    schema = operation["responses"]["201"]["content"]["application/json"]["schema"]
    assert "ApiResponse" in schema["$ref"]
    assert "ProductOut" in schema["$ref"]
