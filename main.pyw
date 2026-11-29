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
from tempfile import NamedTemporaryFile
from typing import Optional

REFRESH_MS = 5 * 60 * 1000
IP_SERVICES = (
    "https://myip.ipip.net",
    "http://ip.3322.net",  # HTTP fallback; display only, not for security decisions.
)
IP_PATTERN = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")

BACKGROUND = "#17212b"
FOREGROUND = "#ffffff"
MUTED = "#9ba9b7"
IP_COLOR = "#79d2ff"
SUCCESS_COLOR = "#80d6a0"
WARNING_COLOR = "#ffae83"
MIN_WIDTH, MIN_HEIGHT = 265, 155
TRANSPARENT_ALPHA = 0.5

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
    x: Optional[int] = None
    y: Optional[int] = None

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
    except (OSError, ValueError):
        return IPState()
    if not isinstance(data, dict):
        return IPState()

    current, previous = data.get("current"), data.get("previous")
    x, y = data.get("x"), data.get("y")
    return IPState(
        current=current if isinstance(current, str) and current != "--" else "",
        previous=previous if isinstance(previous, str) and previous != "--" else "",
        x=x if type(x) is int else None,
        y=y if type(y) is int else None,
    )


def save_state(state: IPState) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = asdict(state)
    data.update(current=state.current or "--", previous=state.previous or "--")
    state_file = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=STATE_FILE.parent, delete=False
    )
    temporary = Path(state_file.name)
    try:
        with state_file:
            json.dump(data, state_file, indent=2)
        temporary.replace(STATE_FILE)
    finally:
        if temporary.exists():
            temporary.unlink()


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
        self.state_dirty = False
        self.results = queue.Queue()
        self.busy = False
        self.refresh_timer = None

        root.withdraw()
        root.title("Public IP Monitor")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=BACKGROUND)
        root.minsize(MIN_WIDTH, MIN_HEIGHT)

        self.current_text = tk.StringVar(root, value=self.state.current or "--")
        self.previous_text = tk.StringVar(root, value=self.state.previous or "--")
        self.always_on_top = tk.BooleanVar(root, value=True)
        self.transparent_mode = tk.BooleanVar(root, value=False)
        self.apply_transparency()
        self.build_ui()
        self.build_menu()
        self.restore_position()
        root.deiconify()
        root.after(0, self.refresh)

    def build_ui(self) -> None:
        header = tk.Frame(self.root, bg=BACKGROUND)
        header.pack(fill="x", padx=12, pady=(8, 3))
        title = tk.Label(
            header, text="● Public IP Monitor", font=("Segoe UI", 10, "bold"),
            bg=BACKGROUND, fg=FOREGROUND,
        )
        title.pack(side="left")
        close = tk.Label(
            header, text="✕", font=("Segoe UI", 11),
            bg=BACKGROUND, fg=MUTED, cursor="hand2",
        )
        close.pack(side="right")
        close.bind("<Button-1>", lambda event: self.root.destroy())

        for widget in (header, title):
            widget.bind("<Button-1>", self.start_drag)
            widget.bind("<B1-Motion>", self.drag)
            widget.bind("<ButtonRelease-1>", self.end_drag)

        tk.Label(
            self.root, text="CURRENT IPv4", font=("Segoe UI", 8),
            bg=BACKGROUND, fg=MUTED, anchor="w",
        ).pack(fill="x", padx=14)
        tk.Label(
            self.root, textvariable=self.current_text, font=("Consolas", 16, "bold"),
            bg=BACKGROUND, fg=IP_COLOR, anchor="w", width=15,
        ).pack(fill="x", padx=14)
        tk.Label(
            self.root, text="PREVIOUS IPv4", font=("Segoe UI", 8),
            bg=BACKGROUND, fg=MUTED, anchor="w",
        ).pack(fill="x", padx=14)
        tk.Label(
            self.root, textvariable=self.previous_text, font=("Consolas", 11),
            bg=BACKGROUND, fg=FOREGROUND, anchor="w",
        ).pack(fill="x", padx=14)
        self.status = tk.Label(
            self.root, text="Waiting...", font=("Segoe UI", 8),
            bg=BACKGROUND, fg=MUTED, anchor="w", width=34,
        )
        self.status.pack(fill="x", padx=14, pady=(5, 2))

    def build_menu(self) -> None:
        self.menu = tk.Menu(self.root, tearoff=False)
        self.menu.add_command(label="Refresh now", command=self.refresh)
        self.menu.add_checkbutton(
            label="Always on top", variable=self.always_on_top,
            command=self.toggle_topmost,
        )
        self.menu.add_checkbutton(
            label="Transparent mode", variable=self.transparent_mode,
            command=self.apply_transparency,
        )
        self.menu.add_separator()
        self.menu.add_command(label="Exit", command=self.root.destroy)
        self.root.bind("<Button-3>", self.show_menu)

    def show_menu(self, event: tk.Event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def toggle_topmost(self) -> None:
        self.root.attributes("-topmost", self.always_on_top.get())

    def apply_transparency(self) -> None:
        alpha = TRANSPARENT_ALPHA if self.transparent_mode.get() else 1.0
        self.root.attributes("-alpha", alpha)

    def restore_position(self) -> None:
        self.root.update_idletasks()
        width = max(MIN_WIDTH, self.root.winfo_reqwidth())
        x, y = self.state.x, self.state.y
        # Keep the title area reachable when a monitor is disconnected.
        if x is None or y is None or not self.is_screen_point(x + width // 2, y + 20):
            x = max(0, self.root.winfo_screenwidth() - width - 25)
            y = 50
            self.state.x, self.state.y = x, y
            self.state_dirty = True
        self.root.geometry(f"+{x}+{y}")

    def is_screen_point(self, x: int, y: int) -> bool:
        if os.name == "nt":
            from ctypes import windll
            from ctypes.wintypes import DWORD, HANDLE, POINT

            point = POINT(x, y)
            if (point.x, point.y) != (x, y):
                return False
            monitor_from_point = windll.user32.MonitorFromPoint
            monitor_from_point.argtypes = (POINT, DWORD)
            monitor_from_point.restype = HANDLE
            return bool(monitor_from_point(point, 0))  # MONITOR_DEFAULTTONULL

        left, top = self.root.winfo_vrootx(), self.root.winfo_vrooty()
        return (
            left <= x < left + self.root.winfo_vrootwidth()
            and top <= y < top + self.root.winfo_vrootheight()
        )

    def start_drag(self, event: tk.Event) -> None:
        self.drag_offset = (
            event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()
        )

    def drag(self, event: tk.Event) -> None:
        dx, dy = self.drag_offset
        self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def end_drag(self, event: tk.Event) -> None:
        self.root.update_idletasks()
        position = (self.root.winfo_x(), self.root.winfo_y())
        if position != (self.state.x, self.state.y):
            self.state.x, self.state.y = position
            self.state_dirty = True
        self.persist_state()

    def persist_state(self) -> None:
        if not self.state_dirty:
            return
        try:
            save_state(self.state)
        except OSError:
            self.status.config(text="State save failed - retry in 5 min", fg=WARNING_COLOR)
        else:
            self.state_dirty = False

    def refresh(self) -> None:
        if self.busy:
            return
        if self.refresh_timer is not None:
            self.root.after_cancel(self.refresh_timer)
            self.refresh_timer = None

        self.busy = True
        self.menu.entryconfigure("Refresh now", state="disabled")
        self.status.config(text="Checking IP...", fg=MUTED)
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
        self.menu.entryconfigure("Refresh now", state="normal")
        if succeeded:
            self.handle_ip(value)
        else:
            self.status.config(text="Query failed - retry in 5 min", fg=WARNING_COLOR)
        self.persist_state()
        self.refresh_timer = self.root.after(REFRESH_MS, self.refresh)

    def handle_ip(self, ip: str) -> None:
        if self.state.update(ip):
            self.current_text.set(self.state.current)
            self.previous_text.set(self.state.previous or "--")
            self.state_dirty = True
        now = datetime.now().strftime("%H:%M:%S")
        self.status.config(text=f"Updated {now}  |  5 min", fg=SUCCESS_COLOR)


def main() -> None:
    root = tk.Tk()
    IPWidget(root)
    root.mainloop()


if __name__ == "__main__":
    main()
