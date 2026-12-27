package com.ajeetyadav.uvd;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.util.Log;
import android.widget.Button;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class AppUpdates {
    private static final String SITE = "ajeety2024-ai.github.io";
    private static final String MANIFEST = "https://" + SITE + "/uvd/android-update.json";
    private static final String RELEASE = "https://github.com/ajeety2024-ai/uvd/releases/download/android-v";
    private static final String TEST_URL = "http://127.0.0.1:8765/";
    private static final String APK = "UVD-Android.apk";
    private static final String APK_MIME = "application/vnd.android.package-archive";
    private static final long MAX_APK_SIZE = 256L * 1024 * 1024;

    private final Activity activity;
    private final Button button;
    private final int dialogTheme;
    private final File root;
    private final File ready;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Update available;
    private AlertDialog prompt;
    private boolean promptPending;
    private boolean busy;
    private boolean visible;
    private boolean installPending;
    private boolean waitingForPermission;

    private static final class Update {
        final int code;
        final String version;
        final long size;
        final String sha256;

        Update(JSONObject data) throws IOException {
            code = data.optInt("versionCode", -1);
            version = data.optString("version");
            size = data.optLong("size", -1);
            sha256 = data.optString("sha256");
            if (code < 1 || !version.matches("[0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6}")
                    || size < 1 || size > MAX_APK_SIZE || !sha256.matches("[a-f0-9]{64}")) {
                throw new IOException("Invalid update metadata");
            }
        }

        URL apkUrl() throws IOException {
            return new URL(BuildConfig.UPDATE_TEST ? TEST_URL + APK : RELEASE + version + "/" + APK);
        }
    }

    AppUpdates(Activity activity, Button button, int dialogTheme) {
        this.activity = activity;
        this.button = button;
        this.dialogTheme = dialogTheme;
        root = new File(activity.getCacheDir(), "app-update");
        ready = new File(new File(root, "ready"), APK);
        button.setOnClickListener(view -> {
            promptPending = false;
            if (available == null) check(true);
            else download(available);
        });
    }

    void checkOnLaunch() {
        if (prompt == null && !promptPending && !installPending && !waitingForPermission) check(false);
    }

    void onResume() {
        visible = true;
        if (waitingForPermission) {
            waitingForPermission = false;
            if (activity.getPackageManager().canRequestPackageInstalls()) launchInstaller();
        } else if (installPending) {
            showInstaller();
        } else {
            showUpdatePrompt();
        }
    }

    void onPause() {
        visible = false;
    }

    void close() {
        if (prompt != null) prompt.dismiss();
        worker.shutdownNow();
    }

    private void check(boolean requested) {
        if (busy) return;
        busy = true;
        if (requested) paint("अपडेट जाँच रहे हैं…");
        else button.setEnabled(false);
        worker.execute(() -> {
            try {
                HttpURLConnection connection = connect(new URL(BuildConfig.UPDATE_TEST
                        ? TEST_URL + "android-update.json" : MANIFEST), false);
                Update update;
                try (InputStream input = connection.getInputStream();
                     ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                    byte[] buffer = new byte[1024];
                    for (int read; (read = input.read(buffer)) != -1; ) {
                        if (output.size() + read > 8192) throw new IOException("Update metadata too large");
                        output.write(buffer, 0, read);
                    }
                    update = new Update(new JSONObject(new String(output.toByteArray(), StandardCharsets.UTF_8)));
                } finally {
                    connection.disconnect();
                }
                boolean newer = update.code > BuildConfig.VERSION_CODE;
                if (!newer) Files.deleteIfExists(ready.toPath());
                post(() -> {
                    available = newer ? update : null;
                    busy = false;
                    paint(newer ? updateLabel() : "ऐप अपडेट");
                    if (requested && newer) download(update);
                    else if (requested) notice("UVD पहले से नया है।");
                    else if (newer) {
                        promptPending = true;
                        showUpdatePrompt();
                    }
                });
            } catch (Exception failure) {
                post(() -> {
                    available = null;
                    busy = false;
                    paint("ऐप अपडेट");
                    if (requested) notice("अपडेट की जाँच नहीं हुई। इंटरनेट देखकर फिर कोशिश करें।");
                });
            }
        });
    }

    private void showUpdatePrompt() {
        if (!visible || !promptPending || prompt != null || available == null) return;
        promptPending = false;
        Update update = available;
        prompt = new AlertDialog.Builder(activity, dialogTheme)
                .setTitle("UVD का नया अपडेट")
                .setMessage("वर्ज़न " + update.version + " आ गया है। अभी अपडेट करें या बाद में करें।")
                .setNegativeButton("बाद में", null)
                .setPositiveButton("अभी अपडेट करें", (dialog, which) -> download(update))
                .create();
        prompt.setOnDismissListener(dialog -> prompt = null);
        prompt.show();
    }

    private String updateLabel() {
        return "अपडेट " + available.version;
    }

    private void download(Update update) {
        if (busy) return;
        busy = true;
        paint("APK उतार रहे हैं…");
        worker.execute(() -> {
            try {
                if (!matches(ready, update)) {
                    Files.createDirectories(root.toPath());
                    Files.deleteIfExists(ready.toPath());
                    File incoming = Files.createTempFile(root.toPath(), "incoming-", ".apk").toFile();
                    try {
                        for (int attempt = 1; ; attempt++) {
                            try {
                                fetch(update, incoming);
                                break;
                            } catch (IOException failure) {
                                if (attempt == 3 || Thread.currentThread().isInterrupted()) throw failure;
                                post(() -> paint("APK फिर से उतार रहे हैं…"));
                            }
                        }
                        verifyPackage(incoming, update);
                        if (Thread.currentThread().isInterrupted()) throw new IOException("Update interrupted");
                        Files.createDirectories(ready.getParentFile().toPath());
                        Files.move(incoming.toPath(), ready.toPath(), StandardCopyOption.REPLACE_EXISTING);
                    } finally {
                        Files.deleteIfExists(incoming.toPath());
                    }
                } else {
                    verifyPackage(ready, update);
                }
                post(() -> {
                    busy = false;
                    paint("अपडेट इंस्टॉल करें");
                    installPending = true;
                    if (visible) showInstaller();
                });
            } catch (Exception failure) {
                Log.w("UVD", "APK update failed", failure);
                post(() -> {
                    busy = false;
                    paint(updateLabel());
                    notice("APK डाउनलोड या सत्यापन पूरा नहीं हुआ। फिर कोशिश करें।");
                });
            }
        });
    }

    private void fetch(Update update, File incoming) throws Exception {
        HttpURLConnection connection = connect(update.apkUrl(), true);
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = connection.getInputStream();
             OutputStream output = Files.newOutputStream(incoming.toPath())) {
            byte[] buffer = new byte[64 * 1024];
            long bytes = 0;
            int lastProgress = -10;
            for (int read; (read = input.read(buffer)) != -1; ) {
                if (Thread.currentThread().isInterrupted()) throw new IOException("Download interrupted");
                bytes += read;
                if (bytes > update.size) throw new IOException("APK exceeds manifest size");
                digest.update(buffer, 0, read);
                output.write(buffer, 0, read);
                int progress = (int) (bytes * 100 / update.size);
                if (progress - lastProgress >= 10) {
                    lastProgress = progress;
                    post(() -> paint("APK · " + progress + "%"));
                }
            }
            if (bytes != update.size || !hex(digest.digest()).equals(update.sha256)) {
                throw new IOException("APK checksum mismatch");
            }
        } finally {
            connection.disconnect();
        }
    }

    private static boolean matches(File apk, Update update) throws Exception {
        if (!apk.isFile() || apk.length() != update.size) return false;
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = Files.newInputStream(apk.toPath())) {
            byte[] buffer = new byte[64 * 1024];
            for (int read; (read = input.read(buffer)) != -1; ) digest.update(buffer, 0, read);
        }
        return hex(digest.digest()).equals(update.sha256);
    }

    private static String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) result.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return result.toString();
    }

    @SuppressWarnings("deprecation")
    private void verifyPackage(File file, Update update) throws Exception {
        PackageManager packages = activity.getPackageManager();
        // Older Android releases only collect archive certificates with GET_SIGNATURES.
        int flags = PackageManager.GET_SIGNATURES;
        if (Build.VERSION.SDK_INT >= 28) flags |= PackageManager.GET_SIGNING_CERTIFICATES;
        PackageInfo incoming = packages.getPackageArchiveInfo(file.getAbsolutePath(), flags);
        PackageInfo installed = packages.getPackageInfo(activity.getPackageName(), flags);
        if (incoming == null) throw new IOException("Android could not read the update APK");
        if (!activity.getPackageName().equals(incoming.packageName)
                || incoming.versionCode != update.code || incoming.versionCode <= installed.versionCode) {
            throw new IOException("APK package or version does not match");
        }
        if (!sameSigner(signers(incoming), signers(installed))) {
            throw new IOException("APK signer does not match");
        }
    }

    @SuppressWarnings("deprecation")
    private static Signature[] signers(PackageInfo info) {
        if (Build.VERSION.SDK_INT >= 28 && info.signingInfo != null) {
            return info.signingInfo.getApkContentsSigners();
        }
        return info.signatures;
    }

    private static boolean sameSigner(Signature[] first, Signature[] second) {
        return first != null && second != null && first.length == 1 && second.length == 1
                && first[0].equals(second[0]);
    }

    private static HttpURLConnection connect(URL url, boolean apk) throws IOException {
        for (int redirects = 0; redirects <= 5; redirects++) {
            String host = url.getHost();
            boolean test = BuildConfig.UPDATE_TEST && "http".equals(url.getProtocol())
                    && "127.0.0.1".equals(host) && url.getPort() == 8765;
            boolean trusted = "https".equals(url.getProtocol()) && url.getPort() == -1
                    && (apk ? "github.com".equals(host) || "release-assets.githubusercontent.com".equals(host)
                            || "objects.githubusercontent.com".equals(host)
                            || "github-releases.githubusercontent.com".equals(host)
                            : SITE.equals(host));
            if ((!test && !trusted) || url.getUserInfo() != null) throw new IOException("Untrusted update host");
            HttpURLConnection connection = (HttpURLConnection) url.openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(15000);
            connection.setReadTimeout(20000);
            connection.setUseCaches(false);
            connection.setRequestProperty("Accept-Encoding", "identity");
            int status;
            try {
                status = connection.getResponseCode();
                if (status == 200) return connection;
                String location = connection.getHeaderField("Location");
                if (status < 300 || status >= 400 || location == null) throw new IOException("Update returned " + status);
                url = new URL(url, location);
            } catch (IOException failure) {
                connection.disconnect();
                throw failure;
            }
            connection.disconnect();
        }
        throw new IOException("Too many update redirects");
    }

    private void showInstaller() {
        installPending = false;
        if (activity.getPackageManager().canRequestPackageInstalls()) {
            launchInstaller();
            return;
        }
        try {
            waitingForPermission = true;
            activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + activity.getPackageName())));
        } catch (RuntimeException unavailable) {
            waitingForPermission = false;
            notice("फोन की सेटिंग में UVD को ऐप इंस्टॉल करने की अनुमति दें।");
        }
    }

    private void launchInstaller() {
        if (!ready.isFile()) return;
        try {
            Uri file = FileProvider.getUriForFile(activity, activity.getPackageName() + ".downloads", ready);
            Intent install = new Intent(Intent.ACTION_VIEW).setDataAndType(file, APK_MIME)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            install.setClipData(ClipData.newRawUri(APK, file));
            activity.startActivity(install);
        } catch (RuntimeException unavailable) {
            notice("फोन की इंस्टॉल स्क्रीन नहीं खुली। फिर कोशिश करें।");
        }
    }

    private void paint(String title) {
        button.setText(title);
        button.setEnabled(!busy);
        button.setAlpha(busy ? .65f : 1f);
    }

    private void post(Runnable action) {
        activity.runOnUiThread(() -> {
            if (!activity.isDestroyed() && !activity.isFinishing()) action.run();
        });
    }

    private void notice(String message) {
        Toast.makeText(activity, message, Toast.LENGTH_LONG).show();
    }
}
