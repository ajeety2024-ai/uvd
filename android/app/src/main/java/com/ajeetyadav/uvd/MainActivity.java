package com.ajeetyadav.uvd;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.ContextThemeWrapper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.MediaController;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.VideoView;

import java.net.URI;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class MainActivity extends Activity {
    private static final int DOWNLOAD_STORAGE_PERMISSION = 1;
    private static final Pattern LINKS = Pattern.compile("https?://[^\\s<>\\p{Cntrl}]+", Pattern.CASE_INSENSITIVE);

    private EditText link;
    private ScrollView scroll;
    private Spinner format;
    private Button download;
    private Button open;
    private Button pause;
    private Button skip;
    private Button nextLink;
    private AppUpdates updates;
    private Button videoTab;
    private Button audioTab;
    private Button play;
    private ProgressBar progress;
    private TextView status;
    private TextView activeTitle;
    private TextView queuedTitles;
    private List<DownloadQueue.Job> shownQueue = Collections.emptyList();
    private TextView previewTitle;
    private TextView previewDetails;
    private ImageView thumbnail;
    private VideoView player;
    private LinearLayout previewCard;
    private LinearLayout manager;
    private UvdTheme theme;
    private boolean audio;
    private boolean wasBusy;
    private boolean wasPausable;
    private boolean followManager;
    private int videoSelection;
    private int audioSelection;
    private boolean changingFormat;
    private String previewLink;
    private VideoPreview preview;
    private final ExecutorService previewWorker = Executors.newSingleThreadExecutor();
    private Future<?> previewWork;
    private int previewVersion;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            render(DownloadService.state);
            handler.postDelayed(this, 400);
        }
    };

    @Override protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        theme = new UvdTheme(this);
        getWindow().setStatusBarColor(theme.background);
        getWindow().setNavigationBarColor(theme.background);
        getWindow().getDecorView().setSystemUiVisibility(theme.dark ? 0 :
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                | (Build.VERSION.SDK_INT >= 27 ? View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR : 0));
        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(theme.background);
        LinearLayout page = column();
        int edge = dp(theme.compact ? 12 : 16);
        page.setPadding(edge, dp(14), edge, dp(16));
        scroll.addView(page);
        setContentView(scroll);

        LinearLayout header = row();
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.mipmap.ic_launcher);
        header.addView(logo, new LinearLayout.LayoutParams(dp(38), dp(38)));
        TextView title = text("UVD", 26, true);
        title.setPadding(dp(10), 0, 0, 0);
        header.addView(title, weight());
        Button settings = button("थीम", false);
        settings.setOnClickListener(view -> showAppearance());
        header.addView(settings);
        add(page, header);
        Button update = button("ऐप अपडेट", false);
        add(page, update);
        updates = new AppUpdates(this, update, dialogTheme());
        if (savedState == null) updates.checkOnLaunch();

        LinearLayout source = card();
        LinearLayout input = row();
        link = new EditText(this);
        link.setSingleLine(true);
        link.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        link.setHint("वीडियो का लिंक");
        link.setTextColor(theme.text);
        link.setHintTextColor(theme.secondary);
        link.setTextSize(16);
        link.setMinHeight(dp(48));
        link.setPadding(dp(12), 0, dp(12), 0);
        link.setBackground(UvdTheme.background(theme.inset, dp(12), theme.border, dp(1)));
        input.addView(link, weight());
        Button paste = button("पेस्ट", false);
        paste.setOnClickListener(view -> pasteLink());
        addNext(input, paste);
        add(source, input);
        Button fetch = button("वीडियो का प्रीव्यू", true);
        fetch.setOnClickListener(view -> requestPreview());
        add(source, fetch);
        add(page, source);

        previewCard = card();
        thumbnail = new ImageView(this);
        thumbnail.setScaleType(ImageView.ScaleType.CENTER_CROP);
        thumbnail.setVisibility(View.GONE);
        previewCard.addView(thumbnail, new LinearLayout.LayoutParams(-1, dp(theme.compact ? 94 : 136)));
        player = new VideoView(this);
        player.setVisibility(View.GONE);
        previewCard.addView(player, new LinearLayout.LayoutParams(-1, dp(180)));
        previewTitle = text("", 17, true);
        previewTitle.setMaxLines(3);
        add(previewCard, previewTitle);
        previewDetails = text("", 14, false);
        add(previewCard, previewDetails);
        play = button("प्रीव्यू चलाएँ", false);
        play.setVisibility(View.GONE);
        play.setOnClickListener(view -> playPreview());
        player.setOnErrorListener((view, what, extra) -> {
            stopPreviewPlayback();
            previewDetails.setText("इस लिंक का प्लेबैक उपलब्ध नहीं है।");
            return true;
        });
        add(previewCard, play);
        previewCard.setVisibility(View.GONE);
        add(page, previewCard);

        LinearLayout formats = card();
        LinearLayout tabs = row();
        videoTab = button("MP4 वीडियो", true);
        audioTab = button("MP3 ऑडियो", false);
        tabs.addView(videoTab, weight());
        LinearLayout.LayoutParams audioWidth = weight();
        audioWidth.leftMargin = dp(8);
        tabs.addView(audioTab, audioWidth);
        videoTab.setOnClickListener(view -> selectFormat(false));
        audioTab.setOnClickListener(view -> selectFormat(true));
        add(formats, tabs);
        format = new Spinner(new ContextThemeWrapper(this, dialogTheme()));
        format.setMinimumHeight(dp(48));
        format.setBackgroundTintList(ColorStateList.valueOf(theme.secondary));
        format.setContentDescription("डाउनलोड क्वालिटी");
        add(formats, format);
        download = button("डाउनलोड करें", true);
        download.setOnClickListener(view -> startDownload());
        add(formats, download);
        add(page, formats);

        manager = card();
        add(manager, text("Download Manager", 19, true));
        activeTitle = text("", 15, true);
        activeTitle.setMaxLines(2);
        add(manager, activeTitle);
        status = text("", 14, false);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        add(manager, status);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(ColorStateList.valueOf(theme.accent));
        progress.setIndeterminateTintList(ColorStateList.valueOf(theme.accent));
        add(manager, progress);
        LinearLayout controls = row();
        pause = button("Pause", false);
        pause.setOnClickListener(view -> {
            if (DownloadService.state.paused) control(DownloadService.RESUME, true);
            else control(DownloadService.PAUSE, false);
        });
        controls.addView(pause, weight());
        skip = button("Skip", false);
        skip.setOnClickListener(view -> control(DownloadService.SKIP, true));
        addNext(controls, skip);
        add(manager, controls);
        open = button("सेव हुई फ़ाइल खोलें", false);
        open.setOnClickListener(view -> openFile());
        add(manager, open);
        queuedTitles = text("", 14, false);
        queuedTitles.setVisibility(View.GONE);
        add(manager, queuedTitles);
        nextLink = button("अगला लिंक डालें", false);
        nextLink.setOnClickListener(view -> {
            followManager = false;
            scroll.smoothScrollTo(0, 0);
        });
        add(manager, nextLink);
        add(page, manager);

        link.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {
                if (previewLink != null && !previewLink.equals(firstLink(s))) clearPreview();
            }
            @Override public void afterTextChanged(Editable s) {}
        });

        if (savedState != null) {
            videoSelection = savedState.getInt("videoSelection");
            audioSelection = savedState.getInt("audioSelection");
            link.setText(savedState.getString("link"));
        }
        selectFormat(savedState != null && savedState.getBoolean("audio"));
        if (savedState == null) receiveLink(getIntent());
        else if (savedState.getBoolean("previewRequested")) requestPreview();
        page.setFocusableInTouchMode(true);
        page.requestFocus();
        DownloadService.restorePaused(this);
        render(DownloadService.state);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("link", link.getText().toString());
        rememberFormat();
        state.putInt("videoSelection", videoSelection);
        state.putInt("audioSelection", audioSelection);
        state.putBoolean("audio", audio);
        state.putBoolean("previewRequested", previewLink != null);
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        receiveLink(intent);
        if (Intent.ACTION_MAIN.equals(intent.getAction()) && intent.hasCategory(Intent.CATEGORY_LAUNCHER)) {
            updates.checkOnLaunch();
        }
    }

    @Override protected void onStart() {
        super.onStart();
        handler.post(refresh);
    }

    @Override protected void onStop() {
        handler.removeCallbacks(refresh);
        stopPreviewPlayback();
        super.onStop();
    }

    @Override protected void onResume() {
        super.onResume();
        updates.onResume();
    }

    @Override protected void onPause() {
        updates.onPause();
        super.onPause();
    }

    @Override protected void onDestroy() {
        previewVersion++;
        previewWorker.shutdownNow();
        updates.close();
        super.onDestroy();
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
        followManager = false;
        scroll.post(() -> scroll.smoothScrollTo(0, 0));
        requestPreview();
    }

    private void pasteLink() {
        ClipboardManager clipboard = getSystemService(ClipboardManager.class);
        if (clipboard.hasPrimaryClip()) {
            CharSequence value = clipboard.getPrimaryClip().getItemAt(0).getText();
            String url = firstLink(value);
            if (url != null) {
                link.setText(url);
                requestPreview();
                return;
            }
        }
        link.setError("कॉपी किया हुआ वीडियो लिंक नहीं मिला।");
    }

    private void rememberFormat() {
        int selection = format.getSelectedItemPosition();
        if (selection < 0 || changingFormat) return;
        if (audio) audioSelection = selection;
        else videoSelection = selection;
    }

    private void selectFormat(boolean audioSelected) {
        rememberFormat();
        changingFormat = true;
        audio = audioSelected;
        videoTab.setSelected(!audio);
        audioTab.setSelected(audio);
        paintButton(videoTab, !audio);
        paintButton(audioTab, audio);
        int boundary = DownloadService.VIDEO_HEIGHTS.length;
        String[] names = Arrays.copyOfRange(DownloadService.FORMATS, audio ? boundary : 0,
                audio ? DownloadService.FORMATS.length : boundary);
        ArrayAdapter<String> choices = new ArrayAdapter<String>(format.getContext(),
                android.R.layout.simple_spinner_item, names) {
            @Override public View getView(int position, View item, ViewGroup parent) {
                TextView label = (TextView) super.getView(position, item, parent);
                label.setTextColor(theme.text);
                label.setTextSize(16);
                return label;
            }

            @Override public View getDropDownView(int position, View item, ViewGroup parent) {
                TextView label = (TextView) super.getDropDownView(position, item, parent);
                label.setTextColor(theme.text);
                label.setBackgroundColor(theme.surface);
                return label;
            }
        };
        choices.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        format.setAdapter(choices);
        format.setSelection(audio ? audioSelection : videoSelection);
        changingFormat = false;
    }

    private void requestPreview() {
        String url = firstLink(link.getText());
        if (url == null) {
            link.setError("सही वीडियो लिंक डालें।");
            return;
        }
        clearPreview();
        previewLink = url;
        int version = previewVersion;
        previewCard.setVisibility(View.VISIBLE);
        previewTitle.setText("प्रीव्यू लोड हो रहा है…");
        previewDetails.setText("");
        previewWork = previewWorker.submit(() -> {
            VideoPreview loaded;
            try {
                loaded = VideoPreview.load(getApplicationContext(), url);
            } catch (Exception ignored) {
                loaded = null;
            }
            VideoPreview result = loaded;
            handler.post(() -> {
                if (version != previewVersion || isDestroyed()) return;
                preview = result;
                if (result == null) {
                    previewTitle.setText("प्रीव्यू नहीं मिल पाया");
                    previewDetails.setText("डाउनलोड करके देख सकते हैं।");
                    return;
                }
                previewTitle.setText(result.title);
                previewDetails.setText(result.details);
                previewDetails.setVisibility(result.details.isEmpty() ? View.GONE : View.VISIBLE);
                thumbnail.setImageBitmap(result.thumbnail);
                thumbnail.setVisibility(result.thumbnail == null ? View.GONE : View.VISIBLE);
                play.setVisibility(result.playback == null ? View.GONE : View.VISIBLE);
            });
        });
    }

    private void clearPreview() {
        if (previewWork != null) previewWork.cancel(true);
        previewVersion++;
        previewLink = null;
        preview = null;
        stopPreviewPlayback();
        thumbnail.setImageDrawable(null);
        thumbnail.setVisibility(View.GONE);
        play.setVisibility(View.GONE);
        previewDetails.setVisibility(View.VISIBLE);
        previewCard.setVisibility(View.GONE);
    }

    private void playPreview() {
        if (preview == null || preview.playback == null) return;
        thumbnail.setVisibility(View.GONE);
        player.setVisibility(View.VISIBLE);
        player.setMediaController(new MediaController(this));
        player.setVideoURI(preview.playback, preview.headers);
        player.start();
    }

    private void stopPreviewPlayback() {
        if (player == null || player.getVisibility() != View.VISIBLE) return;
        player.stopPlayback();
        player.setVisibility(View.GONE);
        thumbnail.setVisibility(preview != null && preview.thumbnail != null ? View.VISIBLE : View.GONE);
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
        if (preview != null && url.equals(previewLink)) work.putExtra("title", preview.title);
        int selection = format.getSelectedItemPosition();
        work.putExtra("format", selection + (audio ? DownloadService.VIDEO_HEIGHTS.length : 0));
        try {
            boolean starting = !DownloadService.state.busy && !DownloadService.state.paused;
            if (starting) followManager = true;
            startForegroundService(work);
            download.setEnabled(false);
            if (starting) scroll.post(() -> scroll.smoothScrollTo(0, manager.getBottom()));
        } catch (IllegalStateException exception) {
            status.setText("डाउनलोड शुरू नहीं हुआ। फिर से दबाएँ।");
        }
    }

    private void control(String action, boolean foreground) {
        Intent intent = new Intent(this, DownloadService.class).setAction(action);
        try {
            if (foreground) startForegroundService(intent);
            else startService(intent);
        } catch (IllegalStateException ignored) {
            status.setText("फिर से कोशिश करें।");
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
        List<DownloadQueue.Job> waiting = DownloadService.waiting;
        boolean occupied = state.busy || state.paused;
        String action = occupied ? "कतार में जोड़ें" : "डाउनलोड करें";
        if (!action.contentEquals(download.getText())) download.setText(action);
        download.setEnabled(waiting.size() < DownloadQueue.MAX_WAITING);
        download.setAlpha(download.isEnabled() ? 1f : .55f);
        DownloadQueue.Job job = DownloadService.displayedJob;
        if (job != null && !job.title.contentEquals(activeTitle.getText())) activeTitle.setText(job.title);
        activeTitle.setVisibility(job == null ? View.GONE : View.VISIBLE);
        nextLink.setVisibility(occupied ? View.VISIBLE : View.GONE);
        if (shownQueue != waiting) {
            shownQueue = waiting;
            StringBuilder label = new StringBuilder("कतार में · ").append(waiting.size());
            int shown = Math.min(5, waiting.size());
            for (int index = 0; index < shown; index++) {
                DownloadQueue.Job queued = waiting.get(index);
                label.append("\n").append(index + 1).append(". ").append(queued.title)
                        .append(" · ").append(DownloadService.FORMATS[queued.format]);
            }
            if (shown < waiting.size()) label.append("\nऔर ").append(waiting.size() - shown);
            queuedTitles.setText(label);
            queuedTitles.setVisibility(waiting.isEmpty() ? View.GONE : View.VISIBLE);
        }
        progress.setVisibility(state.busy || (state.paused && state.percent >= 0) ? View.VISIBLE : View.GONE);
        progress.setIndeterminate(state.busy && state.percent < 0);
        if (state.percent >= 0) progress.setProgress(state.percent);
        if (!state.message.contentEquals(status.getText())) status.setText(state.message);
        open.setVisibility(state.file == null ? View.GONE : View.VISIBLE);
        pause.setVisibility(state.canPause || state.paused ? View.VISIBLE : View.GONE);
        String pauseLabel = state.paused ? "Resume" : "Pause";
        if (!pauseLabel.contentEquals(pause.getText())) pause.setText(pauseLabel);
        skip.setVisibility(state.canSkip ? View.VISIBLE : View.GONE);
        if (followManager && ((state.busy && !wasBusy) || (state.canPause && !wasPausable))) {
            scroll.post(() -> scroll.smoothScrollTo(0, manager.getBottom()));
        }
        wasBusy = state.busy;
        wasPausable = state.canPause;
    }

    private void showAppearance() {
        ContextThemeWrapper context = new ContextThemeWrapper(this, dialogTheme());
        SharedPreferences prefs = UvdTheme.preferences(this);
        LinearLayout content = column();
        content.setPadding(dp(20), dp(8), dp(20), 0);
        add(content, text("थीम", 15, true));
        Spinner modes = appearanceChoices(context, UvdTheme.MODES, prefs.getInt("mode", 0));
        add(content, modes);
        add(content, text("लेआउट", 15, true));
        Spinner layouts = appearanceChoices(context, UvdTheme.LAYOUTS, prefs.getInt("layout", 0));
        add(content, layouts);
        add(content, text("बटन का रंग (#RRGGBB)", 15, true));
        EditText color = new EditText(context);
        color.setSingleLine(true);
        color.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        color.setText(String.format(Locale.ROOT, "#%06X", theme.accent & 0xffffff));
        add(content, color);
        AlertDialog dialog = new AlertDialog.Builder(context)
                .setTitle("UVD का रूप बदलें")
                .setView(content)
                .setNegativeButton("बंद करें", null)
                .setNeutralButton("डिफ़ॉल्ट", (view, which) -> {
                    prefs.edit().clear().apply();
                    recreate();
                })
                .setPositiveButton("लागू करें", null)
                .create();
        dialog.setOnShowListener(view -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(
                button -> {
                    String hex = color.getText().toString().trim();
                    if (!hex.matches("#[0-9a-fA-F]{6}")) {
                        color.setError("#5947E8 जैसे छह अंक या अक्षर डालें।");
                        return;
                    }
                    prefs.edit().putInt("mode", modes.getSelectedItemPosition())
                            .putInt("layout", layouts.getSelectedItemPosition())
                            .putInt("accent", Color.parseColor(hex)).apply();
                    dialog.dismiss();
                    recreate();
                }));
        dialog.show();
    }

    private Spinner appearanceChoices(ContextThemeWrapper context, String[] options, int selected) {
        Spinner spinner = new Spinner(context);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(context, android.R.layout.simple_spinner_item, options);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(adapter);
        spinner.setSelection(selected);
        spinner.setMinimumHeight(dp(48));
        return spinner;
    }

    private int dialogTheme() {
        return theme.dark ? android.R.style.Theme_Material_Dialog_Alert
                : android.R.style.Theme_Material_Light_Dialog_Alert;
    }

    private LinearLayout card() {
        LinearLayout card = column();
        int padding = dp(theme.compact ? 10 : 14);
        card.setPadding(padding, padding, padding, padding);
        card.setBackground(UvdTheme.background(theme.surface, dp(theme.compact ? 10 : 20),
                theme.border, dp(1)));
        return card;
    }

    private LinearLayout column() {
        LinearLayout result = new LinearLayout(this);
        result.setOrientation(LinearLayout.VERTICAL);
        return result;
    }

    private LinearLayout row() {
        LinearLayout result = new LinearLayout(this);
        result.setGravity(Gravity.CENTER_VERTICAL);
        return result;
    }

    private LinearLayout.LayoutParams weight() {
        return new LinearLayout.LayoutParams(0, -2, 1);
    }

    private void addNext(LinearLayout parent, View child) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, -2);
        params.leftMargin = dp(8);
        parent.addView(child, params);
    }

    private TextView text(String label, int size, boolean strong) {
        TextView view = new TextView(this);
        view.setText(label);
        view.setTextSize(size);
        view.setTextColor(strong ? theme.text : theme.secondary);
        if (strong) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private Button button(String label, boolean primary) {
        Button view = new Button(this);
        view.setText(label);
        view.setAllCaps(false);
        view.setTextSize(15);
        view.setMinHeight(dp(48));
        view.setMinimumWidth(0);
        view.setPadding(dp(12), dp(8), dp(12), dp(8));
        view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        paintButton(view, primary);
        return view;
    }

    private void paintButton(Button button, boolean primary) {
        button.setTextColor(primary ? theme.onAccent : theme.text);
        button.setBackground(UvdTheme.background(primary ? theme.accent : theme.inset,
                dp(theme.compact ? 8 : 13), theme.border, primary ? 0 : dp(1)));
    }

    private int dp(int size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }

    private void add(LinearLayout page, View child) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = dp(theme.compact ? 6 : 10);
        page.addView(child, params);
    }
}
