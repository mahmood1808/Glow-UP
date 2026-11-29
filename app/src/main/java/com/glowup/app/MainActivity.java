package com.glowup.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import com.chaquo.python.Python;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

public class MainActivity extends Activity {
    private WebView web;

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
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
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
    }
}
