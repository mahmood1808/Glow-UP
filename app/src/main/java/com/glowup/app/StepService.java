package com.glowup.app;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Build;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.Log;

/** خدمة بإشعار ثابت: أندرويد ما بيوصلش قرايات الحساس لتطبيق مقفول من غيرها. */
public class StepService extends Service implements SensorEventListener {
    private static final int ID = 2;
    private static final String CHANNEL = "steps";
    private SensorManager sensors;
    private boolean listening;
    private long shown = -1;

    static Sensor sensor(Context context) {
        SensorManager manager = (SensorManager) context.getSystemService(Context.SENSOR_SERVICE);
        return manager.getDefaultSensor(Sensor.TYPE_STEP_COUNTER);
    }

    static boolean allowed(Context context) {
        return Build.VERSION.SDK_INT < 29
                || context.checkSelfPermission(Manifest.permission.ACTIVITY_RECOGNITION)
                == PackageManager.PERMISSION_GRANTED;
    }

    /** يشغل الخدمة لو العد متفعل والإذن موجود. */
    static void start(Context context) {
        if (!StepStore.enabled(context) || !allowed(context) || sensor(context) == null) return;
        try {
            Intent intent = new Intent(context, StepService.class);
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent);
            else context.startService(intent);
        } catch (RuntimeException e) {
            Log.e("GlowUp", "step service not started", e);
        }
    }

    static void stop(Context context) {
        context.stopService(new Intent(context, StepService.class));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_HEALTH);
            } else {
                startForeground(ID, notification());
            }
        } catch (RuntimeException e) {
            Log.e("GlowUp", "step service not allowed", e);
            stopSelf();
            return START_NOT_STICKY;
        }
        Sensor counter = sensor(this);
        if (!StepStore.enabled(this) || !allowed(this) || counter == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!listening) {
            sensors = (SensorManager) getSystemService(Context.SENSOR_SERVICE);
            // نسمح بتجميع القرايات لحد دقيقة عشان البطارية
            listening = sensors.registerListener(this, counter,
                    SensorManager.SENSOR_DELAY_NORMAL, 60_000_000);
        } else {
            sensors.flush(this);       // التطبيق اتفتح: هات اللي متجمع دلوقتي
        }
        return START_STICKY;
    }

    @Override
    public void onSensorChanged(SensorEvent event) {
        long now = System.currentTimeMillis();
        long time = now - (SystemClock.elapsedRealtimeNanos() - event.timestamp) / 1_000_000;
        // بعض الأجهزة توقيت الحساس فيها مش مظبوط
        if (time > now || now - time > 24L * 60 * 60 * 1000) time = now;
        StepStore.record(this, (long) event.values[0], time);
        long today = StepStore.today(this);
        if (today != shown) {
            ((NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE))
                    .notify(ID, notification());
        }
    }

    private Notification notification() {
        Notification.Builder builder;
        if (Build.VERSION.SDK_INT >= 26) {
            ((NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE))
                    .createNotificationChannel(new NotificationChannel(
                            CHANNEL, "عد الخطوات", NotificationManager.IMPORTANCE_LOW));
            builder = new Notification.Builder(this, CHANNEL);
        } else {
            builder = new Notification.Builder(this);
        }
        shown = StepStore.today(this);
        PendingIntent open = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        return builder.setSmallIcon(R.drawable.ic_notify)
                .setContentTitle("خطوات النهارده: " + shown)
                .setContentText("عد الخطوات شغال")
                .setContentIntent(open)
                .setOnlyAlertOnce(true)
                .setOngoing(true)
                .build();
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {
    }

    @Override
    public void onDestroy() {
        if (listening) sensors.unregisterListener(this);
        listening = false;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
