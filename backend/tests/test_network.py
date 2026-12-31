"""Packets that reach the dead end are read correctly."""

import struct

import pytest

pytest.importorskip("pyroute2", reason="only used on Linux")

from backend.sandbox.network import Packet, parse_packet

IPV4, IPV6 = b"\x08\x00", b"\x86\xdd"


def ipv4(protocol, content, options=b""):
    first = 0x40 | (5 + len(options) // 4)
    header = bytes([first]) + bytes(8) + bytes([protocol]) + bytes(2)
    data = header + bytes(4) + bytes([192, 0, 2, 7]) + options + content
    return bytes(12) + IPV4 + data


def tcp(flags):
    return struct.pack("!HH", 5, 443) + bytes(9) + bytes([flags]) + bytes(6)


def udp(body):
    return struct.pack("!HHHH", 5, 3478, 8 + len(body), 0) + body


def test_connection_attempt():
    assert parse_packet(ipv4(6, tcp(0x02))) == Packet("TCP", "192.0.2.7", 443, b"")
    # Modern systems add two congestion flags to the first packet.
    assert parse_packet(ipv4(6, tcp(0xC2))) is not None
    assert parse_packet(ipv4(6, tcp(0x02), options=bytes(8))).port == 443


@pytest.mark.parametrize("flags", [0x12, 0x10, 0x04])
def test_other_tcp_packets_are_ignored(flags):
    assert parse_packet(ipv4(6, tcp(flags))) is None


def test_udp():
    assert parse_packet(ipv4(17, udp(b"hi"))) == Packet("UDP", "192.0.2.7", 3478, b"hi")


def test_ipv6():
    address = bytes.fromhex("20010db8") + bytes(11) + b"\x01"
    frame = bytes(12) + IPV6 + bytes(6) + bytes([17, 0]) + bytes(16) + address + udp(b"")
    assert parse_packet(frame) == Packet("UDP", "2001:db8::1", 3478, b"")


@pytest.mark.parametrize("frame", [b"", bytes(60), bytes(12) + IPV4, ipv4(2, b""), ipv4(6, b"")])
def test_anything_else_is_ignored(frame):
    assert parse_packet(frame) is None
