package com.glowup.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

public class ReminderReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent ignored) {
        NotificationManager manager =
                (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        Notification.Builder builder;
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(new NotificationChannel(
                    "daily", "التذكير اليومي", NotificationManager.IMPORTANCE_DEFAULT));
            builder = new Notification.Builder(context, "daily");
        } else {
            builder = new Notification.Builder(context);
        }
        PendingIntent open = PendingIntent.getActivity(context, 0,
                new Intent(context, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        manager.notify(1, builder.setSmallIcon(R.drawable.ic_notify)
                .setContentTitle("Glow Up")
                .setContentText("أكلت إيه النهارده؟ سجل أكلك ومايتك وخطواتك.")
                .setContentIntent(open)
                .setAutoCancel(true)
                .build());
        Reminder.schedule(context);
    }
}
