from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import socket
import threading
import time
import webbrowser
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from bleak import BleakClient, BleakScanner
from PIL import Image, ImageDraw, ImageFont
import pystray


HEART_RATE_SERVICE_UUID = "0000180d-0000-1000-8000-00805f9b34fb"
HEART_RATE_MEASUREMENT_UUID = "00002a37-0000-1000-8000-00805f9b34fb"

APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / "web"
MUTEX_NAME = "Global\\HeartRateTrayLocalApp"


@dataclass
class AppState:
    heart_rate: Optional[int] = None
    device_name: str = ""
    device_address: str = ""
    status: str = "starting"
    last_seen: float = 0.0
    error: str = ""


class SharedState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = AppState()

    def update(self, **kwargs: object) -> None:
        with self._lock:
            for key, value in kwargs.items():
                setattr(self._state, key, value)

    def snapshot(self) -> AppState:
        with self._lock:
            return AppState(**asdict(self._state))


def acquire_single_instance_mutex():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    mutex = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not mutex:
        return None

    error_already_exists = 183
    if ctypes.get_last_error() == error_already_exists:
        kernel32.CloseHandle(mutex)
        return None

    return mutex


def parse_heart_rate_measurement(data: bytes | bytearray) -> Optional[int]:
    if len(data) < 2:
        return None

    flags = data[0]
    is_uint16 = flags & 0x01
    if is_uint16:
        if len(data) < 3:
            return None
        return int.from_bytes(data[1:3], byteorder="little")
    return int(data[1])


def clean_device_name(name: str | None, address: str = "") -> str:
    if not name:
        return ""

    cleaned = "".join(
        char for char in name
        if char != "\ufffd" and char.isprintable()
    ).strip(" -_\t\r\n")
    return cleaned or f"BLE Device {address[-5:]}" if address else cleaned


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            pass
    return ImageFont.load_default()


def make_tray_image(heart_rate: Optional[int], stale: bool = False) -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    fill = (220, 38, 38, 255) if heart_rate else (90, 100, 115, 255)
    if stale:
        fill = (148, 163, 184, 255)

    draw.rounded_rectangle((2, 4, 62, 60), radius=10, fill=fill)

    text = "--" if heart_rate is None else str(heart_rate)
    font_size = 40 if len(text) <= 2 else 32 if len(text) == 3 else 25
    font = load_font(font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    width = bbox[2] - bbox[0]
    height = bbox[3] - bbox[1]
    draw.text(
        ((64 - width) / 2, (64 - height) / 2 - 3),
        text,
        font=font,
        fill=(255, 255, 255, 255),
    )
    return image


class TrayController:
    def __init__(self, state: SharedState, port: int) -> None:
        self.state = state
        self.port = port
        self.stop_event = threading.Event()
        self.icon = pystray.Icon(
            "heart-rate-tray",
            make_tray_image(None),
            "Heart Rate: --",
            menu=pystray.Menu(
                pystray.MenuItem("打开可视化页面", lambda _icon, _item: self.open_dashboard()),
                pystray.MenuItem("退出", lambda _icon, _item: self.quit()),
            ),
        )

    def open_dashboard(self) -> None:
        webbrowser.open(f"http://127.0.0.1:{self.port}")

    def quit(self) -> None:
        self.stop_event.set()
        self.icon.stop()

    def run(self) -> None:
        threading.Thread(target=self._refresh_loop, daemon=True).start()
        self.icon.run()

    def _refresh_loop(self) -> None:
        last_key: tuple[Optional[int], bool, str] | None = None
        while not self.stop_event.is_set():
            snapshot = self.state.snapshot()
            stale = bool(snapshot.heart_rate and time.time() - snapshot.last_seen > 10)
            key = (snapshot.heart_rate, stale, snapshot.status)
            if key != last_key:
                self.icon.icon = make_tray_image(snapshot.heart_rate, stale)
                suffix = " stale" if stale else ""
                value = "--" if snapshot.heart_rate is None else str(snapshot.heart_rate)
                self.icon.title = f"Heart Rate: {value} bpm ({snapshot.status}{suffix})"
                last_key = key
            time.sleep(3)


class DashboardHandler(BaseHTTPRequestHandler):
    state: SharedState

    def do_GET(self) -> None:
        if self.path == "/" or self.path.startswith("/index.html"):
            self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
            return

        if self.path.startswith("/api/status"):
            snapshot = self.state.snapshot()
            payload = asdict(snapshot)
            payload["age_seconds"] = None if not snapshot.last_seen else round(time.time() - snapshot.last_seen, 1)
            self._send_json(payload)
            return

        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_file(self, path: Path, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, payload: object) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def find_free_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            pass

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def start_http_server(state: SharedState, port: int) -> ThreadingHTTPServer:
    DashboardHandler.state = state
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def device_matches(device, advertisement_data, wanted_name: str, wanted_address: str) -> bool:
    if wanted_address and device.address.lower() == wanted_address.lower():
        return True

    name = clean_device_name(device.name or advertisement_data.local_name or "", device.address)
    if wanted_name and wanted_name.lower() in name.lower():
        return True

    service_uuids = [uuid.lower() for uuid in (advertisement_data.service_uuids or [])]
    return not wanted_name and not wanted_address and HEART_RATE_SERVICE_UUID in service_uuids


async def find_device(state: SharedState, wanted_name: str, wanted_address: str, scan_seconds: float):
    state.update(status="scanning", error="")
    found = None

    def callback(device, advertisement_data) -> None:
        nonlocal found
        if found is None and device_matches(device, advertisement_data, wanted_name, wanted_address):
            found = device

        for key, value in (advertisement_data.service_data or {}).items():
            if key.lower() == HEART_RATE_SERVICE_UUID:
                heart_rate = parse_heart_rate_measurement(value)
                if heart_rate:
                    device_name = clean_device_name(
                        device.name or advertisement_data.local_name or "",
                        device.address,
                    )
                    state.update(
                        heart_rate=heart_rate,
                        device_name=device_name,
                        device_address=device.address,
                        status="receiving broadcast",
                        last_seen=time.time(),
                        error="",
                    )

    scanner = BleakScanner(callback)
    await scanner.start()
    start = time.monotonic()
    try:
        while time.monotonic() - start < scan_seconds and found is None:
            await asyncio.sleep(0.2)
    finally:
        await scanner.stop()

    return found


async def ble_loop(state: SharedState, wanted_name: str, wanted_address: str, scan_seconds: float) -> None:
    while True:
        try:
            device = await find_device(state, wanted_name, wanted_address, scan_seconds)
            if device is None:
                state.update(status="waiting", error="未找到心率设备，确认手环已开启心率广播或运动心率模式")
                await asyncio.sleep(3)
                continue

            state.update(
                status="connecting",
                device_name=clean_device_name(device.name or "", device.address),
                device_address=device.address,
                error="",
            )

            async with BleakClient(device) as client:
                state.update(status="connected")

                def handle_measurement(_, data: bytearray) -> None:
                    heart_rate = parse_heart_rate_measurement(data)
                    if heart_rate is not None:
                        state.update(
                            heart_rate=heart_rate,
                            status="receiving",
                            last_seen=time.time(),
                            error="",
                        )

                await client.start_notify(HEART_RATE_MEASUREMENT_UUID, handle_measurement)
                while client.is_connected:
                    await asyncio.sleep(1)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            state.update(status="error", error=str(exc))
            await asyncio.sleep(5)


def run_ble_worker(state: SharedState, args: argparse.Namespace, stop_event: threading.Event) -> None:
    async def runner() -> None:
        task = asyncio.create_task(
            ble_loop(state, args.name or "", args.address or "", args.scan_seconds)
        )
        while not stop_event.is_set():
            await asyncio.sleep(0.2)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(runner())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Windows tray heart-rate receiver")
    parser.add_argument("--name", help="按设备名称匹配，例如 Mi Band、HUAWEI、Polar")
    parser.add_argument("--address", help="按 BLE 地址匹配")
    parser.add_argument("--port", type=int, default=8765, help="本地可视化页面端口")
    parser.add_argument("--scan-seconds", type=float, default=12, help="每轮扫描秒数")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开页面")
    return parser.parse_args()


def main() -> None:
    mutex = acquire_single_instance_mutex()
    if mutex is None:
        return

    args = parse_args()
    port = find_free_port(args.port)
    state = SharedState()
    state.update(status="starting")

    server = start_http_server(state, port)
    tray = TrayController(state, port)

    threading.Thread(
        target=run_ble_worker,
        args=(state, args, tray.stop_event),
        daemon=True,
    ).start()

    if not args.no_browser:
        threading.Timer(0.6, tray.open_dashboard).start()

    try:
        tray.run()
    finally:
        tray.stop_event.set()
        server.shutdown()


if __name__ == "__main__":
    main()
