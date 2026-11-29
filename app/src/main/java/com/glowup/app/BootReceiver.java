package com.glowup.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** يرجع التذكير وعد الخطوات بعد إعادة تشغيل الموبايل أو تحديث التطبيق. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(action)
                || Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            Reminder.schedule(context);
            StepService.start(context);
        }
    }
}
