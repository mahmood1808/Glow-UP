package com.glowup.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.AtomicFile;
import android.util.Log;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.TimeZone;

/** يحفظ خطوات كل يوم، ويكتبها في الملف اللي تطبيق Python بيقراه. */
final class StepStore {
    private static final String PREFS = "steps";
    private static final int KEEP_DAYS = 400;

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean enabled(Context context) {
        return prefs(context).getBoolean("enabled", false);
    }

    static synchronized void setEnabled(Context context, boolean on) {
        SharedPreferences.Editor edit = prefs(context).edit().putBoolean("enabled", on);
        // بعد الإيقاف ننسى آخر قراية، عشان خطوات فترة الإيقاف ما تتعدش
        if (!on) edit.remove("total");
        edit.apply();
    }

    static synchronized long today(Context context) {
        String key = StepMath.day(System.currentTimeMillis(), TimeZone.getDefault());
        return read(context).optLong(key, 0);
    }

    static synchronized void record(Context context, long total, long time) {
        SharedPreferences p = prefs(context);
        if (!p.getBoolean("enabled", false)) return;
        int boot = Settings.Global.getInt(context.getContentResolver(), Settings.Global.BOOT_COUNT, 0);
        long lastTotal = p.getLong("total", -1);
        long lastTime = p.getLong("time", time);
        if (time < lastTime) return;
        long bootTime = System.currentTimeMillis() - SystemClock.elapsedRealtime();
        Map<String, Long> added = StepMath.added(lastTotal, lastTime,
                boot != p.getInt("boot", boot), total, time, bootTime, TimeZone.getDefault());
        if (!added.isEmpty()) {
            JSONObject days = read(context);
            try {
                for (Map.Entry<String, Long> e : added.entrySet()) {
                    days.put(e.getKey(), days.optLong(e.getKey(), 0) + e.getValue());
                }
                trim(days);
                write(context, days.toString());
            } catch (JSONException | IOException e) {
                Log.e("GlowUp", "steps not saved", e);
                return;                // نحاول تاني بنفس نقطة البداية
            }
        }
        p.edit().putLong("total", total).putLong("time", time).putInt("boot", boot).apply();
    }

    private static void trim(JSONObject days) {
        if (days.length() <= KEEP_DAYS) return;
        List<String> keys = new ArrayList<>();
        for (Iterator<String> it = days.keys(); it.hasNext(); ) keys.add(it.next());
        Collections.sort(keys);
        for (String key : keys.subList(0, keys.size() - KEEP_DAYS)) days.remove(key);
    }

    private static File file(Context context) {
        return new File(new File(context.getFilesDir(), "data"), "phone_steps.json");
    }

    private static JSONObject read(Context context) {
        try {
            byte[] bytes = new AtomicFile(file(context)).readFully();
            return new JSONObject(new String(bytes, StandardCharsets.UTF_8));
        } catch (IOException | JSONException e) {
            return new JSONObject();
        }
    }

    private static void write(Context context, String text) throws IOException {
        File target = file(context);
        File dir = target.getParentFile();
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("mkdir " + dir);
        File temp = new File(dir, "phone_steps.tmp");
        try (OutputStream out = new FileOutputStream(temp)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
        }
        if (!temp.renameTo(target)) throw new IOException("rename " + target);
    }
}
