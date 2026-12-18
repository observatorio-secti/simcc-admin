from http import HTTPStatus

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from simcc_admin.schemas import (
    DatasetExportRequest,
    DatasetExportResult,
    ErrorDetail,
)
from simcc_admin.security import AdminUser
from simcc_admin.settings import Settings

router = APIRouter(
    prefix="/datasets",
    tags=["datasets"],
    responses={
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
        422: {"model": ErrorDetail},
        502: {"model": ErrorDetail},
        504: {"model": ErrorDetail},
    },
)

EXPORT_TIMEOUT_SECONDS = 150.0
EXPORT_PATH = "/v2/internal/datasets/exports"


def _get_simcc_client() -> httpx.AsyncClient:
    current_settings = Settings()
    base_url = current_settings.SIMCC_API_URL.strip()
    if not base_url:
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail="SIMCC API URL is not configured",
        )

    return httpx.AsyncClient(
        base_url=base_url,
        headers={"X-Internal-API-Key": current_settings.SIMCC_INTERNAL_API_KEY},
        timeout=EXPORT_TIMEOUT_SECONDS,
    )


def _error_message(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])
    return None


@router.post(
    "/exports",
    response_model=DatasetExportResult,
    summary="Exporta uma tabela do construtor de tabelas",
)
async def export_dataset(
    payload: DatasetExportRequest,
    _: AdminUser,
) -> DatasetExportResult:
    try:
        async with _get_simcc_client() as client:
            response = await client.post(
                EXPORT_PATH, json=payload.model_dump(mode="json")
            )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=HTTPStatus.GATEWAY_TIMEOUT,
            detail="SIMCC API timed out",
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail=f"SIMCC API unavailable: {exc}",
        )

    status = response.status_code
    if status in (HTTPStatus.UNPROCESSABLE_ENTITY, HTTPStatus.NOT_FOUND):
        # A mensagem orienta o usuário (ex.: trocar XLSX por CSV/Parquet)
        raise HTTPException(
            status_code=status,
            detail=_error_message(response) or f"SIMCC API error ({status})",
        )

    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        # Nunca propagar 401/403 como se fosse sessão expirada no front
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail="SIMCC API rejected the internal API key; check SIMCC_INTERNAL_API_KEY",
        )

    if status >= 400:
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail=f"SIMCC API error ({status})",
        )

    try:
        return DatasetExportResult.model_validate(response.json())
    except ValueError, ValidationError:
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail="Unexpected response format from SIMCC API",
        )
