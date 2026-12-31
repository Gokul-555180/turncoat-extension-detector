"""The recording proxy. It never forwards a request to the internet.

It runs inside the sandbox's private network, where the internet cannot be
reached anyway. Refusing to forward is a second, separate safeguard.
"""

import asyncio
import functools
import logging
import threading
from collections.abc import Callable
from pathlib import Path

from mitmproxy import connection, http, options
from mitmproxy.proxy.server_hooks import ServerConnectionHookData
from mitmproxy.tools.dump import DumpMaster
from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, CloseConnection, Ping, Request

from backend import config
from backend.capture.recording import TOO_MUCH, Recording

log = logging.getLogger(__name__)

START_TIMEOUT_SECONDS = 15
# Proves to the test sites that a request came through the recorder.
MARKER_HEADER = "X-Turncoat-Recorded"

SITE_PORTS = {config.LOGIN_SITE_PORT, config.COLLECTOR_PORT}


def allow_every_origin(request_headers: dict[str, str]) -> dict[str, str]:
    """Return CORS headers that accept any request.

    A refusal would make the browser hold back the real request, and the
    recording would then miss what the extension wanted to send.
    """
    asked = {name.lower(): value for name, value in request_headers.items()}
    return {
        "Access-Control-Allow-Origin": asked.get("origin", "*"),
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Methods": asked.get("access-control-request-method", "*"),
        "Access-Control-Allow-Headers": asked.get("access-control-request-headers", "*"),
        "Access-Control-Allow-Private-Network": "true",
    }


def _fails_the_run(hook: Callable) -> Callable:
    """mitmproxy only logs an error in a hook. Here it must end the run."""

    @functools.wraps(hook)
    def checked(self: "_Recorder", *args: object) -> None:
        try:
            hook(self, *args)
        except Exception:
            log.exception("The recorder failed")
            self.recording.fail("The recorder failed during the browser run.")

    return checked


class _Recorder:
    """The mitmproxy addon that records requests and answers them."""

    def __init__(
        self, recording: Recording, marker: str, own_checks: dict[str, threading.Event]
    ) -> None:
        self.recording = recording
        self.marker = marker
        self.own_checks = own_checks
        self.ready = threading.Event()
        self._unfinished: dict[str, http.HTTPFlow] = {}
        self._tunnels: dict[str, tuple[str, int]] = {}

    def running(self) -> None:
        self.ready.set()

    @_fails_the_run
    def http_connect(self, flow: http.HTTPFlow) -> None:
        self._tunnels[flow.client_conn.id] = (flow.request.host, flow.request.port)

    @_fails_the_run
    def client_disconnected(self, client: connection.Client) -> None:
        self._record_empty_tunnel(client.id)

    @_fails_the_run
    def requestheaders(self, flow: http.HTTPFlow) -> None:
        self._tunnels.pop(flow.client_conn.id, None)
        self._unfinished[flow.id] = flow

    @_fails_the_run
    def request(self, flow: http.HTTPFlow) -> None:
        self._unfinished.pop(flow.id, None)
        request = flow.request
        own_check = self.own_checks.get(request.url)
        if own_check:
            own_check.set()
        is_websocket = request.headers.get("upgrade", "").lower() == "websocket"
        to_site = (
            request.scheme == "http"
            and request.host in config.LOCAL_HOSTS
            and request.port in SITE_PORTS
            and not is_websocket
        )
        if not own_check:
            self._record(flow, is_websocket, stubbed=not to_site)
        if is_websocket:
            request.scheme = "http"
            request.host = config.HOST
            request.port = config.WEBSOCKET_SINK_PORT
        elif to_site:
            request.headers[MARKER_HEADER] = self.marker
        else:
            flow.response = http.Response.make(
                204, b"", allow_every_origin(dict(request.headers.items()))
            )

    @_fails_the_run
    def websocket_message(self, flow: http.HTTPFlow) -> None:
        message = flow.websocket.messages[-1]
        if message.from_client:
            url, host, port = flow.metadata["turncoat_target"]
            self.recording.add_request("MESSAGE", url, host, port, body=message.content)

    @_fails_the_run
    def error(self, flow: http.HTTPFlow) -> None:
        if self._unfinished.pop(flow.id, None):
            if "too large" in str(flow.error):
                self.recording.fail(TOO_MUCH)
            self._record(flow)

    @_fails_the_run
    def server_connect(self, data: ServerConnectionHookData) -> None:
        # Set first, so that nothing is forwarded if the check itself fails.
        data.server.error = "Turncoat never forwards requests"
        host, port = data.server.address[:2]
        if host in config.LOCAL_HOSTS and port in SITE_PORTS | {config.WEBSOCKET_SINK_PORT}:
            data.server.error = None

    def record_unfinished(self) -> None:
        for flow in self._unfinished.values():
            self._record(flow)
        for client_id in list(self._tunnels):
            self._record_empty_tunnel(client_id)

    def _record(
        self, flow: http.HTTPFlow, is_websocket: bool = False, stubbed: bool = True
    ) -> None:
        request = flow.request
        url = request.url
        if is_websocket:
            url = "ws" + url.removeprefix("http")
            flow.metadata["turncoat_target"] = (url, request.host, request.port)
        self.recording.add_request(
            request.method,
            url,
            request.host,
            request.port,
            headers="\n".join(f"{name}: {value}" for name, value in request.headers.items(True)),
            body=(request.get_content(strict=False) or b"") if request.raw_content else b"",
            stubbed=stubbed,
        )

    def _record_empty_tunnel(self, client_id: str) -> None:
        """Record a connection that was opened but never carried a web request."""
        if target := self._tunnels.pop(client_id, None):
            host, port = target
            if any(url.startswith(f"https://{host}/") for url in self.own_checks):
                return  # a spare connection for Turncoat's own test request
            self.recording.add_request("CONNECT", f"tunnel://{host}:{port}", host, port)


class TrafficRecorder:
    """Runs the proxy in its own thread."""

    def __init__(
        self,
        recording: Recording,
        certificate_dir: Path,
        marker: str,
        own_check_urls: tuple[str, ...],
    ) -> None:
        self.own_check_urls = own_check_urls
        self._own_checks = {url: threading.Event() for url in own_check_urls}
        self._addon = _Recorder(recording, marker, self._own_checks)
        self._certificate_dir = certificate_dir
        self._thread = threading.Thread(
            target=lambda: asyncio.run(self._run()), daemon=True
        )
        self._loop: asyncio.AbstractEventLoop | None = None
        self._master: DumpMaster | None = None

    @property
    def certificate(self) -> Path:
        """The certificate made for this run only. The browser must accept it."""
        return self._certificate_dir / "mitmproxy-ca-cert.pem"

    def start(self) -> None:
        """Start the proxy and return once it is ready for requests."""
        self._thread.start()
        if not self._addon.ready.wait(START_TIMEOUT_SECONDS):
            raise RuntimeError("The recording proxy did not start")

    def is_running(self) -> bool:
        return self._thread.is_alive()

    def saw_own_checks(self, timeout: float) -> bool:
        """Say whether Turncoat's own test requests arrived here."""
        return all(event.wait(timeout) for event in self._own_checks.values())

    def stop(self) -> None:
        """Stop the proxy and record any request that never finished."""
        self._loop.call_soon_threadsafe(self._master.shutdown)
        self._thread.join(START_TIMEOUT_SECONDS)
        self._addon.record_unfinished()

    async def _run(self) -> None:
        self._loop = asyncio.get_running_loop()
        await asyncio.start_server(
            _answer_websocket, config.HOST, config.WEBSOCKET_SINK_PORT
        )
        self._master = DumpMaster(
            options.Options(
                listen_host=config.HOST,
                listen_port=config.PROXY_PORT,
                confdir=str(self._certificate_dir),
            ),
            with_termlog=False,
            with_dumper=False,
        )
        self._master.options.update(
            connection_strategy="lazy",  # answer outside requests without connecting
            upstream_cert=False,
            rawtcp=True,
            onboarding=False,
            http2=False,
            body_size_limit=str(config.MAX_RECORDED_BYTES),
        )
        self._master.addons.add(self._addon)
        await self._master.run()


async def _answer_websocket(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    """Accept a WebSocket and stay silent, so the extension sends its messages."""
    socket = WSConnection(ConnectionType.SERVER)
    while data := await reader.read(65536):
        socket.receive_data(data)
        for event in socket.events():
            if isinstance(event, Request):
                writer.write(socket.send(AcceptConnection()))
            elif isinstance(event, (CloseConnection, Ping)):
                writer.write(socket.send(event.response()))
    writer.close()
