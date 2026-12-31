"""Every error has the same JSON shape. See docs/API.md."""

from flask import Flask, Response, jsonify
from werkzeug.exceptions import HTTPException

from backend.integrity.errors import RejectedUpload, RejectionCode

HTTP_CODES = {
    400: "invalid_request",
    404: "not_found",
    405: "method_not_allowed",
    413: "too_large",
    500: "internal_error",
}


def error_response(status: int, code: str, message: str) -> Response:
    response = jsonify(error={"code": code, "message": message})
    response.status_code = status
    return response


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(RejectedUpload)
    def rejected(error: RejectedUpload) -> Response:
        status = 413 if error.code == RejectionCode.TOO_LARGE else 400
        return error_response(status, error.code, error.message)

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> Response:
        status = error.code or 500
        code = HTTP_CODES.get(status, "request_failed")
        return error_response(status, code, error.description or error.name)
