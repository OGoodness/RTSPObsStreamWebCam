#!/usr/bin/env python3
"""
RTSP Stream to Virtual Webcam with Stream Switcher UI

Requirements:
    pip install pyvirtualcam opencv-python numpy

Virtual camera driver (one of):
    - OBS Studio with Virtual Camera enabled (recommended)
    - Unity Capture: https://github.com/schellingb/UnityCapture

Usage:
    python rtsp_switcher.py                         # auto-loads streams.json
    python rtsp_switcher.py --config streams.json   # explicit config
    python rtsp_switcher.py "name1=rtsp://..." "name2=rtsp://..."
"""

import argparse
import json
import os
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import cv2
import numpy as np

try:
    import pyvirtualcam
except ImportError:
    print("ERROR: pyvirtualcam not installed. Run: pip install pyvirtualcam")
    sys.exit(1)

# Helps OpenCV handle rtsps:// and SRTP streams via FFmpeg backend
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|ssl_verify_peer;0")


# ---------------------------------------------------------------------------
# Stream capture + virtual cam engine
# ---------------------------------------------------------------------------

class StreamEngine:
    def __init__(self, streams: dict, cam: pyvirtualcam.Camera):
        self.streams = streams
        self.names = list(streams.keys())
        self.width = cam.width
        self.height = cam.height
        self.fps = cam.fps
        self._cam = cam

        self._lock = threading.Lock()
        self._active = self.names[0]
        self._requested = self.names[0]
        self._current_frame: np.ndarray | None = None
        self._running = False
        self._status = "Stopped"
        self._status_cb = None

        self._capture_thread: threading.Thread | None = None
        self._vcam_thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_status_callback(self, cb):
        self._status_cb = cb

    def switch(self, name: str):
        if name not in self.streams:
            return
        with self._lock:
            self._requested = name

    def get_active(self) -> str:
        with self._lock:
            return self._active

    def get_status(self) -> str:
        with self._lock:
            return self._status

    def start(self):
        self._running = True
        self._capture_thread = threading.Thread(
            target=self._capture_loop, daemon=True, name="CaptureLoop"
        )
        self._vcam_thread = threading.Thread(
            target=self._vcam_loop, daemon=True, name="VCamLoop"
        )
        self._capture_thread.start()
        self._vcam_thread.start()

    def stop(self):
        self._running = False

    # ------------------------------------------------------------------
    # Internal threads
    # ------------------------------------------------------------------

    def _set_status(self, msg: str):
        with self._lock:
            self._status = msg
        if self._status_cb:
            self._status_cb(msg)

    def _open_stream(self, url: str) -> cv2.VideoCapture | None:
        self._set_status("Connecting…")
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if cap.isOpened():
            return cap
        cap.release()
        return None

    def _capture_loop(self):
        current_name: str | None = None
        cap: cv2.VideoCapture | None = None

        while self._running:
            with self._lock:
                requested = self._requested

            if requested != current_name:
                if cap:
                    cap.release()
                    cap = None
                current_name = requested
                cap = self._open_stream(self.streams[requested])
                if cap:
                    with self._lock:
                        self._active = requested
                    self._set_status(f"Live: {requested}")
                else:
                    self._set_status(f"Failed to open: {requested} — retrying…")
                    time.sleep(2)
                    continue

            if cap:
                ret, frame = cap.read()
                if ret:
                    frame = cv2.resize(frame, (self.width, self.height))
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    with self._lock:
                        self._current_frame = frame_rgb
                else:
                    cap.release()
                    cap = None
                    current_name = None
                    with self._lock:
                        self._current_frame = None
                    self._set_status("Stream lost — reconnecting…")
                    time.sleep(1)

        if cap:
            cap.release()

    def _vcam_loop(self):
        blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        self._set_status(f"Virtual cam: {self._cam.device}")
        while self._running:
            with self._lock:
                frame = self._current_frame
            self._cam.send(frame if frame is not None else blank)
            self._cam.sleep_until_next_frame()


# ---------------------------------------------------------------------------
# Tkinter UI
# ---------------------------------------------------------------------------

ACCENT  = "#0078D4"
BG      = "#1E1E1E"
FG      = "#FFFFFF"
BTN_BG  = "#2D2D2D"
BTN_ACT = "#3C3C3C"
SEL_BG  = "#004578"


class App(tk.Tk):
    def __init__(self, engine: StreamEngine):
        super().__init__()
        self.engine = engine
        self.title("RTSP Virtual Cam Switcher")
        self.resizable(False, False)
        self.configure(bg=BG)

        self._status_var = tk.StringVar(value="Starting…")
        self._btn_map: dict[str, tk.Button] = {}

        engine.set_status_callback(self._on_status)
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll()

    def _build_ui(self):
        tk.Label(self, text="RTSP Virtual Cam Switcher",
                 bg=BG, fg=FG, font=("Segoe UI", 13, "bold")
                 ).pack(padx=14, pady=8, anchor="w")

        tk.Frame(self, bg=ACCENT, height=2).pack(fill="x", padx=14)

        stream_frame = tk.Frame(self, bg=BG)
        stream_frame.pack(fill="x", padx=14, pady=10)

        tk.Label(stream_frame, text="Select stream:", bg=BG, fg="#AAAAAA",
                 font=("Segoe UI", 9)).pack(anchor="w")

        for i, name in enumerate(self.engine.names):
            btn = tk.Button(
                stream_frame,
                text=f"  {name}  ({i + 1})",
                bg=BTN_BG, fg=FG,
                activebackground=BTN_ACT, activeforeground=FG,
                relief="flat", bd=0,
                font=("Segoe UI", 10),
                cursor="hand2",
                command=lambda n=name: self._switch(n),
            )
            btn.pack(fill="x", pady=3, ipady=6)
            self._btn_map[name] = btn
            self.bind(str(i + 1), lambda e, n=name: self._switch(n))

        tk.Frame(self, bg="#333333", height=1).pack(fill="x", padx=14)

        status_bar = tk.Frame(self, bg="#111111")
        status_bar.pack(fill="x", side="bottom")
        tk.Label(status_bar, textvariable=self._status_var,
                 bg="#111111", fg="#AAAAAA",
                 font=("Segoe UI", 8), anchor="w").pack(fill="x", padx=10, pady=4)

        self._refresh_buttons()

    def _switch(self, name: str):
        self.engine.switch(name)
        self._refresh_buttons()

    def _refresh_buttons(self):
        active = self.engine.get_active()
        for name, btn in self._btn_map.items():
            btn.configure(bg=SEL_BG if name == active else BTN_BG)

    def _on_status(self, msg: str):
        self.after(0, lambda: self._status_var.set(msg))
        self.after(0, self._refresh_buttons)

    def _poll(self):
        self._refresh_buttons()
        self.after(500, self._poll)

    def _on_close(self):
        self.engine.stop()
        self.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def load_streams(args) -> dict[str, str]:
    streams: dict[str, str] = {}

    if args.config:
        with open(args.config) as f:
            streams = json.load(f)

    for s in args.streams or []:
        if "=" in s:
            name, url = s.split("=", 1)
            streams[name] = url
        else:
            streams[f"stream{len(streams) + 1}"] = s

    if not streams and Path("streams.json").exists():
        with open("streams.json") as f:
            streams = json.load(f)
        print("Loaded streams from streams.json")

    return streams


def main():
    parser = argparse.ArgumentParser(
        description="Stream RTSP feeds into a virtual webcam with a stream-switcher UI."
    )
    parser.add_argument("--config", "-c", metavar="FILE",
                        help="JSON file with stream name->URL mappings (default: streams.json)")
    parser.add_argument("--width",  type=int,   default=1280, help="Output width  (default: 1280)")
    parser.add_argument("--height", type=int,   default=720,  help="Output height (default: 720)")
    parser.add_argument("--fps",    type=float, default=30,   help="Output FPS    (default: 30)")
    parser.add_argument("streams", nargs="*",
                        help="Streams as 'name=rtsp://...' or bare 'rtsp://...'")
    args = parser.parse_args()

    streams = load_streams(args)
    if not streams:
        parser.error(
            "No streams found. Provide --config streams.json or pass streams as arguments.\n"
            "  Example: python rtsp_switcher.py cam1=rtsp://user:pass@192.168.1.10/stream"
        )

    print("Loaded streams:")
    for name, url in streams.items():
        safe = re.sub(r"(rtsp[s]?://)([^:]+):([^@]+)@", r"\1\2:****@", url)
        print(f"  [{name}] {safe}")

    # Open virtual camera before building UI so we can show a clear error dialog
    try:
        cam = pyvirtualcam.Camera(width=args.width, height=args.height, fps=args.fps,
                                  fmt=pyvirtualcam.PixelFormat.RGB)
    except Exception as e:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Virtual Camera Not Found",
            "Could not open a virtual camera device.\n\n"
            "Install one of the following drivers:\n\n"
            "  Option A — OBS Studio (recommended):\n"
            "    1. Download and install OBS from https://obsproject.com\n"
            "    2. Launch OBS once and click 'Start Virtual Camera'\n"
            "    3. You can close OBS — the driver stays registered\n\n"
            "  Option B — Unity Capture (lightweight, no OBS needed):\n"
            "    https://github.com/schellingb/UnityCapture/releases\n"
            "    Run Install.bat from the downloaded zip\n\n"
            f"Technical detail: {e}",
        )
        root.destroy()
        sys.exit(1)

    print(f"Virtual camera opened: {cam.device}")

    with cam:
        engine = StreamEngine(streams, cam)
        engine.start()
        app = App(engine)
        app.mainloop()


if __name__ == "__main__":
    main()
