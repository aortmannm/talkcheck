"""Thin routers: validate input, call services, return protocol models."""

from fastapi import Request
from fastapi.responses import JSONResponse

from .. import protocol as p
from ..i18n import text
from ..services import Services


class ApiProblem(Exception):
    """A route failing on purpose: answered as `ApiErrorBody`, English text from locales/en.json."""

    def __init__(self, status: int, code: p.ApiErrorCode):
        super().__init__(code)
        self.status, self.code = status, code


def problem_response(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiProblem)
    body = p.ApiErrorBody(detail=text(f"errors.api.{exc.code}"), code=exc.code)
    return JSONResponse(body.model_dump(), status_code=exc.status)


def get_services(request: Request) -> Services:
    return request.app.state.services


def report_or_404(services: Services, sid: str) -> dict:
    r = services.reports.load(sid)
    if r is None:
        raise ApiProblem(404, "not_found")
    return r
