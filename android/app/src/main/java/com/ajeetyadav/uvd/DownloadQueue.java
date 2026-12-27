package com.ajeetyadav.uvd;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

final class DownloadQueue {
    static final int MAX_WAITING = 100;
    private static final String PENDING = "pending";
    private final SharedPreferences preferences;
    private final ArrayDeque<Job> waiting = new ArrayDeque<>();

    static final class Job {
        final String url;
        final int format;
        final String title;

        private Job(String url, int format, String title) {
            this.url = url;
            this.format = format;
            this.title = title;
        }

        static Job from(String text, int format, String title) {
            String url = MainActivity.firstLink(text);
            if (url == null || format < 0 || format >= DownloadService.FORMATS.length) return null;
            String name = title == null ? "" : title.trim().replaceAll("\\s+", " ");
            if (name.isEmpty()) {
                Uri uri = Uri.parse(url);
                String path = uri.getLastPathSegment();
                name = path == null ? uri.getHost() : uri.getHost() + " · " + path;
            }
            if (name.length() > 100) name = name.substring(0, 100) + "…";
            return new Job(url, format, name);
        }
    }

    DownloadQueue(Context context) {
        preferences = context.getSharedPreferences("paused-download", Context.MODE_PRIVATE);
        try {
            JSONArray jobs = new JSONArray(preferences.getString(PENDING, "[]"));
            for (int i = 0; i < jobs.length() && waiting.size() < MAX_WAITING; i++) {
                JSONObject row = jobs.optJSONObject(i);
                if (row == null) continue;
                Job job = Job.from(row.optString("url"), row.optInt("format", -1), row.optString("title"));
                if (job != null) waiting.addLast(job);
            }
        } catch (JSONException ignored) {
            // An unreadable waiting list must not prevent recovery of the current download.
        }
    }

    Job current() {
        return Job.from(preferences.getString("url", null), preferences.getInt("format", -1),
                preferences.getString("title", ""));
    }

    boolean add(Job job) {
        if (waiting.size() >= MAX_WAITING) return false;
        waiting.addLast(job);
        return true;
    }

    Job next() {
        return waiting.pollFirst();
    }

    List<Job> snapshot() {
        return Collections.unmodifiableList(new ArrayList<>(waiting));
    }

    void save(Job active) {
        JSONArray pending = new JSONArray();
        for (Job job : waiting) {
            JSONObject row = new JSONObject();
            try {
                row.put("url", job.url);
                row.put("format", job.format);
                row.put("title", job.title);
            } catch (JSONException impossible) {
                throw new IllegalStateException(impossible);
            }
            pending.put(row);
        }
        SharedPreferences.Editor editor = preferences.edit().putString(PENDING, pending.toString());
        if (active == null) editor.remove("url").remove("format").remove("title");
        else editor.putString("url", active.url).putInt("format", active.format).putString("title", active.title);
        editor.apply();
    }
}
