"""Exercise phone downloads, queues and transfer controls using synthetic media."""

import functools
import hashlib
import http.server
import json
import os
import re
import subprocess
import struct
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path


def run(*args):
    return subprocess.check_output(args, text=True, encoding="utf-8")


def adb(*args):
    return run("adb", *args)


def wait_for_node(matches, description, timeout=60):
    deadline = time.monotonic() + timeout
    visible = []
    while time.monotonic() < deadline:
        subprocess.run(("adb", "shell", "uiautomator", "dump", "/sdcard/uvd-screen.xml"),
                       check=False, capture_output=True)
        try:
            tree = ET.fromstring(adb("exec-out", "cat", "/sdcard/uvd-screen.xml"))
        except (ET.ParseError, subprocess.CalledProcessError):
            time.sleep(0.5)
            continue
        visible = [(node.get("text"), node.get("resource-id")) for node in tree.iter("node")
                   if node.get("text") or node.get("resource-id")]
        for node in tree.iter("node"):
            if matches(node):
                return node
        time.sleep(0.5)
    raise AssertionError(f"{description} not found. Screen: {visible}")


def wait_for_text(text, timeout=60):
    return wait_for_node(lambda node: text in node.get("text", ""), text, timeout)


def allow_storage():
    allow = wait_for_node(
        lambda node: node.get("resource-id", "").endswith(":id/permission_allow_button")
        or (node.get("class") == "android.widget.Button" and node.get("text", "").casefold() == "allow"),
        "Storage permission Allow button",
        timeout=20,
    )
    tap(allow)


def tap(node):
    left, top, right, bottom = map(int, re.findall(r"\d+", node.attrib["bounds"]))
    adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))


def visible_node(text):
    try:
        return wait_for_text(text, timeout=5)
    except AssertionError:
        width, height = map(int, re.findall(r"(\d+)x(\d+)", adb("shell", "wm size"))[-1])
        adb("shell", "input", "swipe", str(width // 2), str(height * 3 // 4),
            str(width // 2), str(height // 3), "430")
        return wait_for_text(text)


def tap_visible(text):
    tap(visible_node(text))


def share(name):
    url = f"http://127.0.0.1:8765/{name}.mp4"
    adb("shell", "am", "start", "-a", "android.intent.action.SEND", "-t", "text/plain",
        "--es", "android.intent.extra.TEXT", url, "-p", "com.ajeetyadav.uvd")
    wait_for_text(url)
    wait_for_text("प्रीव्यू चलाएँ")


def check_file(name, workspace, audio_rate=None):
    deadline = time.monotonic() + 70
    while not file_ready(name):
        if time.monotonic() >= deadline:
            raise AssertionError(f"{name} was not saved")
        time.sleep(0.5)
    local = workspace / name
    adb("pull", f"/sdcard/Download/UVD/{name}", str(local))
    data = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-of", "json", str(local)))
    if audio_rate is None:
        assert any(stream["codec_type"] == "video" for stream in data["streams"]), data
    else:
        assert any(stream["codec_name"] == "mp3" and int(stream["bit_rate"]) == audio_rate
                   for stream in data["streams"]), data


def file_ready(name):
    return subprocess.run(
        ("adb", "shell", "test", "-s", f"/sdcard/Download/UVD/{name}"),
        check=False, capture_output=True,
    ).returncode == 0


class ResumableVideo(http.server.SimpleHTTPRequestHandler):
    resume_offsets = []

    def send_head(self):
        if self.path not in ("/uvd-video.mp4", "/uvd-skip.mp4"):
            return super().send_head()
        path = Path(self.translate_path(self.path))
        total = path.stat().st_size
        requested = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(requested[1]) if requested else 0
        end = min(int(requested[2]), total - 1) if requested and requested[2] else total - 1
        if start > end:
            self.send_error(416)
            return None
        self.send_response(206 if requested else 200)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(end - start + 1))
        if requested:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.end_headers()
        self.remaining = end - start + 1
        source = path.open("rb")
        source.seek(start)
        if self.command == "GET" and start > 0:
            self.resume_offsets.append(start)
        return source

    def copyfile(self, source, outputfile):
        if self.path not in ("/uvd-video.mp4", "/uvd-skip.mp4"):
            return super().copyfile(source, outputfile)
        try:
            while self.remaining:
                data = source.read(min(8192, self.remaining))
                if not data:
                    break
                outputfile.write(data)
                self.remaining -= len(data)
                time.sleep(0.2 if self.path == "/uvd-skip.mp4" else 0.12)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    legacy = int(adb("shell", "getprop", "ro.build.version.sdk").strip()) < 29
    pregranted = os.environ.get("UVD_STORAGE_PREGRANTED") == "true"
    if pregranted:
        permissions = adb("shell", "dumpsys", "package", "com.ajeetyadav.uvd")
        assert "android.permission.WRITE_EXTERNAL_STORAGE: granted=true" in permissions, permissions
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x240:r=24",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "2", "-c:v", "libx264",
            "-c:a", "aac", str(workspace / "uvd-audio.mp4"))
        run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=480x360:rate=30",
            "-t", "9", "-c:v", "libx264", "-preset", "ultrafast", "-movflags", "+faststart",
            str(workspace / "uvd-video.mp4"))
        with (workspace / "uvd-video.mp4").open("ab") as video:
            padding = 1536 * 1024
            video.write(struct.pack(">I4s", padding + 8, b"free"))
            video.write(bytes(padding))
        for name in ("uvd-next.mp4", "uvd-after-skip.mp4"):
            (workspace / name).write_bytes((workspace / "uvd-audio.mp4").read_bytes())
        (workspace / "uvd-skip.mp4").write_bytes((workspace / "uvd-video.mp4").read_bytes())
        expected_video = hashlib.sha256((workspace / "uvd-video.mp4").read_bytes()).hexdigest()
        handler = functools.partial(ResumableVideo, directory=tmp)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            adb("reverse", "tcp:8765", "tcp:8765")
            try:
                adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
                adb("shell", "wm", "dismiss-keyguard")
                share("uvd-video")
                wait_for_text("uvd-video")
                wait_for_text("प्रीव्यू चलाएँ")
                tap_visible("डाउनलोड करें")
                if legacy and not pregranted:
                    allow_storage()
                tap_visible("Pause")
                wait_for_text("डाउनलोड रुका है")

                share("uvd-audio")
                tap_visible("MP3 ऑडियो")
                tap_visible("MP3 · 320 kbps")
                tap(wait_for_text("MP3 · 192 kbps"))
                tap_visible("कतार में जोड़ें")
                share("uvd-next")
                tap_visible("MP4 वीडियो")
                tap_visible("कतार में जोड़ें")
                visible_node("कतार में · 2")
                assert not file_ready("uvd-audio.mp3") and not file_ready("uvd-next.mp4")
                previous_ranges = len(ResumableVideo.resume_offsets)
                tap_visible("Resume")
                check_file("uvd-video.mp4", workspace)
                assert len(ResumableVideo.resume_offsets) > previous_ranges, "Resume restarted from zero"
                assert hashlib.sha256((workspace / "uvd-video.mp4").read_bytes()).hexdigest() == expected_video
                check_file("uvd-audio.mp3", workspace, audio_rate=192_000)
                check_file("uvd-next.mp4", workspace)

                share("uvd-skip")
                tap_visible("डाउनलोड करें")
                visible_node("डाउनलोड हो रहा है")
                share("uvd-after-skip")
                tap_visible("कतार में जोड़ें")
                visible_node("कतार में · 1")
                tap_visible("Skip")
                check_file("uvd-after-skip.mp4", workspace)
                assert not file_ready("uvd-skip.mp4"), "Skipped file must not be published"

                adb("shell", "am", "force-stop", "com.ajeetyadav.uvd")
                adb("shell", "am", "start", "-n", "com.ajeetyadav.uvd/.MainActivity")
                tap(wait_for_text("थीम"))
                tap(wait_for_text("डार्क"))
                tap(wait_for_text("लाइट"))
                tap(wait_for_text("कार्ड"))
                tap(wait_for_text("कॉम्पैक्ट"))
                tap(wait_for_text("लागू करें"))
                wait_for_text("थीम")
                preferences = adb("shell", "run-as", "com.ajeetyadav.uvd", "cat", "shared_prefs/appearance.xml")
                assert 'name="mode" value="1"' in preferences, preferences
                assert 'name="layout" value="1"' in preferences, preferences
            except Exception:
                print(adb("logcat", "-d", "-s", "UVD:W", "AndroidRuntime:E"))
                raise
            finally:
                adb("reverse", "--remove", "tcp:8765")
                server.shutdown()


if __name__ == "__main__":
    main()
