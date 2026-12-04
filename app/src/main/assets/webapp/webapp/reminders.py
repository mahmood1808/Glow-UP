"""التنبيه اليومي: يقول الناقص بس. من غير pandas عشان يشتغل بسرعة والتطبيق مقفول."""
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import phone

WEIGHT_GAP = 3          # بعد كام يوم من غير وزن نفكره
NEAR_STEPS = 3000       # الباقي من هدف الخطوات اللي يستاهل تنبيه


def days_word(n):
    return f"{n} {'أيام' if 3 <= n <= 10 else 'يوم'}"


def missing(con, user, today, phone_steps):
    """سطور التنبيه مرتبة بالأهمية. قايمة فاضية معناها مفيش حاجة ناقصة."""
    uid, day = user["id"], today.isoformat()
    one = lambda sql, *a: con.execute(sql, (uid, *a)).fetchone()[0]
    row = con.execute("SELECT * FROM days WHERE user_id=? AND date=?", (uid, day)).fetchone()
    lines = []

    if not (row and row["food_done"]):
        count, kcal = con.execute(
            "SELECT COUNT(*), SUM(kcal) FROM foods_log WHERE user_id=? AND date=?",
            (uid, day)).fetchone()
        lines.append(f"سجلت {round(kcal or 0)} سعر. لو ده كل أكلك علّم «سجلت كل أكلي»"
                     if count else "لسه ما سجلتش أكلك النهارده")

    water = one("SELECT COALESCE(SUM(ml),0) FROM water_log WHERE user_id=? AND date=?", day)
    if water < user["water_target"]:
        lines.append(f"فاضلك {user['water_target'] - water} مل على هدف المية")

    last = one("SELECT MAX(date) FROM days WHERE user_id=? AND weight IS NOT NULL AND date<=?", day)
    if last is None:
        lines.append("سجل وزنك بكرة الصبح عشان التوقع يشتغل")
    elif (gap := (today - date.fromisoformat(last)).days) >= WEIGHT_GAP:
        lines.append(f"بقالك {days_word(gap)} ما سجلتش وزنك. اوزن بكرة الصبح")

    typed = row["steps"] if row and not row["steps_auto"] else None
    since = user["phone_steps_since"]
    if since and since <= day and typed is None:
        steps = phone_steps.get(day, row["steps"] if row and row["steps"] is not None else None)
        if steps is not None and 0 < user["steps_target"] - steps <= NEAR_STEPS:
            lines.append(f"فاضلك {user['steps_target'] - steps} خطوة على هدفك")
    elif typed is None:
        lines.append("ما سجلتش خطواتك النهارده")

    if user["workout_days"] and not one(
            "SELECT COUNT(*) FROM exercise_log WHERE user_id=? AND date=?", day):
        trained = one("SELECT COUNT(DISTINCT date) FROM exercise_log WHERE user_id=?"
                      " AND date>? AND date<=?", (today - timedelta(7)).isoformat(), day)
        if trained < user["workout_days"]:
            lines.append(f"التمرين في آخر 7 أيام: {trained} من {user['workout_days']}")
    return lines


def build(con, user, today, phone_steps):
    """العنوان والسطور. سطور فاضية معناها مفيش داعي لتنبيه."""
    lines = missing(con, user, today, phone_steps)
    title = "ناقصك حاجة واحدة النهارده" if len(lines) == 1 else "ناقصك النهارده"
    return {"title": title, "lines": lines}


def message(data_dir, today=None):
    """JSON فيه العنوان والسطور، أو نص فاضي لو مفيش داعي لتنبيه."""
    data = Path(data_dir)
    today = today or date.today()
    con = sqlite3.connect(data / "app.db")
    con.row_factory = sqlite3.Row
    try:
        active = data / "active_user"
        if active.exists():
            uid = active.read_text().strip()      # فاضي = عمل خروج
            user = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone() if uid else None
        else:
            users = con.execute("SELECT * FROM users").fetchall()
            if len(users) > 1:
                raise LookupError("مين صاحب التنبيه؟")
            user = users[0] if users else None
        if not user or not user["kcal_target"]:
            return ""
        result = build(con, user, today, phone.read(data / "phone_steps.json"))
    finally:
        con.close()
    return json.dumps(result, ensure_ascii=False) if result["lines"] else ""
