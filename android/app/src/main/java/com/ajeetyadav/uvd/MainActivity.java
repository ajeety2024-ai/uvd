package com.ajeetyadav.uvd;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import java.net.URI;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class MainActivity extends Activity {
    private static final int DOWNLOAD_STORAGE_PERMISSION = 1;
    private static final Pattern LINKS = Pattern.compile("https?://[^\\s<>\\p{Cntrl}]+", Pattern.CASE_INSENSITIVE);

    private EditText link;
    private Spinner format;
    private Button download;
    private Button open;
    private ProgressBar progress;
    private TextView status;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            render(DownloadService.state);
            handler.postDelayed(this, 400);
        }
    };

    @Override protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        ScrollView scroll = new ScrollView(this);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(24), dp(24), dp(24), dp(24));
        scroll.addView(page);
        setContentView(scroll);

        TextView title = new TextView(this);
        title.setTextSize(30);
        title.setText("UVD");
        add(page, title);

        TextView guide = new TextView(this);
        guide.setText("वीडियो में Share दबाकर UVD चुनें, या यहाँ उसका लिंक डालें।");
        add(page, guide);

        link = new EditText(this);
        link.setSingleLine(true);
        link.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        link.setHint("वीडियो का लिंक");
        add(page, link);

        format = new Spinner(this);
        ArrayAdapter<String> choices = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item,
                DownloadService.FORMATS);
        choices.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        format.setAdapter(choices);
        format.setMinimumHeight(dp(48));
        format.setContentDescription("वीडियो क्वालिटी या MP3 चुनें");
        add(page, format);

        download = new Button(this);
        download.setText("डाउनलोड करें");
        download.setOnClickListener(view -> startDownload());
        add(page, download);

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(ColorStateList.valueOf(getColor(R.color.primary)));
        add(page, progress);

        status = new TextView(this);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        add(page, status);

        open = new Button(this);
        open.setText("सेव हुई फ़ाइल खोलें");
        open.setOnClickListener(view -> openFile());
        add(page, open);

        if (savedState == null) {
            receiveLink(getIntent());
        } else {
            link.setText(savedState.getString("link"));
            format.setSelection(savedState.getInt("format"));
        }
        page.setFocusableInTouchMode(true);
        page.requestFocus();
        render(DownloadService.state);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("link", link.getText().toString());
        state.putInt("format", format.getSelectedItemPosition());
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        receiveLink(intent);
    }

    @Override protected void onStart() {
        super.onStart();
        handler.post(refresh);
    }

    @Override protected void onStop() {
        handler.removeCallbacks(refresh);
        super.onStop();
    }

    private void receiveLink(Intent intent) {
        if (!Intent.ACTION_SEND.equals(intent.getAction())) return;
        CharSequence shared;
        try {
            shared = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
            if (shared == null && intent.getClipData() != null) {
                shared = intent.getClipData().getItemAt(0).getText();
            }
        } catch (RuntimeException invalidShare) {
            shared = null;
        }
        String url = firstLink(shared);
        if (url == null) {
            link.setError("शेयर में वीडियो का लिंक नहीं मिला।");
            return;
        }
        link.setText(url);
        link.setError(null);
    }

    static String firstLink(CharSequence text) {
        if (text == null || text.length() > 65536) return null;
        Matcher matches = LINKS.matcher(text);
        while (matches.find()) {
            String candidate = matches.group();
            while (!candidate.isEmpty() && ".,;!)]}\"'".indexOf(candidate.charAt(candidate.length() - 1)) >= 0) {
                candidate = candidate.substring(0, candidate.length() - 1);
            }
            try {
                URI uri = URI.create(candidate);
                if (uri.getHost() != null && uri.getRawUserInfo() == null && candidate.length() <= 8192) {
                    return candidate;
                }
            } catch (IllegalArgumentException ignored) {
                // A shared message can contain more than one link.
            }
        }
        return null;
    }

    private void startDownload() {
        String url = firstLink(link.getText());
        if (url == null) {
            link.setError("सही http या https वाला वीडियो लिंक डालें।");
            return;
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE},
                    DOWNLOAD_STORAGE_PERMISSION);
            return;
        }
        Intent work = new Intent(this, DownloadService.class);
        work.putExtra("url", url);
        work.putExtra("format", format.getSelectedItemPosition());
        try {
            startForegroundService(work);
            download.setEnabled(false);
        } catch (IllegalStateException exception) {
            status.setText("डाउनलोड शुरू नहीं हुआ। फिर से दबाएँ।");
        }
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != DOWNLOAD_STORAGE_PERMISSION) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            startDownload();
        } else {
            Toast.makeText(this, "डाउनलोड सेव करने के लिए फ़ाइलों की अनुमति दें।", Toast.LENGTH_LONG).show();
        }
    }

    private void openFile() {
        Uri file = DownloadService.state.file;
        if (file == null) return;
        Intent view = new Intent(Intent.ACTION_VIEW, file);
        view.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivity(view);
        } catch (ActivityNotFoundException exception) {
            status.setText("फ़ाइल Downloads/UVD में है। उसे अपने फ़ाइल मैनेजर से खोलें।");
        }
    }

    private void render(DownloadService.State state) {
        download.setEnabled(!state.busy);
        progress.setVisibility(state.busy ? View.VISIBLE : View.GONE);
        progress.setIndeterminate(state.percent < 0);
        if (state.percent >= 0) progress.setProgress(state.percent);
        if (!state.message.contentEquals(status.getText())) status.setText(state.message);
        open.setVisibility(state.file == null ? View.GONE : View.VISIBLE);
    }

    private int dp(int size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }

    private void add(LinearLayout page, View child) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = dp(14);
        page.addView(child, params);
    }
}
