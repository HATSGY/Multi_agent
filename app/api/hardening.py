"""Response headers, request size limit and error bodies that do not repeat the input."""
import logging
import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import ops
from app.core import config
from app.core.logs import REQUEST_ID

HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
FORM_OVERHEAD = 100_000  # multipart boundaries and headers around an upload
SAFE_ID = re.compile(r"[A-Za-z0-9-]{1,64}")
log = logging.getLogger("api")


def harden(app: FastAPI):
    @app.middleware("http")
    async def protect(request: Request, call_next):
        sent = request.headers.get("x-request-id", "")
        request_id = sent if SAFE_ID.fullmatch(sent) else uuid.uuid4().hex
        REQUEST_ID.set(request_id)
        started = time.perf_counter()
        response = None
        if request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length", "")
            if "chunked" in request.headers.get("transfer-encoding", "").lower():
                response = JSONResponse({"detail": "Send a Content-Length"}, 411)
            elif length.isdigit() and int(length) > config.MAX_UPLOAD_BYTES + FORM_OVERHEAD:
                response = JSONResponse({"detail": "Request is too large"}, 413)
        if response is None:
            try:
                response = await call_next(request)
            except Exception:
                ops.requests[500] += 1
                raise
        response.headers.update(HEADERS)
        response.headers["X-Request-ID"] = request_id
        ops.requests[response.status_code] += 1
        # the path only: a query string could carry something private
        log.info("request %s %s %s %.3fs", request.method, request.url.path,
                 response.status_code, time.perf_counter() - started)
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        # the default reply repeats what was sent, which can be a password
        detail = [{k: e[k] for k in ("loc", "msg", "type") if k in e} for e in error.errors()]
        return JSONResponse({"detail": detail}, 422)
