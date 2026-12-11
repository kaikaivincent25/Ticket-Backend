import os
from uuid import uuid4

from fastapi import FastAPI
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .routes import router
from .config import FLOWPASS_ALLOWED_ORIGINS
from .errors import http_exception_handler, unhandled_exception_handler, validation_exception_handler

app = FastAPI(title="FlowPass API", version="0.1.0")


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID") or str(uuid4())
    try:
        response = await call_next(request)
    except Exception as error:
        # ServerErrorMiddleware can re-raise an unhandled exception outside
        # CORSMiddleware. Build the same safe response here so browser clients
        # can actually read the error and its request reference.
        response = await unhandled_exception_handler(request, error)
        origin = request.headers.get("origin")
        if origin and origin in FLOWPASS_ALLOWED_ORIGINS:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Vary"] = "Origin"
    response.headers["X-Request-ID"] = request.state.request_id
    return response


app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=FLOWPASS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(router)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "flowpass-api"}


@app.get("/api/v1/auth/config")
async def auth_config() -> dict[str, str | bool]:
    configured = bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_ANON_KEY"))
    return {
        "supabase_configured": configured,
        "supabase_url": os.getenv("SUPABASE_URL", ""),
        "supabase_anon_key": os.getenv("SUPABASE_ANON_KEY", ""),
        "message": "Supabase authentication is ready." if configured else "Set Supabase variables before enabling authentication.",
    }
