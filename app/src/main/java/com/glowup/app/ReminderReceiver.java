package com.glowup.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class ReminderReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent ignored) {
        Reminder.schedule(context);          // ميعاد بكرة
        PendingResult pending = goAsync();   // قراية البيانات بعيد عن الخيط الرئيسي
        Context app = context.getApplicationContext();
        new Thread(() -> {
            try {
                Notifier.show(app);
            } finally {
                pending.finish();
            }
        }).start();
    }
}
