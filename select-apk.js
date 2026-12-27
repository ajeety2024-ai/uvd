"use strict";

async function selectApk() {
    const browser = navigator.userAgentData;
    if (browser?.platform !== "Android" || typeof browser.getHighEntropyValues !== "function") return;

    let hints;
    try {
        hints = await browser.getHighEntropyValues(["architecture", "bitness"]);
    } catch {
        return;
    }
    if (!hints || hints.architecture !== "arm" ||
        (hints.bitness !== "32" && hints.bitness !== "64")) return;

    const source = document.getElementById("arm" + hints.bitness);
    const recommended = document.getElementById("recommended");
    recommended.href = source.href;
    const size = source.dataset.size;
    recommended.textContent = hints.bitness + "-बिट APK डाउनलोड करें" + (size ? " · " + size : "");
    recommended.hidden = false;
    document.getElementById("choices").open = false;
}

selectApk();
