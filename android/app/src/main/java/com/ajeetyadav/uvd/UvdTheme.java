package com.ajeetyadav.uvd;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;

import androidx.core.graphics.ColorUtils;

final class UvdTheme {
    static final String[] MODES = {"डार्क", "लाइट", "फोन की थीम"};
    static final String[] LAYOUTS = {"कार्ड", "कॉम्पैक्ट"};
    static final int DEFAULT_ACCENT = 0xff5947e8;

    final boolean dark;
    final boolean compact;
    final int background;
    final int surface;
    final int inset;
    final int border;
    final int text;
    final int secondary;
    final int accent;
    final int onAccent;
    final int status;

    static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("appearance", Context.MODE_PRIVATE);
    }

    UvdTheme(Context context) {
        SharedPreferences preferences = preferences(context);
        int mode = preferences.getInt("mode", 0);
        dark = mode == 0 || (mode == 2 &&
                (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                        == Configuration.UI_MODE_NIGHT_YES);
        compact = preferences.getInt("layout", 0) == 1;
        background = dark ? 0xff0b101a : 0xfff2f4fb;
        surface = dark ? 0xff141b2b : 0xffffffff;
        inset = dark ? 0xff101727 : 0xffeff1fa;
        border = dark ? 0xff303951 : 0xffcdd3e3;
        text = dark ? 0xfff7f8ff : 0xff172136;
        secondary = dark ? 0xffabb8d2 : 0xff4e5c75;
        status = dark ? 0xffa9b8ff : 0xff3d4b9f;
        accent = preferences.getInt("accent", DEFAULT_ACCENT) | 0xff000000;
        onAccent = ColorUtils.calculateContrast(Color.WHITE, accent)
                >= ColorUtils.calculateContrast(Color.BLACK, accent) ? Color.WHITE : Color.BLACK;
    }

    static GradientDrawable background(int color, float radius, int strokeColor, int strokeWidth) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(radius);
        if (strokeWidth > 0) shape.setStroke(strokeWidth, strokeColor);
        return shape;
    }
}
