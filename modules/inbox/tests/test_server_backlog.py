"""A page with many attachments asks for all of them at once. Both servers must queue that burst,
not refuse it: a refused connection is a 502 from Tailscale Serve and a picture that never shows."""
import socket
import threading

import pytest

from agent_inbox import frame, web
from limits import PATIENCE

BURST = 40


@pytest.mark.parametrize("make, path", [(frame.make_server, "/nothing"), (web.make_server, "/nothing")])
def test_a_burst_of_connections_is_queued_not_refused(make, path):
    server = make("127.0.0.1", 0)
    host, port = server.server_address
    socks: list[socket.socket] = []
    refused = 0
    serving = False
    try:
        # The server is not accepting yet, so every connection waits in the listen backlog.
        for _ in range(BURST):
            s = socket.socket()
            s.settimeout(PATIENCE)
            try:
                s.connect((host, port))
                socks.append(s)
            except OSError:
                refused += 1
                s.close()
        assert refused == 0, f"{refused} of {BURST} connections refused before the server accepted"

        threading.Thread(target=server.serve_forever, daemon=True).start()
        serving = True
        answered = 0
        for s in socks:
            s.sendall(f"GET {path} HTTP/1.0\r\nHost: {host}:{port}\r\n\r\n".encode())
            s.settimeout(PATIENCE)
            if s.recv(64).startswith(b"HTTP/1."):
                answered += 1
        assert answered == BURST
    finally:
        for s in socks:
            s.close()
        if serving:
            server.shutdown()
        server.server_close()
