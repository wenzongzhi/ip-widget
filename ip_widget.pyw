"""Small cross-platform public IPv4 monitor (Windows / Linux desktop)."""

import ipaddress
import json
import os
import queue
import re
import threading
import tkinter as tk
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from tkinter import font as tkfont, ttk

REFRESH_MS = 5 * 60 * 1000
IP_SERVICES = (
    "https://myip.ipip.net",
    "http://ip.3322.net",  # HTTP fallback; display only, not for security decisions.
)
IP_PATTERN = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")

# Keep the same Windows state path as v0.1; use XDG state directory on Linux.
STATE_HOME = Path(
    os.environ.get("LOCALAPPDATA")
    or os.environ.get("XDG_STATE_HOME")
    or Path.home() / ".local" / "state"
)
STATE_FILE = STATE_HOME / "IPWidget" / "state.json"


@dataclass
class IPState:
    current: str = ""
    previous: str = ""

    def update(self, new_ip: str) -> bool:
        """Return True only when the observed IPv4 address changes."""
        if new_ip == self.current:
            return False
        if self.current:
            self.previous = self.current
        self.current = new_ip
        return True


def load_state() -> IPState:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        current, previous = data.get("current", ""), data.get("previous", "")
        if not isinstance(current, str) or not isinstance(previous, str):
            raise ValueError("Invalid state format")
        return IPState(current, previous)
    except (OSError, ValueError, AttributeError):
        return IPState()


def save_state(state: IPState) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
    temporary.replace(STATE_FILE)  # Atomic replacement on the same filesystem.


def extract_public_ipv4(text: str) -> str:
    for match in IP_PATTERN.finditer(text):
        try:
            ip = ipaddress.IPv4Address(match.group())
            if ip.is_global:
                return str(ip)
        except ipaddress.AddressValueError:
            continue
    raise ValueError("Response contains no public IPv4 address")


def query_public_ipv4() -> str:
    failures = []
    for url in IP_SERVICES:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "IPWidget/2.0"})
            with urllib.request.urlopen(request, timeout=5) as response:
                body = response.read(512).decode("utf-8", errors="replace")
            return extract_public_ipv4(body)
        except (OSError, ValueError) as exc:
            failures.append(f"{url}: {exc}")
    raise RuntimeError("All IP services failed: " + "; ".join(failures))


class IPWidget:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.state = load_state()
        self.results = queue.Queue()
        self.busy = False
        self.refresh_timer = None

        root.title("Public IP Monitor")
        root.resizable(False, False)

        self.current_text = tk.StringVar(value=self.state.current or "--")
        self.previous_text = tk.StringVar(value=self.state.previous or "--")
        self.status_text = tk.StringVar(value="等待查询")
        self.always_on_top = tk.BooleanVar(value=False)
        self.build_ui()
        root.after(0, self.refresh)

    def build_ui(self) -> None:
        panel = ttk.Frame(self.root, padding=12)
        panel.grid(sticky="nsew")

        ip_font = tkfont.nametofont("TkDefaultFont").copy()
        ip_font.configure(size=12, weight="bold")

        ttk.Label(panel, text="当前 IPv4").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Label(panel, textvariable=self.current_text, font=ip_font).grid(
            row=0, column=1, sticky="w", padx=(12, 0)
        )
        ttk.Label(panel, text="上一个 IPv4").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Label(panel, textvariable=self.previous_text).grid(
            row=1, column=1, sticky="w", padx=(12, 0)
        )
        ttk.Separator(panel).grid(row=2, column=0, columnspan=2, sticky="ew", pady=6)
        ttk.Label(panel, textvariable=self.status_text).grid(
            row=3, column=0, sticky="w"
        )
        self.refresh_button = ttk.Button(panel, text="刷新", command=self.refresh)
        self.refresh_button.grid(row=3, column=1, sticky="e", padx=(12, 0))
        ttk.Checkbutton(
            panel, text="窗口置顶", variable=self.always_on_top,
            command=self.toggle_topmost,
        ).grid(row=4, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def toggle_topmost(self) -> None:
        self.root.attributes("-topmost", self.always_on_top.get())

    def refresh(self) -> None:
        if self.busy:
            return
        if self.refresh_timer is not None:
            self.root.after_cancel(self.refresh_timer)
            self.refresh_timer = None

        self.busy = True
        self.refresh_button.state(["disabled"])
        self.status_text.set("正在查询...")
        threading.Thread(target=self.query_worker, daemon=True).start()
        self.root.after(100, self.receive_result)

    def query_worker(self) -> None:
        try:
            self.results.put((True, query_public_ipv4()))
        except Exception as exc:
            self.results.put((False, str(exc)))

    def receive_result(self) -> None:
        try:
            succeeded, value = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.receive_result)
            return

        self.busy = False
        self.refresh_button.state(["!disabled"])
        if succeeded:
            self.handle_ip(value)
        else:
            self.status_text.set("查询失败，保留上次记录")
        self.refresh_timer = self.root.after(REFRESH_MS, self.refresh)

    def handle_ip(self, ip: str) -> None:
        if self.state.update(ip):
            self.current_text.set(self.state.current)
            self.previous_text.set(self.state.previous or "--")
            try:
                save_state(self.state)
            except OSError:
                self.status_text.set("IP 已更新，但保存记录失败")
                return
        now = datetime.now().strftime("%H:%M:%S")
        self.status_text.set(f"已检查 {now}")


def main() -> None:
    root = tk.Tk()
    IPWidget(root)
    root.mainloop()


if __name__ == "__main__":
    main()
