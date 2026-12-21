"""Whether the inbox HTTP servers may serve the store.

Default is ready, so tests that start a server without `serve.run` keep working.
The live service clears this until the start-up id migration finishes.
"""
from __future__ import annotations

import threading

ready = threading.Event()
ready.set()
