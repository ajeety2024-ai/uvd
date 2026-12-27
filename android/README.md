# UVD for Android

UVD accepts video links from Android's Share menu and downloads on the device.
Files are saved in Downloads/UVD. Separate smaller APKs support 32-bit and
64-bit ARM devices with Android 8.0 or later. On Android 8 and 9, allow access to storage
when downloading for the first time. The phone needs Internet access to the
original media site.

Build with JDK 17, Gradle 8.2.1, and Android SDK 34 using
`gradle -p android :app:assembleRelease` from the repository root. The release
build produces one unsigned APK per ARM ABI. For an x86-64 emulator, add
`-PuvdAbi=x86_64` and use `:app:assembleDebug`.

## Source and licenses

This Android application is distributed under GPL-3.0. See [LICENSE](LICENSE).
The build includes youtubedl-android library and FFmpeg AARs (0.18.1) from Maven
Central. Their [corresponding wrapper source and build scripts](https://github.com/yausername/youtubedl-android/tree/0.18.1)
include the prebuilt artifacts and [FFmpeg build instructions](https://github.com/yausername/youtubedl-android/blob/0.18.1/BUILD_FFMPEG.md).
The [native dependency source references](https://massivemiike.github.io/sieve-android/#source-code)
identify the Termux sources and patches for the binaries from the same upstream 0.18.1 tag.
The build replaces the wrapper's Python archive with the checksum-pinned
[yt-dlp 2026.12.12 release](https://github.com/yt-dlp/yt-dlp/releases/tag/2026.12.12).
Its [corresponding source](https://github.com/yt-dlp/yt-dlp/tree/2026.12.12)
and [yt-dlp-ejs source](https://github.com/yt-dlp/ejs) are published upstream.
