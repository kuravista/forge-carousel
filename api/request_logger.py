"""Forge API — Request logging middleware.

Logs every HTTP request to the api_logs table in PostgreSQL.
Non-blocking: logging failures are silently swallowed to never crash the API.
"""
import time
import json

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

MAX_BODY_LOG = 10000  # 10KB cap — don't log huge payloads


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Intercepts every request/response cycle and persists a log row."""

    async def dispatch(self, request: Request, call_next):
        start = time.monotonic()

        # Extract request metadata
        method = request.method
        path = request.url.path
        source_ip = request.client.host if request.client else "unknown"
        api_key = request.headers.get("X-API-Key", "")
        api_key_prefix = (api_key[:8] + "...") if len(api_key) > 8 else api_key
        user_agent = request.headers.get("User-Agent", "")[:500]
        query_params = str(request.query_params) if request.query_params else None

        # Read & cache request body for POST/PUT/PATCH (so endpoint can still read it)
        raw_body = b""
        if method in ("POST", "PUT", "PATCH"):
            try:
                raw_body = await request.body()

                async def receive():
                    return {"type": "http.request", "body": raw_body, "more_body": False}

                request._receive = receive
            except Exception:
                raw_body = b""

        # Parse body for logging (truncate to MAX_BODY_LOG)
        request_body = None
        if raw_body:
            try:
                decoded = raw_body.decode("utf-8", errors="replace")[:MAX_BODY_LOG]
                request_body = decoded
            except Exception:
                request_body = f"<{len(raw_body)} bytes, undecodable>"

        # Process the request
        error_detail = None
        try:
            response = await call_next(request)
            status_code = response.status_code

            # Capture error detail from 4xx/5xx responses
            if status_code >= 400:
                try:
                    body = b"".join([chunk async for chunk in response.body_iterator])
                    response.body_iterator = _iterate_body(body)
                    try:
                        body_json = json.loads(body)
                        error_detail = str(body_json.get("detail", ""))[:1000]
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        error_detail = body.decode("utf-8", errors="replace")[:1000]
                except Exception:
                    pass
        except Exception as exc:
            status_code = 500
            error_detail = str(exc)[:1000]
            latency_ms = int((time.monotonic() - start) * 1000)
            _safe_log(method, path, status_code, source_ip, api_key_prefix,
                      latency_ms, user_agent, error_detail,
                      query_params, request_body)
            raise

        latency_ms = int((time.monotonic() - start) * 1000)

        _safe_log(method, path, status_code, source_ip, api_key_prefix,
                  latency_ms, user_agent, error_detail,
                  query_params, request_body)

        return response


async def _iterate_body(body: bytes):
    """Re-create an async body iterator from cached bytes."""
    yield body


def _safe_log(method, path, status_code, source_ip, api_key_prefix,
              latency_ms, user_agent, error, query_params, request_body):
    """Insert log row. Swallows all errors — never crashes the API."""
    try:
        from db import execute
        execute(
            """INSERT INTO api_logs
               (method, path, status_code, source_ip, api_key_prefix,
                latency_ms, user_agent, error, query_params, request_body)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (method, path, status_code, source_ip, api_key_prefix,
             latency_ms, user_agent, error, query_params, request_body),
        )
    except Exception:
        pass  # Logging is best-effort — never crash the request
