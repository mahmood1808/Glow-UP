package com.glowup.app;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import com.chaquo.python.Python;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public class MainActivity extends Activity {
    private static final int ASK_NOTIFY = 1, ASK_STEPS = 2, PICK_FILE = 3, SAVE_FILE = 4;
    private WebView web;
    private ValueCallback<Uri[]> picking;
    private String pending;          // محتوى الملف لحد ما المستخدم يختار مكانه

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        web.addJavascriptInterface(new Bridge(), "AndroidApp");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                // أي رابط خارجي يفتح في المتصفح، عشان الجسر يفضل لصفحات التطبيق بس
                Uri url = request.getUrl();
                if ("127.0.0.1".equals(url.getHost())) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, url));
                return true;
            }
        });
        // من غير ده زرار "اختار ملف" ما بيعملش حاجة جوه WebView
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (picking != null) picking.onReceiveValue(null);
                picking = callback;
                Intent pick = new Intent(Intent.ACTION_GET_CONTENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                try {
                    startActivityForResult(pick, PICK_FILE);
                } catch (ActivityNotFoundException e) {
                    picking = null;
                    return false;
                }
                return true;
            }
        });
        showMessage("جاري تشغيل التطبيق...");

        new Thread(() -> {
            try {
                File appDir = new File(getFilesDir(), "webapp");
                delete(appDir);            // ملفات التطبيق بس، البيانات في فولدر data
                copyAssets("webapp", appDir);
                File dataDir = new File(getFilesDir(), "data");
                int port = Python.getInstance().getModule("launcher")
                        .callAttr("start", appDir.getAbsolutePath(), dataDir.getAbsolutePath())
                        .toInt();
                runOnUiThread(() -> web.loadUrl("http://127.0.0.1:" + port + "/"));
            } catch (Exception e) {
                Log.e("GlowUp", "start failed", e);
                runOnUiThread(() -> showMessage("التطبيق ما اشتغلش: " + e.getMessage()));
            }
        }).start();

        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, ASK_NOTIFY);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        StepService.start(this);     // يقرا اللي متجمع، أو يرجع الخدمة لو الموبايل قفلها
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        if (request == ASK_STEPS) {
            StepService.start(this);
            web.evaluateJavascript("document.dispatchEvent(new Event('steps-changed'))", null);
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (request == PICK_FILE && picking != null) {
            picking.onReceiveValue(uri == null ? null : new Uri[]{uri});
            picking = null;
        } else if (request == SAVE_FILE && pending != null) {
            if (uri != null) write(uri, pending);
            pending = null;
        }
    }

    private void write(Uri uri, String content) {
        String message = "اتحفظ الملف";
        try (OutputStream out = getContentResolver().openOutputStream(uri)) {
            if (out == null) throw new IOException("no stream");
            out.write(content.getBytes(StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException e) {
            Log.e("GlowUp", "save failed", e);
            message = "الملف ما اتحفظش، جرب مكان تاني";
        }
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    private void showMessage(String text) {
        String safe = text.replace("&", "&amp;").replace("<", "&lt;");
        web.loadDataWithBaseURL(null, "<html dir='rtl'><body style='background:#12323a;color:#fff;"
                + "font-family:sans-serif;text-align:center;padding-top:45vh'>" + safe
                + "</body></html>", "text/html", "UTF-8", null);
    }

    private static void delete(File file) {
        File[] children = file.listFiles();
        if (children != null) for (File child : children) delete(child);
        file.delete();
    }

    private void copyAssets(String path, File target) throws IOException {
        String[] children = getAssets().list(path);
        if (children != null && children.length > 0) {
            if (!target.isDirectory() && !target.mkdirs()) throw new IOException("mkdir " + target);
            for (String child : children) copyAssets(path + "/" + child, new File(target, child));
            return;
        }
        try (InputStream in = getAssets().open(path); OutputStream out = new FileOutputStream(target)) {
            byte[] buffer = new byte[8192];
            for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
        }
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    private class Bridge {
        @JavascriptInterface
        public void setReminder(String time) {
            Reminder.save(getApplicationContext(), time);
        }

        @JavascriptInterface
        public void testReminder() {
            new Thread(() -> {
                if (!Notifier.show(getApplicationContext())) {
                    runOnUiThread(() -> Toast.makeText(MainActivity.this,
                            "مفيش حاجة ناقصة، فمفيش تنبيه", Toast.LENGTH_LONG).show());
                } else if (!getSystemService(NotificationManager.class).areNotificationsEnabled()) {
                    runOnUiThread(() -> Toast.makeText(MainActivity.this,
                            "الإشعارات مقفولة. فعلها من إعدادات التطبيق", Toast.LENGTH_LONG).show());
                }
            }).start();
        }

        @JavascriptInterface
        public void setStepCounter(boolean on) {
            StepStore.setEnabled(getApplicationContext(), on);
            if (on) StepService.start(MainActivity.this);
            else StepService.stop(getApplicationContext());
        }

        @JavascriptInterface
        public String stepStatus() {
            if (StepService.sensor(getApplicationContext()) == null) return "nosensor";
            return StepService.allowed(getApplicationContext()) ? "ok" : "permission";
        }

        @JavascriptInterface
        public void askSteps() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 29) {
                    requestPermissions(new String[]{Manifest.permission.ACTIVITY_RECOGNITION},
                            ASK_STEPS);
                }
            });
        }

        @JavascriptInterface
        public void saveFile(String name, String content) {
            runOnUiThread(() -> {
                pending = content;
                Intent save = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType("application/json")
                        .putExtra(Intent.EXTRA_TITLE, name);
                try {
                    startActivityForResult(save, SAVE_FILE);
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, "مفيش تطبيق ملفات على الموبايل",
                            Toast.LENGTH_LONG).show();
                }
            });
        }
    }
}
