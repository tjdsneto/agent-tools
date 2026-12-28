"""Several boards and panels poll the daemon at once. It must queue that burst, not drop part of it:
a dropped connection is a failed poll, and it left the concurrent tests in test_live_share.py failing at random."""
import socket
import threading

from agent_registry.daemon import make_daemon

BURST = 64


def test_a_burst_of_connections_is_queued_not_dropped(tmp_registry):
    server = make_daemon("127.0.0.1", 0)
    host, port = server.server_address
    socks: list[socket.socket] = []
    refused = 0
    serving = False
    try:
        # The server is not accepting yet, so every connection waits in the listen backlog.
        for _ in range(BURST):
            s = socket.socket()
            s.settimeout(2)
            try:
                s.connect((host, port))
                socks.append(s)
            except OSError:
                refused += 1
                s.close()
        assert refused == 0, f"{refused} of {BURST} connections refused before the daemon accepted"

        threading.Thread(target=server.serve_forever, daemon=True).start()
        serving = True
        answered = 0
        for s in socks:
            s.sendall(f"GET /api/health HTTP/1.0\r\nHost: {host}:{port}\r\n\r\n".encode())
            s.settimeout(10)
            if s.recv(64).split(b" ")[1:2] == [b"200"]:
                answered += 1
        assert answered == BURST
    finally:
        for s in socks:
            s.close()
        if serving:
            server.shutdown()
        server.server_close()
