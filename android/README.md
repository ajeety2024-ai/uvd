# UVD for Android

UVD accepts video links from Android's Share menu and downloads on the device.
Files are saved in Downloads/UVD. This build targets Android 10 and later on
64-bit ARM phones. The phone needs Internet access to the original media site.

Build with JDK 17, Gradle 8.2.1, and Android SDK 34 using
`gradle -p android :app:assembleRelease` from the repository root. The release
build produces an unsigned APK. For an x86-64 emulator, add
`-PuvdAbi=x86_64` and use `:app:assembleDebug`.

## Source and licenses

This Android application is distributed under GPL-3.0. See [LICENSE](LICENSE).
The build includes youtubedl-android library and FFmpeg AARs (0.18.1) from Maven
Central. Their [corresponding wrapper source and build scripts](https://github.com/yausername/youtubedl-android/tree/0.18.1)
include the prebuilt artifacts and [FFmpeg build instructions](https://github.com/yausername/youtubedl-android/blob/0.18.1/BUILD_FFMPEG.md).
The [native dependency source references](https://massivemiike.github.io/sieve-android/#source-code)
identify the Termux sources and patches for the binaries from the same upstream 0.18.1 tag.
