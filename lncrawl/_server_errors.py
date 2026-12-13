"""Server-only error types that depend on FastAPI.

Split out of :mod:`lncrawl.exceptions` so that importing the crawler-level
exceptions (``LNException``, ``ScraperErrorGroup`` …) on the CLI path does not
drag in FastAPI. These names remain importable from ``lncrawl.exceptions`` via
its module-level ``__getattr__``; the server imports FastAPI regardless.
"""

import logging
import traceback
from typing import Any, Callable, Generic, Optional, TypeVar

from fastapi import HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .exceptions import LNException

E = TypeVar("E", bound=BaseException)


class ServerError(HTTPException, LNException):
    def __init__(self, _status=400, *args, **kwargs) -> None:
        self.extra: Optional[str] = None
        super().__init__(_status, *args, **kwargs)

    def with_extra(self, extra: Any) -> "ServerError":
        self.extra = str(extra).strip()
        return self

    def __str__(self) -> str:
        error = f"Error({self.status_code}): {self.detail}"
        if self.extra:
            error += f" [{self.extra}]"
        return error

    def format(self, with_stack=False) -> str:
        stack = ""
        if with_stack:
            lines = traceback.format_exception(
                type(self),
                self,
                self.__traceback__,
                chain=True,
            )
            stack = "".join(lines)
        return f"{self}\n{stack}".strip()

    def to_response(self):
        return JSONResponse(
            status_code=self.status_code,
            headers=self.headers,
            content={
                "error": self.detail,
                "detail": self.extra,
            },
        )


class _E(Generic[E]):
    __slots__ = ("_factory", "_args", "_kwargs")

    def __init__(self, factory: Callable[..., E], *args: Any, **kwargs: Any) -> None:
        self._factory = factory
        self._args = args
        self._kwargs = kwargs

    def __get__(self, obj: Any, objtype: Any = None) -> E:
        return self._factory(*self._args, **self._kwargs)


def _se(*args: Any, **kwargs: Any):
    return _E(ServerError, *args, **kwargs)


class ServerErrors:
    forbidden = _se(
        status.HTTP_403_FORBIDDEN,
        "Forbidden",
    )
    not_found = _se(
        status.HTTP_404_NOT_FOUND,
        "Not Found",
    )
    unauthorized = _se(
        status.HTTP_401_UNAUTHORIZED,
        "Unauthorized",
        headers={"WWW-Authenticate": "Bearer"},
    )
    rate_limit = _se(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Too Many Requests",
    )
    server_error = _se(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "Internal Server Error",
    )
    service_unavailable = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Service Unavailable",
    )

    wrong_otp = _se(
        status.HTTP_403_FORBIDDEN,
        "Wrong OTP",
    )
    token_invalid = _se(
        status.HTTP_401_UNAUTHORIZED,
        "Invalid token",
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )
    token_expired = _se(
        status.HTTP_401_UNAUTHORIZED,
        "Token expired",
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )
    inactive_user = _se(
        status.HTTP_403_FORBIDDEN,
        "User is inactive",
    )
    user_exists = _se(
        status.HTTP_409_CONFLICT,
        "User already exists",
    )
    email_not_verified = _se(
        status.HTTP_401_UNAUTHORIZED,
        "Email is not verified",
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )
    email_already_verified = _se(
        status.HTTP_409_CONFLICT,
        "Email is already verified",
    )
    can_not_delete_self = _se(
        status.HTTP_403_FORBIDDEN,
        "You are not allowed to delete your own account",
    )
    full_novel_not_allowed = _se(
        status.HTTP_403_FORBIDDEN,
        "Full novel is not allowed for this user",
    )
    tier_not_allowed = _se(
        status.HTTP_403_FORBIDDEN,
        "This feature is not available for your tier",
    )
    translation_disabled = _se(
        status.HTTP_403_FORBIDDEN,
        "Translation is currently disabled",
    )
    translation_source_not_chinese = _se(
        status.HTTP_400_BAD_REQUEST,
        "Translation is only available for Chinese novels",
    )
    translation_target_not_english = _se(
        status.HTTP_400_BAD_REQUEST,
        "Translation is only available into English",
    )
    job_limit_reached = _se(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Active job limit reached for your tier",
    )
    search_job_limit_reached = _se(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Search job limit reached for your tier",
    )
    library_limit_reached = _se(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Library limit reached for your tier",
    )
    novel_limit_reached = _se(
        ServerError,
        status.HTTP_429_TOO_MANY_REQUESTS,
        "Novel limit per library reached for your tier",
    )

    no_such_user = _se(
        status.HTTP_404_NOT_FOUND,
        "No such user",
    )
    no_such_job = _se(
        status.HTTP_404_NOT_FOUND,
        "No such job",
    )
    no_such_file = _se(
        status.HTTP_404_NOT_FOUND,
        "No such file",
    )
    no_such_novel = _se(
        status.HTTP_404_NOT_FOUND,
        "No such novel",
    )
    glossary_too_large = _se(
        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        "Glossary is too large",
    )
    glossary_conflict = _se(
        status.HTTP_409_CONFLICT,
        "Glossary changed since it was loaded",
    )
    no_such_term = _se(
        status.HTTP_404_NOT_FOUND,
        "No such glossary term",
    )
    no_such_tag = _se(
        status.HTTP_404_NOT_FOUND,
        "No such tag",
    )
    no_such_library = _se(
        status.HTTP_404_NOT_FOUND,
        "No such library",
    )
    no_such_secret = _se(
        status.HTTP_404_NOT_FOUND,
        "No such secret",
    )
    no_such_volume = _se(
        status.HTTP_404_NOT_FOUND,
        "No such volume",
    )
    no_such_chapter = _se(
        status.HTTP_404_NOT_FOUND,
        "No such chapter",
    )
    no_such_artifact = _se(
        status.HTTP_404_NOT_FOUND,
        "No such artifact",
    )
    no_such_summary = _se(
        status.HTTP_404_NOT_FOUND,
        "No such summary",
    )
    no_summaries = _se(
        status.HTTP_404_NOT_FOUND,
        "No summaries to export",
    )
    no_artifact_file = _se(
        status.HTTP_404_NOT_FOUND,
        "Artifact file not available",
    )
    no_novel_title = _se(
        status.HTTP_404_NOT_FOUND,
        "Novel has no title",
    )
    no_chapters = _se(
        status.HTTP_404_NOT_FOUND,
        "No chapters found",
    )
    no_volumes = _se(
        status.HTTP_404_NOT_FOUND,
        "No volumes found",
    )
    no_epub_file = _se(
        status.HTTP_404_NOT_FOUND,
        "No EPub file found",
    )

    invalid_url = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid URL",
    )
    invalid_request = _se(
        status.HTTP_400_BAD_REQUEST,
        "Invalid request",
    )
    invalid_input = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid input",
    )
    no_chapters_to_download = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "No chapters to download",
    )
    no_novels_to_download = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "No novels to download",
    )
    no_volumes_to_download = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "No volumes to download",
    )
    no_artifacts_to_create = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "No artifacts to create",
    )
    sort_column_is_none = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "No such field to sort by",
    )
    duplicate_output_format = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Duplicate formats are not allowed",
    )
    invalid_image_response = _se(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid image response",
    )

    translation_failure = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Translation Failure",
    )
    translation_service_unavailable = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Translator service is not reachable",
    )
    translation_quota_exhausted = _se(
        ServerError,
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "All translation engines are quota-exhausted",
    )
    unable_to_resume_job = _se(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "Unable to resume Job",
    )
    smtp_server_unavailable = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "SMTP server is not available",
    )
    smtp_server_login_fail = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Failed to login to SMTP server",
    )
    imap_server_unavailable = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "IMAP server is not available",
    )
    imap_server_login_fail = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Failed to login to IMAP server",
    )
    email_send_failure = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Failed to send email",
    )
    acquire_lock = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Failed to acquire lock",
    )
    failed_creating_artifact = _se(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "Failed to create artifact",
    )
    format_not_available = _se(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "The output format is not available",
    )
    host_rejected = _se(
        status.HTTP_502_BAD_GATEWAY,
        "The requested domain is rejected",
    )
    source_not_loaded = _se(
        status.HTTP_501_NOT_IMPLEMENTED,
        "Sources are not loaded",
    )
    no_crawler = _se(
        status.HTTP_501_NOT_IMPLEMENTED,
        "No crawler found for the domain",
    )
    crawler_test_failure = _se(
        status.HTTP_417_EXPECTATION_FAILED,
        "Crawler test failed",
    )
    search_not_supported = _se(
        status.HTTP_501_NOT_IMPLEMENTED,
        "Search is not implemented for the source",
    )


logger = logging.getLogger(__name__)


def get_exception_handlers():
    def server_error_handler(req: Request, err: ServerError):
        return err.to_response()

    def http_exception_handler(req: Request, err: HTTPException):
        # 4xx is the client's mistake, not a server fault: no traceback in the
        # log, and one envelope (`error` string + optional `detail`) for every
        # handler so the SPA never has to guess which shape it got.
        detail = err.detail
        if isinstance(detail, str):
            error = detail
            extra = None
        else:
            error = "Invalid request" if err.status_code < 500 else "Internal Server Error"
            extra = detail
        if err.status_code >= 500:
            logger.error("%s %s: %r", req.method, req.url.path, err, exc_info=True)
        else:
            logger.warning("%s %s -> %s: %s", req.method, req.url.path, err.status_code, error)
        return JSONResponse(
            status_code=err.status_code,
            content={"error": error, "detail": extra},
            headers=err.headers,
        )

    def validation_exception_handler(req: Request, err: RequestValidationError):
        # FastAPI's validation path bypasses HTTPException; normalize it to the
        # same `{error, detail}` envelope as every other 4xx.
        logger.warning("%s %s -> 422: request validation", req.method, req.url.path)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"error": "Invalid request", "detail": jsonable_encoder(err.errors())},
        )

    def general_exception_handler(req: Request, err: Exception):
        logger.error("%s %s: %r", req.method, req.url.path, err, exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": "Internal Server Error", "detail": None},
        )

    return {
        ServerError: server_error_handler,
        RequestValidationError: validation_exception_handler,
        HTTPException: http_exception_handler,
        Exception: general_exception_handler,
    }
