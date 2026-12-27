"""Exercise Share, video saving, and MP3 on an Android emulator with a synthetic clip."""

import functools
import http.server
import json
import os
import re
import subprocess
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


def share(name):
    url = f"http://127.0.0.1:8765/{name}.mp4"
    adb("shell", "am", "start", "-a", "android.intent.action.SEND", "-t", "text/plain",
        "--es", "android.intent.extra.TEXT", url, "-p", "com.ajeetyadav.uvd")
    wait_for_text(url)


def check_file(name, workspace, audio_rate=None):
    wait_for_text(f"सेव हो गई · Downloads/UVD/{name}", timeout=50)
    local = workspace / name
    adb("pull", f"/sdcard/Download/UVD/{name}", str(local))
    data = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-of", "json", str(local)))
    if audio_rate is None:
        assert any(stream["codec_type"] == "video" for stream in data["streams"]), data
    else:
        assert any(stream["codec_name"] == "mp3" and int(stream["bit_rate"]) == audio_rate
                   for stream in data["streams"]), data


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
            "-c:a", "aac", str(workspace / "uvd-video.mp4"))
        (workspace / "uvd-audio.mp4").write_bytes((workspace / "uvd-video.mp4").read_bytes())
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=tmp)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            adb("reverse", "tcp:8765", "tcp:8765")
            try:
                adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
                adb("shell", "wm", "dismiss-keyguard")
                share("uvd-video")
                tap(wait_for_text("डाउनलोड करें"))
                if legacy and not pregranted:
                    allow_storage()
                check_file("uvd-video.mp4", workspace)

                share("uvd-audio")
                tap(wait_for_text("सबसे अच्छी क्वालिटी"))
                tap(wait_for_text("MP3 · 192 kbps"))
                tap(wait_for_text("डाउनलोड करें"))
                check_file("uvd-audio.mp3", workspace, audio_rate=192_000)
            except Exception:
                print(adb("logcat", "-d", "-s", "UVD:W", "AndroidRuntime:E"))
                raise
            finally:
                adb("reverse", "--remove", "tcp:8765")
                server.shutdown()


if __name__ == "__main__":
    main()
