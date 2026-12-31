"""A private network without a way out, and a record of what tried to leave.

The browser's normal requests go to the recording proxy. Anything that does not
use the proxy, such as WebRTC, ends up here: a cable whose other end is
connected to nothing. Turncoat reads that end, so attempts are still recorded.

Only works inside the private network that wall.py runs in.
"""

import ipaddress
import logging
import socket
import struct
import threading
from dataclasses import dataclass
from pathlib import Path

from mitmproxy.dns import DNSMessage, ResourceRecord
from pyroute2 import IPRoute, NetlinkError

from backend.capture.recording import Recording

log = logging.getLogger(__name__)

NEAR_END, FAR_END = "out0", "sink0"
NO_SUCH_COMPUTER = "02:00:00:00:00:02"
PERMANENT = 0x80  # never look the neighbour up, because nobody would answer
NO_ADDRESS_CHECK = 0x02  # use an IPv6 address at once
# Made-up addresses for host names, from a range reserved for tests.
FAKE_ADDRESSES = ipaddress.ip_network("198.18.0.0/15")

TCP, UDP = 6, 17


@dataclass(frozen=True)
class Packet:
    method: str  # TCP or UDP
    address: str
    port: int
    body: bytes


def build_dead_end() -> None:
    """Create the network: this computer, and a route that leads nowhere."""
    with IPRoute() as ip:
        ip.link("set", index=_index(ip, "lo"), state="up")
        ip.link("add", ifname=NEAR_END, kind="veth", peer=FAR_END)
        for name in (NEAR_END, FAR_END):
            ip.link("set", index=_index(ip, name), state="up")
        near = _index(ip, NEAR_END)
        _add_route(ip, near, "10.9.9.1", "10.9.9.2", 24)
        try:
            _add_route(ip, near, "fd00::1", "fd00::2", 64, flags=NO_ADDRESS_CHECK)
        except (NetlinkError, OSError):
            # Without IPv6 on this computer, such connections fail at once.
            log.info("IPv6 is not available")


def _index(ip: IPRoute, name: str) -> int:
    return ip.link_lookup(ifname=name)[0]


def _add_route(
    ip: IPRoute, link: int, address: str, gateway: str, prefix: int, **options: int
) -> None:
    ip.addr("add", index=link, address=address, prefixlen=prefix, **options)
    ip.neigh("add", dst=gateway, lladdr=NO_SUCH_COMPUTER, ifindex=link, state=PERMANENT)
    ip.route("add", dst="default", gateway=gateway, oif=link)


def parse_packet(frame: bytes) -> Packet | None:
    """Read a UDP packet or the start of a TCP connection. Ignore the rest."""
    kind, data = frame[12:14], frame[14:]
    if kind == b"\x08\x00" and len(data) >= 20:
        protocol, address = data[9], str(ipaddress.IPv4Address(data[16:20]))
        content = data[(data[0] & 15) * 4 :]
    elif kind == b"\x86\xdd" and len(data) >= 40:
        protocol, address = data[6], str(ipaddress.IPv6Address(data[24:40]))
        content = data[40:]
    else:
        return None
    if protocol == UDP and len(content) >= 8:
        port = struct.unpack("!H", content[2:4])[0]
        return Packet("UDP", address, port, content[8:])
    # Only the first packet: "connect" set, "acknowledge" not set.
    if protocol == TCP and len(content) >= 20 and content[13] & 0x12 == 0x02:
        return Packet("TCP", address, struct.unpack("!H", content[2:4])[0], b"")
    return None


class DeadEnd:
    """Records everything that tried to leave without using the proxy."""

    def __init__(self, recording: Recording) -> None:
        self._recording = recording
        self._names: dict[str, str] = {}
        self._addresses: dict[str, str] = {}
        self._connections: set[tuple[str, int]] = set()

    def start(self) -> None:
        names = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        names.bind(("127.0.0.1", 53))
        cable = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(3))
        cable.bind((FAR_END, 0))
        for task, source in ((self._answer_names, names), (self._watch_cable, cable)):
            threading.Thread(target=self._forever, args=(task, source), daemon=True).start()

    def _forever(self, task, source: socket.socket) -> None:
        while True:
            try:
                task(source)
            except Exception:
                log.exception("Watching the dead end failed")
                self._recording.fail("Turncoat could not watch the blocked network.")
                return

    def _answer_names(self, server: socket.socket) -> None:
        """Answer one name lookup with a made-up address, and record the name."""
        data, client = server.recvfrom(65535)
        try:
            query = DNSMessage.unpack(data)
            question = query.question
        except (ValueError, struct.error):
            question = None
        if question is None:
            self._recording.add_request("DNS", "dns://unreadable", "unreadable", 53, body=data)
            return
        name = question.name.rstrip(".").lower()
        if name not in self._addresses:
            address = str(FAKE_ADDRESSES[len(self._addresses) + 1])
            self._addresses[name] = address
            self._names[address] = name
            self._recording.add_request("DNS", f"dns://{name}", name, 53)
        answers = (
            [ResourceRecord.A(question.name, ipaddress.IPv4Address(self._addresses[name]))]
            if question.type == 1  # an IPv4 address
            else []
        )
        server.sendto(query.succeed(answers).packed, client)

    def _watch_cable(self, cable: socket.socket) -> None:
        packet = parse_packet(cable.recv(65535))
        if packet is None:
            return
        host = self._names.get(packet.address, packet.address)
        if packet.method == "TCP":
            # Refused connections are tried again and again, so note each once.
            if (host, packet.port) in self._connections:
                return
            self._connections.add((host, packet.port))
            self._recording.add_bypass(
                f"Connected to {host}, port {packet.port}, without using the recorder."
                " The connection was blocked."
            )
        shown = f"[{host}]" if ":" in host else host
        self._recording.add_request(
            packet.method,
            f"{packet.method.lower()}://{shown}:{packet.port}",
            host,
            packet.port,
            body=packet.body,
        )


def write_name_settings(path: Path) -> None:
    path.write_text("nameserver 127.0.0.1\noptions timeout:2 attempts:1\n")
