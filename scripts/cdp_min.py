"""A minimal Chrome DevTools Protocol client (standard library only) for driving headless Edge / Chrome.

Used by ``tests/dashboard_stub/test_page.py`` and ``scripts/screenshot_stub.py``: a page with an open server-sent-events
connection never goes network-idle, so ``--dump-dom`` and ``--screenshot`` (which wait for idle) hang on it.  Over CDP the
page is loaded, left to run for a chosen time in real time, and then read or captured.

Only what is needed: one page target, text frames, ``Runtime.evaluate``, ``Page.captureScreenshot``.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Optional

EDGE_CANDIDATES = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                   r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")


def find_browser() -> Optional[str]:
    for p in (*EDGE_CANDIDATES, shutil.which("msedge") or "", shutil.which("chrome") or ""):
        if p and Path(p).exists():
            return p
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class WebSocket:
    def __init__(self, url: str, timeout: float = 30.0):
        assert url.startswith("ws://")
        hostport, _, path = url[5:].partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake failed")
            head += chunk
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError(head.split(b"\r\n")[0].decode())
        self._buf = head.split(b"\r\n\r\n", 1)[1]

    def _read(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("websocket closed")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send(self, text: str) -> None:
        data = text.encode()
        n = len(data)
        head = bytes([0x81])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self) -> str:
        payload = b""
        while True:
            b0, b1 = self._read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            data = self._read(n)
            op = b0 & 0x0F
            if op == 8:
                raise ConnectionError("websocket closed by the browser")
            if op in (9, 10):
                continue
            payload += data
            if b0 & 0x80:
                return payload.decode()

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class Page:
    """A headless browser with one page; use as a context manager."""

    def __init__(self, width: int = 1500, height: int = 1000, browser: Optional[str] = None):
        self.browser = browser or find_browser()
        if not self.browser:
            raise RuntimeError("no headless Edge / Chrome found")
        self.width, self.height = width, height
        self._id = 0

    def __enter__(self) -> "Page":
        self.profile = tempfile.mkdtemp(prefix="cdp-profile-")
        self.port = free_port()
        self.proc = subprocess.Popen(
            [self.browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={self.profile}",
             f"--remote-debugging-port={self.port}", f"--window-size={self.width},{self.height}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        url = None
        for _ in range(100):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=2))
                url = next((p["webSocketDebuggerUrl"] for p in pages if p.get("type") == "page"), None)
                if url:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.2)
        if not url:
            self.__exit__()
            raise RuntimeError("the browser's debugging endpoint did not come up")
        self.ws = WebSocket(url)
        return self

    def __exit__(self, *a) -> None:
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        self.proc.kill()
        self.proc.wait(timeout=10)
        shutil.rmtree(self.profile, ignore_errors=True)

    def call(self, method: str, **params):
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def goto(self, url: str, wait_s: float) -> None:
        self.call("Page.enable")
        self.call("Page.navigate", url=url)
        time.sleep(wait_s)

    def evaluate(self, expression: str):
        r = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        return r.get("result", {}).get("value")

    def dataset(self) -> dict:
        return json.loads(self.evaluate("JSON.stringify(Object.assign({}, document.body.dataset))") or "{}")

    def text(self, selector: str) -> Optional[str]:
        return self.evaluate(f"(document.querySelector({json.dumps(selector)})||{{}}).textContent")

    def screenshot(self, path: str | Path, full_page: bool = True) -> None:
        if full_page:
            h = int(self.evaluate("document.documentElement.scrollHeight") or self.height)
            self.call("Emulation.setDeviceMetricsOverride", width=self.width, height=h, deviceScaleFactor=1, mobile=False)
            time.sleep(0.5)
        data = self.call("Page.captureScreenshot", format="png", fromSurface=True)["data"]
        Path(path).write_bytes(base64.b64decode(data))
