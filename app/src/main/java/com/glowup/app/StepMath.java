package com.glowup.app;

import java.util.Calendar;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.TimeZone;

/** حساب الخطوات الجديدة بين قرايتين وتوزيعها على الأيام. من غير أي كود أندرويد. */
final class StepMath {
    private static final long MAX_GAP = 48L * 60 * 60 * 1000;
    private static final long MAX_STEPS = 100000;

    /**
     * الحساس بيدي مجموع الخطوات من آخر تشغيل للموبايل.
     * lastTotal أقل من صفر معناه دي أول قراية.
     */
    static Map<String, Long> added(long lastTotal, long lastTime, boolean rebooted,
                                   long total, long time, long bootTime, TimeZone zone) {
        Map<String, Long> out = new LinkedHashMap<>();
        if (lastTotal < 0) return out;
        long start = lastTime;
        long steps = total - lastTotal;
        if (rebooted || steps < 0) {      // العداد بدأ من الصفر
            steps = total;
            start = Math.max(lastTime, bootTime);
        }
        if (steps <= 0 || steps > MAX_STEPS) return out;
        start = Math.min(start, time);
        if (day(start, zone).equals(day(time, zone))) {
            out.put(day(time, zone), steps);
            return out;
        }
        // فترة طويلة من غير قرايات: مش هنعرف الخطوات دي تبع أنهي يوم
        if (time - start > MAX_GAP) return out;
        long given = 0, from = start;
        while (from < time) {
            Calendar next = Calendar.getInstance(zone);
            next.setTimeInMillis(from);
            next.set(Calendar.HOUR_OF_DAY, 0);
            next.set(Calendar.MINUTE, 0);
            next.set(Calendar.SECOND, 0);
            next.set(Calendar.MILLISECOND, 0);
            next.add(Calendar.DAY_OF_MONTH, 1);
            long to = Math.min(next.getTimeInMillis(), time);
            // نصيب اليوم على قد الوقت اللي فيه، وآخر يوم ياخد الباقي
            long share = to == time ? steps - given
                    : Math.round((double) steps * (to - from) / (time - start));
            share = Math.min(share, steps - given);
            out.put(day(from, zone), share);
            given += share;
            from = to;
        }
        return out;
    }

    static String day(long time, TimeZone zone) {
        Calendar c = Calendar.getInstance(zone);
        c.setTimeInMillis(time);
        return String.format(java.util.Locale.US, "%04d-%02d-%02d", c.get(Calendar.YEAR),
                c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH));
    }
}
