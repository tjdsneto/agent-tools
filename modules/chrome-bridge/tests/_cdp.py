"""Minimal Chrome DevTools Protocol client — stdlib only, test use.

Why this exists: Chrome 151 silently ignores `--load-extension`, so the only way to load
an unpacked extension for an automated test is CDP `Extensions.loadUnpacked`, and CDP
speaks WebSocket. This module has no third-party dependencies, so the ~40 lines of framing
below are the price of not adding one. It implements exactly what the test needs: a client
handshake, masked text frames out, unmasked frames in, ping/pong, and close.

Not a general WebSocket implementation. No permessage-deflate, no fragmented sends.
"""
import base64
import json
import os
import socket
import struct
import urllib.request


class CDPError(RuntimeError):
    pass


class WebSocket:
    def __init__(self, url, timeout=30):
        if not url.startswith("ws://"):
            raise CDPError(f"only ws:// supported, got {url}")
        rest = url[len("ws://"):]
        hostport, _, path = rest.partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        self.sock.settimeout(timeout)
        self._buf = b""
        key = base64.b64encode(os.urandom(16)).decode()
        self._send_raw(
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {hostport}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        head = self._read_until(b"\r\n\r\n")
        if b"101" not in head.split(b"\r\n")[0]:
            raise CDPError(f"handshake failed: {head.split(chr(13).encode())[0]!r}")

    # --- socket plumbing --------------------------------------------------
    def _send_raw(self, data):
        self.sock.sendall(data)

    def _read_until(self, marker):
        while marker not in self._buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise CDPError("connection closed during handshake")
            self._buf += chunk
        head, _, self._buf = self._buf.partition(marker)
        return head

    def _read_exactly(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise CDPError("connection closed mid-frame")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    # --- framing ----------------------------------------------------------
    def send_text(self, text):
        payload = text.encode("utf-8")
        header = bytearray([0x81])  # FIN + text
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 1 << 16:
            header.append(0x80 | 126)
            header += struct.pack(">H", length)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", length)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._send_raw(bytes(header) + masked)

    def recv_text(self):
        """Next text message, transparently answering pings and joining continuations."""
        chunks = []
        while True:
            b0, b1 = self._read_exactly(2)
            fin, opcode = b0 & 0x80, b0 & 0x0F
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read_exactly(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read_exactly(8))[0]
            masked = b1 & 0x80
            mask = self._read_exactly(4) if masked else b""
            data = self._read_exactly(length)
            if masked:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))

            if opcode == 0x8:
                raise CDPError("server closed the websocket")
            if opcode == 0x9:  # ping -> pong, same payload
                self._send_raw(bytes([0x8A, 0x80 | len(data)]) + os.urandom(4) + data)
                continue
            if opcode == 0xA:  # pong
                continue
            chunks.append(data)
            if fin:
                return b"".join(chunks).decode("utf-8")

    def close(self):
        try:
            self._send_raw(bytes([0x88, 0x80]) + os.urandom(4))
        except OSError:
            pass
        self.sock.close()


class CDP:
    """One connection to the browser target, with flat sessions for attached targets."""

    def __init__(self, debug_port, timeout=30):
        version = json.loads(
            urllib.request.urlopen(
                f"http://127.0.0.1:{debug_port}/json/version", timeout=10
            ).read()
        )
        self.ws = WebSocket(version["webSocketDebuggerUrl"], timeout=timeout)
        self._next_id = 0
        self.events = []

    def call(self, method, params=None, session_id=None):
        self._next_id += 1
        msg = {"id": self._next_id, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        self.ws.send_text(json.dumps(msg))
        while True:
            reply = json.loads(self.ws.recv_text())
            if reply.get("id") != self._next_id:
                # Events and other sessions' replies interleave; keep them for callers
                # that want to inspect what happened.
                self.events.append(reply)
                continue
            if "error" in reply:
                raise CDPError(f"{method}: {reply['error']}")
            return reply.get("result", {})

    def attach(self, target_id):
        return self.call(
            "Target.attachToTarget", {"targetId": target_id, "flatten": True}
        )["sessionId"]

    def targets(self):
        return self.call("Target.getTargets")["targetInfos"]

    def close(self):
        self.ws.close()
