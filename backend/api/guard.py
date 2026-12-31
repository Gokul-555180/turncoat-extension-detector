"""Keeps other websites away from this local server.

A page on any site can send requests to 127.0.0.1, and can point its own
domain name there. Checking Origin stops the first, checking Host the second.
"""

from flask import Flask, Response, request

from backend import config
from backend.api.errors import error_response

LOCAL_NAMES = ("127.0.0.1", "localhost")


def register_guard(app: Flask, port: int) -> None:
    hosts = {f"{name}:{port}" for name in LOCAL_NAMES}
    origins = {
        f"http://{name}:{allowed}"
        for name in LOCAL_NAMES
        for allowed in (port, config.FRONTEND_PORT)
    }

    @app.before_request
    def reject_outsiders() -> Response | None:
        if request.headers.get("Host", "").lower() not in hosts:
            return error_response(
                403, "forbidden_host", f"Open Turncoat at http://127.0.0.1:{port}."
            )
        # Browsers always send Origin with a cross-site upload. Tools such as
        # curl send none, and they are not a website.
        origin = request.headers.get("Origin")
        if origin is not None and origin not in origins:
            return error_response(
                403, "forbidden_origin", "Requests from other websites are not allowed."
            )
        return None
