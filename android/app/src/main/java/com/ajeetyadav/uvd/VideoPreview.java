package com.ajeetyadav.uvd;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;

import com.yausername.youtubedl_android.YoutubeDL;
import com.yausername.youtubedl_android.YoutubeDLRequest;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

final class VideoPreview {
    final String title;
    final String details;
    final Bitmap thumbnail;
    final Uri playback;
    final Map<String, String> headers;

    private VideoPreview(String title, String details, Bitmap thumbnail, Uri playback,
                         Map<String, String> headers) {
        this.title = title;
        this.details = details;
        this.thumbnail = thumbnail;
        this.playback = playback;
        this.headers = headers;
    }

    static VideoPreview load(Context context, String url) throws Exception {
        YoutubeDL extractor = YoutubeDL.getInstance();
        extractor.init(context.getApplicationContext());
        YoutubeDLRequest request = new YoutubeDLRequest(url)
                .addOption("--no-playlist")
                .addOption("--playlist-items", 1)
                .addOption("--ignore-config")
                .addOption("--socket-timeout", 12)
                .addOption("--retries", 1)
                .addOption("--skip-download")
                .addOption("--dump-single-json")
                .addOption("-f", "worst[ext=mp4][protocol^=http]/best");
        JSONObject info = new JSONObject(extractor.execute(request, null, false, null).getOut().trim());
        if (info.optJSONArray("entries") != null) {
            info = info.getJSONArray("entries").getJSONObject(0);
        }
        long duration = info.optLong("duration", 0);
        String uploader = info.optString("uploader", "");
        String time = duration > 0 ? String.format(Locale.ROOT, "%d:%02d", duration / 60, duration % 60) : "";
        String details = uploader.isEmpty() ? time : time.isEmpty() ? uploader : uploader + " · " + time;
        String media = MainActivity.firstLink(info.optString("url", ""));
        boolean canPlay = media != null && info.optString("protocol").startsWith("http")
                && "mp4".equals(info.optString("ext")) && !"none".equals(info.optString("vcodec"))
                && !"none".equals(info.optString("acodec"));
        Map<String, String> headers = new HashMap<>();
        JSONObject upstreamHeaders = info.optJSONObject("http_headers");
        if (upstreamHeaders != null) {
            for (String name : new String[]{"User-Agent", "Referer", "Origin"}) {
                String value = upstreamHeaders.optString(name, "");
                if (!value.isEmpty() && !value.contains("\r") && !value.contains("\n")) headers.put(name, value);
            }
        }
        return new VideoPreview(info.optString("title", "वीडियो"), details,
                loadThumbnail(MainActivity.firstLink(info.optString("thumbnail", ""))),
                canPlay ? Uri.parse(media) : null, headers);
    }

    private static Bitmap loadThumbnail(String url) {
        if (url == null) return null;
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(url).openConnection();
            connection.setConnectTimeout(5000);
            connection.setReadTimeout(5000);
            try (InputStream input = connection.getInputStream();
                 ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[8192];
                for (int read; (read = input.read(buffer)) != -1; ) {
                    if (output.size() + read > 2 * 1024 * 1024) return null;
                    output.write(buffer, 0, read);
                }
                byte[] data = output.toByteArray();
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(data, 0, data.length, options);
                options.inJustDecodeBounds = false;
                options.inSampleSize = 1;
                while (Math.max(options.outWidth, options.outHeight) / options.inSampleSize > 960) {
                    options.inSampleSize *= 2;
                }
                return BitmapFactory.decodeByteArray(data, 0, data.length, options);
            }
        } catch (Exception ignored) {
            return null;
        } finally {
            if (connection != null) connection.disconnect();
        }
    }
}
