package com.glowup.app;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;

import java.util.Calendar;

/** تذكير يومي. أندرويد ممكن يأخره شوية عشان البطارية. */
final class Reminder {
    private static final String PREFS = "reminder";

    static void save(Context context, String time) {
        if (time == null || !time.matches("([01]\\d|2[0-3]):[0-5]\\d")) return;
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("time", time).apply();
        schedule(context);
    }

    static void schedule(Context context) {
        String time = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("time", null);
        if (time == null) return;
        Calendar next = Calendar.getInstance();
        next.set(Calendar.HOUR_OF_DAY, Integer.parseInt(time.substring(0, 2)));
        next.set(Calendar.MINUTE, Integer.parseInt(time.substring(3)));
        next.set(Calendar.SECOND, 0);
        next.set(Calendar.MILLISECOND, 0);
        if (next.getTimeInMillis() <= System.currentTimeMillis()) next.add(Calendar.DAY_OF_MONTH, 1);
        PendingIntent intent = PendingIntent.getBroadcast(context, 0,
                new Intent(context, ReminderReceiver.class),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        AlarmManager alarms = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next.getTimeInMillis(), intent);
    }
}
