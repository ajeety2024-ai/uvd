"""Install an actual higher-version APK through Android's confirmation screen."""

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


class UpdateServer(http.server.SimpleHTTPRequestHandler):
    # Keep the forwarded socket open so older adb builds can drain the APK body.
    protocol_version = "HTTP/1.1"


def version_code():
    result = re.search(r"\bversionCode=(\d+)", adb("shell", "dumpsys", "package", PACKAGE))
    return int(result[1]) if result else None


def main(fixture):
    assert version_code() == 360
    prefs = adb("shell", "run-as", PACKAGE, "cat", "shared_prefs/appearance.xml")
    adb("shell", "am", "force-stop", PACKAGE)
    adb("shell", "appops", "set", PACKAGE, "REQUEST_INSTALL_PACKAGES", "allow")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        apk = directory / "UVD-Android.apk"
        shutil.copyfile(fixture, apk)
        (directory / "android-update.json").write_text(json.dumps({
            "version": "3.6.1",
            "versionCode": 361,
            "size": apk.stat().st_size,
            "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
        }), encoding="utf-8")
        handler = functools.partial(UpdateServer, directory=temp)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 8765), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            adb("reverse", "tcp:8765", "tcp:8765")
            try:
                adb("shell", "am", "start", "-n", f"{PACKAGE}/.MainActivity")
                tap(wait_for_text("अपडेट 3.6.1"))
                install = wait_for_node(
                    lambda node: node.get("class") == "android.widget.Button"
                    and node.get("text", "").casefold() in ("install", "update"),
                    "Android Install approval button",
                    timeout=90,
                )
                assert version_code() == 360, "APK installed before approval"
                tap(install)
                until = time.monotonic() + 75
                while version_code() != 361:
                    if time.monotonic() >= until:
                        raise AssertionError("Android did not install the update")
                    time.sleep(1)
                assert adb("shell", "run-as", PACKAGE, "cat", "shared_prefs/appearance.xml") == prefs
                print("APK downloaded and installed after user confirmation. Prior settings preserved.")
            except Exception:
                print(adb("logcat", "-d", "-s", "UVD:W", "PackageParser:W", "AndroidRuntime:E"))
                raise
            finally:
                adb("reverse", "--remove", "tcp:8765")
                server.shutdown()


if __name__ == "__main__":
    main(sys.argv[1])
