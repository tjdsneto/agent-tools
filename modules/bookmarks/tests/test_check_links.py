import pathlib, subprocess, json, threading
from http.server import HTTPServer, BaseHTTPRequestHandler
SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"

class H(BaseHTTPRequestHandler):
    def do_HEAD(self):
        code = 200 if self.path == "/ok" else 404
        self.send_response(code); self.end_headers()
    def do_GET(self):
        self.do_HEAD()
    def log_message(self, *a): pass

def test_classifies_ok_and_dead(tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    bm = {"roots": {"bookmark_bar": {"name": "Bookmarks bar", "type": "folder", "children": [
        {"type": "url", "name": "ok", "url": f"http://127.0.0.1:{port}/ok"},
        {"type": "url", "name": "dead", "url": f"http://127.0.0.1:{port}/missing"},
    ]}, "other": {"children": []}, "synced": {"children": []}}}
    src = tmp_path / "current.json"; src.write_text(json.dumps(bm))
    rep = tmp_path / "report.md"
    r = subprocess.run(["python3", str(SCRIPTS/"check-links.py"), str(src), str(rep)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    text = rep.read_text()
    assert "/missing" in text and "dead" in text.lower()
    assert "/ok" not in text  # healthy links are not listed
    srv.shutdown()


def test_connection_refused_is_unknown_not_dead(tmp_path):
    # Port 1 refuses connections -> transient/unreachable, must be flagged Unknown, not Dead.
    bm = {"roots": {"bookmark_bar": {"name": "Bookmarks bar", "type": "folder", "children": [
        {"type": "url", "name": "refused", "url": "http://127.0.0.1:1/x"},
    ]}, "other": {"children": []}, "synced": {"children": []}}}
    src = tmp_path / "current.json"; src.write_text(json.dumps(bm))
    rep = tmp_path / "report.md"
    r = subprocess.run(["python3", str(SCRIPTS/"check-links.py"), str(src), str(rep)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    text = rep.read_text()
    dead_section, _, unknown_section = text.partition("## Unknown")
    assert "/x" in unknown_section, f"refused URL should be in Unknown section:\n{text}"
    assert "/x" not in dead_section, f"refused URL must NOT be in Dead section:\n{text}"
