"""Response headers, request size limit and error bodies that do not repeat the input."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core import config

HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
FORM_OVERHEAD = 100_000  # multipart boundaries and headers around an upload


def harden(app: FastAPI):
    @app.middleware("http")
    async def protect(request: Request, call_next):
        response = None
        if request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length", "")
            if "chunked" in request.headers.get("transfer-encoding", "").lower():
                response = JSONResponse({"detail": "Send a Content-Length"}, 411)
            elif length.isdigit() and int(length) > config.MAX_UPLOAD_BYTES + FORM_OVERHEAD:
                response = JSONResponse({"detail": "Request is too large"}, 413)
        if response is None:
            response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        # the default reply repeats what was sent, which can be a password
        detail = [{k: e[k] for k in ("loc", "msg", "type") if k in e} for e in error.errors()]
        return JSONResponse({"detail": detail}, 422)
