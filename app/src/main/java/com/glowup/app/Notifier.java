package com.glowup.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.util.Log;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;

/** يبني التنبيه اليومي من الحاجات الناقصة. */
final class Notifier {
    private static final int ID = 1;
    private static final String CHANNEL = "daily";

    /** يرجع false لو مفيش حاجة ناقصة (وما بيبعتش حاجة). */
    static boolean show(Context context) {
        String title = "Glow Up";
        String first = "سجل أكلك ومايتك وخطواتك النهارده.";
        String all = first;
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        try {
            String result = Python.getInstance().getModule("launcher").callAttr("reminder",
                    new File(context.getFilesDir(), "webapp").getAbsolutePath(),
                    new File(context.getFilesDir(), "data").getAbsolutePath()).toString();
            if (result.isEmpty()) {
                manager.cancel(ID);      // تنبيه قديم ما بقاش له لازمة
                return false;
            }
            JSONObject message = new JSONObject(result);
            JSONArray lines = message.getJSONArray("lines");
            StringBuilder text = new StringBuilder();
            for (int i = 0; i < lines.length(); i++) {
                if (i > 0) text.append('\n');
                text.append(lines.getString(i));
            }
            title = message.getString("title");
            first = lines.getString(0);
            all = text.toString();
        } catch (Exception e) {
            Log.e("GlowUp", "smart reminder failed", e);     // نبعت التذكير العادي
        }
        Notification.Builder builder;
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(new NotificationChannel(
                    CHANNEL, "التذكير اليومي", NotificationManager.IMPORTANCE_DEFAULT));
            builder = new Notification.Builder(context, CHANNEL);
        } else {
            builder = new Notification.Builder(context);
        }
        PendingIntent open = PendingIntent.getActivity(context, 0,
                new Intent(context, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        manager.notify(ID, builder.setSmallIcon(R.drawable.ic_notify)
                .setContentTitle(title)
                .setContentText(first)
                .setStyle(new Notification.BigTextStyle().bigText(all))
                .setContentIntent(open)
                .setAutoCancel(true)
                .build());
        return true;
    }
}
