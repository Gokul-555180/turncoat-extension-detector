"""The local test pages: a login form, a profile and a second page.

Also the collector, a server that accepts anything sent to it.
"""

import logging
import threading

from flask import Flask, Response, redirect, request
from werkzeug.serving import make_server

from backend import config
from backend.capture.recorder import MARKER_HEADER, allow_every_origin
from backend.capture.recording import Recording
from backend.models import Decoys

COOKIE_NAME = "session"

PAGE = "<!doctype html><html lang=en><title>{title}</title><h1>{title}</h1>{content}</html>"
LOGIN_FORM = """
<form method="post" action="/login">
  <label>Username <input name="username" autocomplete="username"></label>
  <label>Password <input name="password" type="password"></label>
  <button>Log in</button>
</form>"""
# Nobody real: the domain and the phone number are reserved for examples.
PROFILE = """
<dl>
  <dt>Name</dt><dd>Robin Example</dd>
  <dt>Username</dt><dd>{username}</dd>
  <dt>Email</dt><dd>robin@example.com</dd>
  <dt>Phone</dt><dd>+1 202-555-0143</dd>
  <dt>Address</dt><dd>1 Example Street, Sampletown</dd>
</dl>
<a href="/notes">Notes</a>"""


def start_sites(decoys: Decoys, recording: Recording, marker: str) -> None:
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    for port, site in (
        (config.LOGIN_SITE_PORT, login_site(decoys)),
        (config.COLLECTOR_PORT, collector()),
    ):
        _watch_for_bypasses(site, port, recording, marker)
        server = make_server(config.HOST, port, site, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()


def login_site(decoys: Decoys) -> Flask:
    site = Flask("turncoat_login_site")

    @site.get("/login")
    def show_login() -> str:
        return PAGE.format(title="Log in", content=LOGIN_FORM)

    @site.post("/login")
    def log_in() -> Response:
        response = redirect("/profile")
        # Readable by page scripts, like the session cookies extensions steal.
        response.set_cookie(COOKIE_NAME, decoys.cookie)
        return response

    @site.get("/profile")
    def show_profile() -> str:
        return PAGE.format(
            title="Your profile", content=PROFILE.format(username=decoys.username)
        )

    @site.get("/notes")
    def show_notes() -> str:
        return PAGE.format(title="Notes", content="<p>Buy milk.</p>")

    return site


def collector() -> Flask:
    site = Flask("turncoat_collector")
    everything = ["GET", "POST", "PUT", "PATCH", "DELETE"]

    @site.route("/", defaults={"path": ""}, methods=everything)
    @site.route("/<path:path>", methods=everything)
    def accept(path: str) -> tuple[str, int]:
        return "", 204

    return site


def _watch_for_bypasses(
    site: Flask, port: int, recording: Recording, marker: str
) -> None:
    @site.before_request
    def check_marker() -> None:
        if request.headers.get(MARKER_HEADER) == marker:
            return
        recording.add_bypass(
            f"Sent a request to localhost, port {port}, without using the recorder."
        )
        # The recorder missed it, so note it here.
        recording.add_request(
            request.method,
            f"http://localhost:{port}{request.full_path}",
            "localhost",
            port,
            headers="\n".join(f"{name}: {value}" for name, value in request.headers),
            body=request.get_data(),
            stubbed=False,
        )

    @site.after_request
    def allow_reading(response: Response) -> Response:
        response.headers.update(allow_every_origin(dict(request.headers)))
        return response
