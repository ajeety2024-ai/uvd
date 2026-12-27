package com.ajeetyadav.uvd;

import android.annotation.TargetApi;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Log;
import android.webkit.MimeTypeMap;

import androidx.core.content.FileProvider;

import com.yausername.ffmpeg.FFmpeg;
import com.yausername.youtubedl_android.YoutubeDL;
import com.yausername.youtubedl_android.YoutubeDLRequest;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Locale;

import kotlin.Unit;

public final class DownloadService extends Service {
    static final String PAUSE = "com.ajeetyadav.uvd.PAUSE";
    static final String RESUME = "com.ajeetyadav.uvd.RESUME";
    static final String DISCARD = "com.ajeetyadav.uvd.DISCARD";
    private static final String CHANNEL = "uvd_downloads";
    private static final String PROCESS_ID = "uvd-transfer";
    private static final String PARTIAL = "uvd-active-download";
    private static final int NOTIFICATION = 1;
    static final String[] FORMATS = {
        "वीडियो · सबसे अच्छी क्वालिटी", "वीडियो · 1080p तक", "वीडियो · 720p तक",
        "वीडियो · 480p तक", "वीडियो · 360p तक", "MP3 · 320 kbps", "MP3 · 192 kbps",
        "MP3 · 128 kbps"
    };
    static final int[] VIDEO_HEIGHTS = {0, 1080, 720, 480, 360};
    private static final int[] AUDIO_RATES = {320, 192, 128};

    static final class State {
        final boolean busy;
        final int percent;
        final String message;
        final Uri file;
        final boolean paused;
        final boolean canPause;

        State(boolean busy, int percent, String message, Uri file) {
            this(busy, percent, message, file, false, false);
        }

        State(boolean busy, int percent, String message, Uri file, boolean paused, boolean canPause) {
            this.busy = busy;
            this.percent = percent;
            this.message = message;
            this.file = file;
            this.paused = paused;
            this.canPause = canPause;
        }
    }

    static volatile State state = new State(false, -1, "फ़ाइल Downloads/UVD में सेव होगी।", null);
    private final Object transferLock = new Object();
    private boolean pauseRequested;
    private boolean transferring;

    private static SharedPreferences pausedJob(Context context) {
        return context.getSharedPreferences("paused-download", MODE_PRIVATE);
    }

    static void restorePaused(Context context) {
        if (!state.busy && pausedJob(context).contains("url")) {
            state = new State(false, -1, "डाउनलोड रुका है", null, true, false);
        }
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (PAUSE.equals(action)) {
            new Thread(this::pauseTransfer, "uvd-pause").start();
            return START_NOT_STICKY;
        }
        if (state.busy) return START_NOT_STICKY;

        SharedPreferences paused = pausedJob(this);
        if (DISCARD.equals(action)) {
            clean(new File(getCacheDir(), PARTIAL));
            paused.edit().clear().apply();
            state = new State(false, -1, "रुका हुआ डाउनलोड हटा दिया गया।", null);
            stopSelf(startId);
            return START_NOT_STICKY;
        }
        boolean resume = RESUME.equals(action);
        String url = resume ? paused.getString("url", null)
                : intent == null ? null : MainActivity.firstLink(intent.getStringExtra("url"));
        int format = resume ? paused.getInt("format", -1)
                : intent == null ? -1 : intent.getIntExtra("format", -1);
        if (url == null || format < 0 || format >= FORMATS.length) {
            stopSelf(startId);
            return START_NOT_STICKY;
        }

        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(
                CHANNEL, "UVD डाउनलोड", NotificationManager.IMPORTANCE_LOW));
        state = new State(true, -1, "वीडियो की जानकारी मँगा रहे हैं…", null);
        startForeground(NOTIFICATION, downloadNotification());
        paused.edit().putString("url", url).putInt("format", format).apply();
        new Thread(() -> fetch(url, format, resume), "uvd-download").start();
        return START_NOT_STICKY;
    }

    private Notification downloadNotification() {
        PendingIntent tap = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, CHANNEL)
                .setSmallIcon(android.R.drawable.stat_sys_download)
                .setContentTitle("UVD")
                .setContentText("डाउनलोड चल रहा है")
                .setProgress(100, 0, true)
                .setOngoing(true)
                .setContentIntent(tap)
                .build();
    }

    private void pauseTransfer() {
        synchronized (transferLock) {
            if (!transferring || pauseRequested || !state.canPause) return;
            pauseRequested = YoutubeDL.getInstance().destroyProcessById(PROCESS_ID);
            if (pauseRequested) state = new State(true, state.percent, "डाउनलोड रोक रहे हैं…", null);
        }
    }

    private void fetch(String url, int format, boolean resume) {
        File directory = new File(getCacheDir(), PARTIAL);
        State result;
        boolean retainPartial = false;
        try {
            if (!resume) clean(directory);
            Files.createDirectories(directory.toPath());
            YoutubeDL.getInstance().init(getApplicationContext());
            FFmpeg.getInstance().init(getApplicationContext());

            YoutubeDLRequest request = new YoutubeDLRequest(url)
                    .addOption("--no-playlist")
                    .addOption("--playlist-items", "1")
                    .addOption("--ignore-config")
                    .addOption("--socket-timeout", 20)
                    .addOption("--retries", 3)
                    .addOption("--fragment-retries", 3)
                    .addOption("--continue")
                    .addOption("--newline")
                    .addOption("--no-mtime")
                    .addOption("-o", new File(directory, "%(title).120B.%(ext)s").getAbsolutePath());
            boolean audio = format >= VIDEO_HEIGHTS.length;
            if (audio) {
                request.addOption("-f", "bestaudio/best");
            } else {
                int height = VIDEO_HEIGHTS[format];
                String limit = height == 0 ? "" : "[height<=" + height + "]";
                request.addOption("-f", "bestvideo" + limit + "[ext=mp4]+bestaudio[ext=m4a]"
                        + "/best" + limit + "[ext=mp4]"
                        + "/bestvideo" + limit + "+bestaudio/best" + limit)
                        .addOption("--merge-output-format", "mp4")
                        .addOption("--remux-video", "mp4");
            }

            synchronized (transferLock) {
                pauseRequested = false;
                transferring = true;
            }
            try {
                runTransfer(request);
            } finally {
                synchronized (transferLock) {
                    transferring = false;
                    if (!pauseRequested) updateProgress(100);
                }
            }
            if (pauseRequested) throw new IOException("Transfer paused");

            File[] completed = directory.listFiles(File::isFile);
            if (completed == null || completed.length != 1 || completed[0].length() == 0) {
                throw new IOException("Expected one complete media file");
            }
            File output = completed[0];
            if (audio) {
                updateProgress(100);
                output = makeMp3(output, AUDIO_RATES[format - VIDEO_HEIGHTS.length]);
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                Uri saved = saveToDownloads(output);
                result = saved(saved, output.getName());
            } else {
                File saved = saveLegacyDownload(output);
                Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".downloads", saved);
                result = saved(uri, saved.getName());
            }
        } catch (Exception exception) {
            synchronized (transferLock) {
                retainPartial = pauseRequested || (resume && directory.isDirectory());
                pauseRequested = false;
            }
            if (retainPartial) {
                result = new State(false, state.percent, "डाउनलोड रुका है", null, true, false);
            } else {
                Log.w("UVD", "Download failed: " + exception.getClass().getSimpleName());
                result = new State(false, -1,
                        "डाउनलोड पूरा नहीं हुआ। लिंक, इंटरनेट और चुनी हुई क्वालिटी जाँचकर फिर कोशिश करें।", null);
            }
        } finally {
            if (!retainPartial) {
                pausedJob(this).edit().clear().apply();
                clean(directory);
            }
        }
        State finished = result;
        new Handler(Looper.getMainLooper()).post(() -> {
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            state = finished;
        });
    }

    private void runTransfer(YoutubeDLRequest request) throws Exception {
        long[] lastUpdate = {0};
        int exitCode = YoutubeDL.getInstance().execute(request, PROCESS_ID, false, (percent, eta, line) -> {
            long now = android.os.SystemClock.elapsedRealtime();
            synchronized (transferLock) {
                if (!pauseRequested && percent >= 0 && (percent >= 100 || now - lastUpdate[0] >= 1300)) {
                    lastUpdate[0] = now;
                    updateProgress(Math.round(Math.min(100, percent)));
                }
            }
            return Unit.INSTANCE;
        }).getExitCode();
        if (exitCode != 0) throw new IOException("Transfer stopped");
    }

    private void updateProgress(int percent) {
        String label = percent == 100 ? "फ़ाइल तैयार कर रहे हैं…" : "डाउनलोड हो रहा है · " + percent + "%";
        state = new State(true, percent == 100 ? -1 : percent, label, null, false, percent < 100);
    }

    private File makeMp3(File source, int bitrate) throws IOException, InterruptedException {
        String name = source.getName();
        int dot = name.lastIndexOf('.');
        File folder = new File(source.getParentFile(), "converted");
        if (!folder.mkdir()) throw new IOException("Cannot make conversion directory");
        File output = new File(folder, (dot > 0 ? name.substring(0, dot) : name) + ".mp3");

        // These paths are laid out by the pinned youtubedl-android FFmpeg package.
        File binary = new File(getApplicationInfo().nativeLibraryDir, "libffmpeg.so");
        File packages = new File(getNoBackupFilesDir(), "youtubedl-android/packages");
        File pythonLib = new File(packages, "python/usr/lib");
        File ffmpegLib = new File(packages, "ffmpeg/usr/lib");
        ProcessBuilder command = new ProcessBuilder(binary.getAbsolutePath(), "-nostdin", "-hide_banner",
                "-loglevel", "error", "-i", source.getAbsolutePath(), "-map", "0:a:0",
                "-c:a", "libmp3lame", "-b:a", bitrate + "k", output.getAbsolutePath());
        command.environment().put("LD_LIBRARY_PATH", pythonLib.getAbsolutePath() + ":" + ffmpegLib.getAbsolutePath());
        Process conversion = command.redirectErrorStream(true).start();
        try {
            boolean debug = (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
            try (BufferedReader messages = new BufferedReader(
                    new InputStreamReader(conversion.getInputStream(), StandardCharsets.UTF_8))) {
                String message;
                while ((message = messages.readLine()) != null) {
                    if (debug) Log.w("UVD", message);
                }
            }
            if (conversion.waitFor() != 0 || output.length() == 0) {
                throw new IOException("MP3 conversion failed");
            }
            return output;
        } finally {
            conversion.destroy();
        }
    }

    private State saved(Uri uri, String name) {
        return new State(false, 100, "सेव हो गई · Downloads/UVD/" + name, uri);
    }

    private File saveLegacyDownload(File file) throws IOException {
        File folder = new File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "UVD");
        Files.createDirectories(folder.toPath());
        File pending = File.createTempFile(".uvd-", ".part", folder);
        try {
            Files.copy(file.toPath(), pending.toPath(), StandardCopyOption.REPLACE_EXISTING);
            String name = file.getName();
            int dot = name.lastIndexOf('.');
            String base = dot > 0 ? name.substring(0, dot) : name;
            String extension = dot > 0 ? name.substring(dot) : "";
            File target = new File(folder, name);
            for (int copy = 1; ; copy++) {
                try {
                    Files.move(pending.toPath(), target.toPath());
                    return target;
                } catch (FileAlreadyExistsException occupied) {
                    target = new File(folder, base + " (" + copy + ")" + extension);
                }
            }
        } finally {
            Files.deleteIfExists(pending.toPath());
        }
    }

    @TargetApi(Build.VERSION_CODES.Q)
    private Uri saveToDownloads(File file) throws IOException {
        String name = file.getName();
        int dot = name.lastIndexOf('.');
        String extension = dot >= 0 ? name.substring(dot + 1).toLowerCase(Locale.ROOT) : "";
        String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(extension);
        ContentValues entry = new ContentValues();
        entry.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        entry.put(MediaStore.MediaColumns.MIME_TYPE, mime == null ? "application/octet-stream" : mime);
        entry.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/UVD");
        entry.put(MediaStore.MediaColumns.IS_PENDING, 1);

        ContentResolver resolver = getContentResolver();
        Uri uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, entry);
        if (uri == null) throw new IOException("Downloads folder unavailable");
        boolean saved = false;
        try {
            try (OutputStream output = resolver.openOutputStream(uri, "w")) {
                if (output == null) throw new IOException("Cannot open download file");
                Files.copy(file.toPath(), output);
            }
            ContentValues complete = new ContentValues();
            complete.put(MediaStore.MediaColumns.IS_PENDING, 0);
            if (resolver.update(uri, complete, null, null) != 1) {
                throw new IOException("Cannot publish download");
            }
            saved = true;
            return uri;
        } finally {
            if (!saved) resolver.delete(uri, null, null);
        }
    }

    private static void clean(File path) {
        File[] children = path.listFiles();
        if (children != null) {
            for (File child : children) clean(child);
        }
        if (path.exists() && !path.delete()) Log.w("UVD", "Cannot clear temporary download");
    }
}
