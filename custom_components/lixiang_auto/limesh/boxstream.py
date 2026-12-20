"""Secret Handshake's boxstream over a socket (synchronous version).

Uses the Secret Handshake boxstream framing:
  * message header ciphertext is 34 bytes = secretbox(be16(len)+mac16[16])
  * body ciphertext is `length` bytes; its first 16 bytes are the MAC prefix
  * two nonce increments per message; nonce is a big-endian 24-byte counter
"""

from __future__ import annotations

import socket
import struct

from nacl.secret import SecretBox
from nacl.exceptions import CryptoError

HEADER_LENGTH = 34
MAX_SEGMENT_SIZE = 4 * 1024
ZERO_PLAINTEXT = b"\x00" * 18


def inc_nonce(nonce: bytes) -> bytes:
    n = (int.from_bytes(nonce, "big") + 1) % (1 << 192)
    return n.to_bytes(24, "big")


class BoxStreamWriter:
    def __init__(self, sock: socket.socket, key: bytes, nonce: bytes):
        self.sock = sock
        self.box = SecretBox(key)
        self.nonce = bytes(nonce)

    def write(self, data: bytes) -> None:
        assert data, "empty boxstream chunks are not valid (use close())"
        for i in range(0, len(data), MAX_SEGMENT_SIZE):
            chunk = data[i : i + MAX_SEGMENT_SIZE]
            body = self.box.encrypt(chunk, inc_nonce(self.nonce))[24:]
            header = struct.pack(">H", len(body) - 16) + body[:16]
            hdrbox = self.box.encrypt(header, self.nonce)[24:]
            self.sock.sendall(hdrbox + body[16:])
            self.nonce = inc_nonce(inc_nonce(self.nonce))

    def close(self) -> None:
        self.sock.sendall(self.box.encrypt(ZERO_PLAINTEXT, self.nonce)[24:])


class BoxStreamReader:
    def __init__(self, sock: socket.socket, key: bytes, nonce: bytes):
        self.sock = sock
        self.box = SecretBox(key)
        self.nonce = bytes(nonce)
        self.closed = False
        self.last_error = None
        self._pending = bytearray()
        self._header = None

    def _recv_exact(self, n: int) -> bytes | None:
        while len(self._pending) < n:
            b = self.sock.recv(n - len(self._pending))
            if not b:
                self.closed = True
                self.last_error = (
                    "truncated_body"
                    if self._header is not None
                    else "truncated_header"
                    if self._pending
                    else "tcp_eof"
                )
                return None
            self._pending.extend(b)
        data = bytes(self._pending)
        self._pending.clear()
        return data

    def read(self) -> bytes | None:
        if self.closed:
            return None
        if self._header is None:
            raw = self._recv_exact(HEADER_LENGTH)
            if raw is None:
                return None
            try:
                self._header = self.box.decrypt(raw, self.nonce)
            except CryptoError:
                self.closed = True
                self.last_error = "header_auth_failed"
                return None
        header = self._header
        if header == ZERO_PLAINTEXT:
            self.closed = True
            self.last_error = "peer_close"
            return None
        length = struct.unpack(">H", header[:2])[0]
        mac = header[2:]
        body = self._recv_exact(length)
        if body is None:
            return None
        try:
            plain = self.box.decrypt(mac + body, inc_nonce(self.nonce))
        except CryptoError:
            self.closed = True
            self.last_error = "body_auth_failed"
            return None
        self._header = None
        self.nonce = inc_nonce(inc_nonce(self.nonce))
        return plain
