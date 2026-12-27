"""Exercise the startup update choices and install a higher-version APK."""

import functools
import hashlib
import http.server
import json
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from smoke_test import adb, tap, wait_for_node, wait_for_text


PACKAGE = "com.ajeetyadav.uvd"
CURRENT_CODE = 370
UPDATE_CODE = 371


class UpdateServer(http.server.SimpleHTTPRequestHandler):
    # Keep the forwarded socket open so older adb builds can drain the APK body.
    protocol_version = "HTTP/1.1"
    apk_requested = threading.Event()

    def do_GET(self):
        if self.path == "/UVD-Android.apk":
            self.apk_requested.set()
        super().do_GET()


def version_code():
    result = re.search(r"\bversionCode=(\d+)", adb("shell", "dumpsys", "package", PACKAGE))
    return int(result[1]) if result else None


def update_choice(label):
    return wait_for_node(
        lambda node: node.get("class") == "android.widget.Button" and node.get("text") == label,
        label,
    )


def main(fixture):
    assert version_code() == CURRENT_CODE
    prefs = adb("shell", "run-as", PACKAGE, "cat", "shared_prefs/appearance.xml")
    adb("shell", "am", "force-stop", PACKAGE)
    adb("shell", "appops", "set", PACKAGE, "REQUEST_INSTALL_PACKAGES", "allow")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        apk = directory / "UVD-Android.apk"
        shutil.copyfile(fixture, apk)
        metadata = directory / "android-update.json"
        release = {
            "version": "3.7.0",
            "versionCode": CURRENT_CODE,
            "size": apk.stat().st_size,
            "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
        }
        metadata.write_text(json.dumps(release), encoding="utf-8")
        handler = functools.partial(UpdateServer, directory=temp)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            adb("reverse", "tcp:8765", "tcp:8765")
            try:
                adb("shell", "am", "start", "-n", f"{PACKAGE}/.MainActivity")
                wait_for_node(
                    lambda node: node.get("text") == "ऐप अपडेट" and node.get("enabled") == "true",
                    "Home screen after checking an up-to-date installation",
                )
                wait_for_text("वीडियो का लिंक")
                assert not UpdateServer.apk_requested.is_set()

                adb("shell", "am", "force-stop", PACKAGE)
                release.update(version="3.7.1", versionCode=UPDATE_CODE)
                metadata.write_text(json.dumps(release), encoding="utf-8")
                adb("shell", "am", "start", "-n", f"{PACKAGE}/.MainActivity")
                tap(update_choice("बाद में"))
                wait_for_node(
                    lambda node: node.get("text") == "अपडेट 3.7.1" and node.get("enabled") == "true",
                    "Home screen after postponing the update",
                )
                assert version_code() == CURRENT_CODE
                assert not UpdateServer.apk_requested.is_set()

                adb("shell", "am", "force-stop", PACKAGE)
                adb("shell", "am", "start", "-n", f"{PACKAGE}/.MainActivity")
                tap(update_choice("अभी अपडेट करें"))
                install = wait_for_node(
                    lambda node: node.get("class") == "android.widget.Button"
                    and node.get("text", "").casefold() in ("install", "update"),
                    "Android Install approval button",
                    timeout=90,
                )
                assert version_code() == CURRENT_CODE, "APK installed before approval"
                assert UpdateServer.apk_requested.is_set()
                tap(install)
                until = time.monotonic() + 75
                while version_code() != UPDATE_CODE:
                    if time.monotonic() >= until:
                        raise AssertionError("Android did not install the update")
                    time.sleep(1)
                assert adb("shell", "run-as", PACKAGE, "cat", "shared_prefs/appearance.xml") == prefs
                print("APK downloaded and installed after user confirmation. Prior settings preserved.")
                print("Startup popup, Later, and the up-to-date home screen verified.")
            except Exception:
                print(adb("logcat", "-d", "-s", "UVD:W", "PackageParser:W", "AndroidRuntime:E"))
                raise
            finally:
                adb("reverse", "--remove", "tcp:8765")
                server.shutdown()


if __name__ == "__main__":
    main(sys.argv[1])
