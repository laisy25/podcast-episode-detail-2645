"""统一错误体。

小程序端按 code 做提示文案映射，不用解析 message，所以 code 一旦发布就不再改。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

EPISODE_UNAVAILABLE = "EPISODE_UNAVAILABLE"
INVALID_REQUEST = "INVALID_REQUEST"
INTERNAL_ERROR = "INTERNAL_ERROR"


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, detail: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.detail = detail


def episode_unavailable(message: str = "节目不可用") -> ApiError:
    """未发布 / 已下架 / 已归档 / 不存在，一律 404 同一个 code。

    不复用 404 not found 的语义差异，避免通过错误码探测「这个 slug 存在但没上架」。
    """
    return ApiError(404, EPISODE_UNAVAILABLE, message)


def error_body(code: str, message: str, request_id: str | None = None, detail: Any = None) -> dict:
    body: dict[str, Any] = {"code": code, "message": message}
    if request_id:
        body["request_id"] = request_id
    if detail is not None:
        body["detail"] = detail
    return body


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message, detail=exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_body(INVALID_REQUEST, "请求参数不合法", detail=exc.errors()),
        )
