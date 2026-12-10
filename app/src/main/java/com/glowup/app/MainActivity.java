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
import android.graphics.Color;
import android.util.Log;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.Window;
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
    private boolean shown;
    private String pending;          // محتوى الملف لحد ما المستخدم يختار مكانه

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        web.setBackgroundColor(0xFF12323A);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setVerticalScrollBarEnabled(false);
        web.setHorizontalScrollBarEnabled(false);
        web.setLongClickable(false);
        web.setOnLongClickListener(v -> true);
        web.setHapticFeedbackEnabled(false);
        setContentView(web);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setTextZoom(100);
        web.addJavascriptInterface(new Bridge(), "AndroidApp");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                if (url != null && url.startsWith("http://127.0.0.1")) {
                    if (!shown) {
                        shown = true;
                        view.setAlpha(0f);
                        view.animate().alpha(1f).setDuration(260).start();
                    }
                }
            }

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
        web.loadDataWithBaseURL(null, SPLASH, "text/html", "UTF-8", null);

        final long started = System.currentTimeMillis();
        new Thread(() -> {
            try {
                File appDir = new File(getFilesDir(), "webapp");
                delete(appDir);            // ملفات التطبيق بس، البيانات في فولدر data
                copyAssets("webapp", appDir);
                File dataDir = new File(getFilesDir(), "data");
                int port = Python.getInstance().getModule("launcher")
                        .callAttr("start", appDir.getAbsolutePath(), dataDir.getAbsolutePath())
                        .toInt();
                // الشاشة الافتتاحية تفضل ثانية على الأقل عشان ما تبقاش وميض
                long wait = 900 - (System.currentTimeMillis() - started);
                if (wait > 0) Thread.sleep(wait);
                runOnUiThread(() -> web.loadUrl("http://127.0.0.1:" + port + "/"));
            } catch (Exception e) {
                Log.e("GlowUp", "start failed", e);
                runOnUiThread(() -> showError(String.valueOf(e.getMessage())));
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

    private void showError(String detail) {
        String safe = detail.replace("&", "&amp;").replace("<", "&lt;");
        web.loadDataWithBaseURL(null, ERROR.replace("%DETAIL%", safe), "text/html", "UTF-8", null);
    }

    private void bars(String color) {
        Window w = getWindow();
        int c = Color.parseColor(color);
        w.setStatusBarColor(c);
        w.setNavigationBarColor(c);
    }

    private static final String STYLE = """
        <meta name='viewport' content='width=device-width,initial-scale=1'>
        <style>
        *{box-sizing:border-box;margin:0}
        html,body{height:100%;background:#12323a;color:#fff;font-family:sans-serif;overflow:hidden}
        body{display:flex;flex-direction:column;align-items:center;justify-content:center;
          background:radial-gradient(120% 80% at 50% 38%,#1c4a53 0%,#12323a 55%,#0b1f25 100%)}
        </style>
        """;

    private static final String SPLASH = "<html dir='rtl'><head>" + STYLE + """
        <style>
        .logo{width:112px;height:112px;animation:pop .7s cubic-bezier(.2,1.3,.3,1) both}
        .ring{fill:none;stroke:#2f6f72;stroke-width:7}
        .arc{fill:none;stroke:#52bdb5;stroke-width:7;stroke-linecap:round;
          stroke-dasharray:90 200;transform-origin:50% 50%;animation:spin 1.3s linear infinite}
        .dot{fill:#e0ad4c;animation:pulse 1.3s ease-in-out infinite;transform-origin:50% 50%}
        h1{font-size:30px;letter-spacing:.5px;margin-top:22px;animation:up .6s .15s both}
        p{margin-top:8px;font-size:14px;color:#9fc3c4;animation:up .6s .3s both}
        .bar{position:absolute;bottom:12vh;width:120px;height:3px;border-radius:2px;
          background:#ffffff1f;overflow:hidden}
        .bar i{display:block;height:100%;width:40%;border-radius:2px;background:#52bdb5;
          animation:slide 1.2s ease-in-out infinite}
        @keyframes spin{to{transform:rotate(360deg)}}
        @keyframes pop{from{opacity:0;transform:scale(.6)}}
        @keyframes up{from{opacity:0;transform:translateY(10px)}}
        @keyframes pulse{50%{transform:scale(1.25)}}
        @keyframes slide{from{transform:translateX(-120%)}to{transform:translateX(320%)}}
        </style></head><body>
        <svg class='logo' viewBox='0 0 100 100'>
          <circle class='ring' cx='50' cy='50' r='34'/>
          <circle class='arc' cx='50' cy='50' r='34'/>
          <circle class='dot' cx='50' cy='50' r='7'/>
        </svg>
        <h1>Glow Up</h1><p>رحلتك بتبدأ من هنا</p>
        <div class='bar'><i></i></div>
        </body></html>
        """;

    private static final String ERROR = "<html dir='rtl'><head>" + STYLE + """
        <style>
        .box{padding:0 32px;text-align:center;max-width:360px}
        .mark{width:64px;height:64px;border-radius:50%;background:#ffffff14;display:grid;
          place-items:center;margin:0 auto 18px;font-size:30px}
        h2{font-size:20px;margin-bottom:8px}
        p{color:#9fc3c4;font-size:14px;line-height:1.6}
        small{display:block;margin-top:12px;color:#6f9496;font-size:11px;direction:ltr;word-break:break-all}
        button{margin-top:22px;border:0;border-radius:14px;padding:14px 36px;font-size:16px;
          background:#52bdb5;color:#0b1f25;font-weight:bold;transition:transform .12s}
        button:active{transform:scale(.94)}
        </style></head><body><div class='box'>
        <div class='mark'>!</div>
        <h2>التطبيق ما فتحش</h2>
        <p>حصلت مشكلة وإحنا بنجهز البيانات. بياناتك في أمان، جرب تفتحه تاني.</p>
        <small>%DETAIL%</small>
        <button onclick='AndroidApp.restart()'>حاول تاني</button>
        </div></body></html>
        """;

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
        public void haptic(String kind) {
            runOnUiThread(() -> {
                int type;
                if ("success".equals(kind)) {
                    type = Build.VERSION.SDK_INT >= 30 ? HapticFeedbackConstants.CONFIRM
                            : HapticFeedbackConstants.LONG_PRESS;
                } else if ("warn".equals(kind)) {
                    type = Build.VERSION.SDK_INT >= 30 ? HapticFeedbackConstants.REJECT
                            : HapticFeedbackConstants.LONG_PRESS;
                } else {
                    type = Build.VERSION.SDK_INT >= 23 ? HapticFeedbackConstants.CONTEXT_CLICK
                            : HapticFeedbackConstants.VIRTUAL_KEY;
                }
                web.performHapticFeedback(type, HapticFeedbackConstants.FLAG_IGNORE_VIEW_SETTING);
            });
        }

        @JavascriptInterface
        public void setBars(String color) {
            runOnUiThread(() -> {
                try { bars(color); } catch (IllegalArgumentException ignored) { }
            });
        }

        @JavascriptInterface
        public void restart() {
            runOnUiThread(MainActivity.this::recreate);
        }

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
