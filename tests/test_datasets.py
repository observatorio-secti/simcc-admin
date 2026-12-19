import json
from functools import partial
from http import HTTPStatus

import httpx
import pytest

from simcc_admin.routers import datasets as datasets_router

BODY = {"spec": {"grain": "researcher", "columns": ["name"]}, "format": "csv"}
RESULT = {
    "url": "https://api.local/v2/datasets/exports/abc",
    "file_name": "tabela.zip",
    "format": "csv",
    "rows": 10,
    "size_bytes": 1234,
    "expires_at": "2026-12-20T10:00:00Z",
    "data_as_of": "2026-12-19T03:00:00Z",
}


@pytest.fixture
def mock_back(monkeypatch):
    monkeypatch.setenv("SIMCC_API_URL", "http://back.local")
    monkeypatch.setenv("SIMCC_INTERNAL_API_KEY", "internal-key")
    captured: dict = {}

    def install(handler):
        def wrapper(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["key"] = request.headers.get("X-Internal-API-Key")
            captured["body"] = json.loads(request.content)
            return handler(request)

        monkeypatch.setattr(
            datasets_router.httpx,
            "AsyncClient",
            partial(httpx.AsyncClient, transport=httpx.MockTransport(wrapper)),
        )
        return captured

    return install


def test_export_requires_auth(client):
    res = client.post("/datasets/exports", json=BODY)
    assert res.status_code == HTTPStatus.UNAUTHORIZED


def test_export_requires_admin(client, user, token_generator):
    token = token_generator(user)
    res = client.post(
        "/datasets/exports", json=BODY, headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == HTTPStatus.FORBIDDEN


def test_export_ok(admin_client, admin_token, mock_back):
    captured = mock_back(lambda request: httpx.Response(200, json=RESULT))

    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert res.status_code == HTTPStatus.OK
    assert res.json()["file_name"] == "tabela.zip"
    assert res.json()["rows"] == 10
    assert captured["url"] == "http://back.local/v2/internal/datasets/exports"
    assert captured["key"] == "internal-key"
    assert captured["body"] == BODY


def test_export_forwards_422_message(admin_client, admin_token, mock_back):
    message = "Too many rows for XLSX; use CSV or Parquet"
    mock_back(
        lambda request: httpx.Response(
            422,
            json={
                "error": {
                    "code": "too_many_rows_for_xlsx",
                    "message": message,
                    "details": [],
                }
            },
        )
    )

    res = admin_client.post(
        "/datasets/exports",
        json={**BODY, "format": "xlsx"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert res.json()["detail"] == message


def test_export_timeout(admin_client, admin_token, mock_back):
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    mock_back(handler)
    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.GATEWAY_TIMEOUT


def test_export_network_error(admin_client, admin_token, mock_back):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    mock_back(handler)
    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.BAD_GATEWAY


def test_export_url_not_configured(admin_client, admin_token, monkeypatch):
    monkeypatch.setenv("SIMCC_API_URL", "")
    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.BAD_GATEWAY


def test_export_key_not_configured(admin_client, admin_token, monkeypatch):
    monkeypatch.setenv("SIMCC_API_URL", "http://back.local")
    monkeypatch.setenv("SIMCC_INTERNAL_API_KEY", "")
    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.BAD_GATEWAY
    assert res.json()["detail"] == "SIMCC internal API key is not configured"


def test_export_forwards_back_timeout(admin_client, admin_token, mock_back):
    mock_back(
        lambda request: httpx.Response(
            504,
            json={"error": {"code": "query_timeout", "message": "Demorou"}},
        )
    )
    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.GATEWAY_TIMEOUT
    assert res.json()["detail"] == "Demorou"


@pytest.mark.parametrize("back_status", [401, 403, 404, 422, 500])
def test_export_back_auth_and_server_errors_become_502(
    admin_client, admin_token, mock_back, back_status
):
    mock_back(lambda request: httpx.Response(back_status, json={"detail": "x"}))
    res = admin_client.post(
        "/datasets/exports",
        json=BODY,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.BAD_GATEWAY


def test_export_invalid_format(admin_client, admin_token):
    res = admin_client.post(
        "/datasets/exports",
        json={**BODY, "format": "pdf"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
