"""خطوات حساس الموبايل: تطبيق أندرويد بيكتبها في ملف، وهنا بتدخل قاعدة البيانات."""
import json
from datetime import date

# تقدير خطوات التمارين اللي الحساس بيعدها، عشان حرقها ما يتحسبش مرتين (خطوة في الدقيقة)
CADENCE = {"مشي متوسط": 100, "جري 8 كم/ساعة": 150, "كورة ودي": 100}


def read(path):
    """{تاريخ: خطوات}. ملف ناقص أو بايظ معناه مفيش بيانات."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {d: n for d, n in raw.items()
                if isinstance(n, int) and 0 <= n <= 200000 and date.fromisoformat(d)}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def sync(con, user, path):
    """اليوم اللي المستخدم كاتب خطواته بإيده ما بيتغيرش."""
    since = user["phone_steps_since"]
    if not since:
        return
    today = date.today().isoformat()
    changed = 0
    for day, steps in read(path).items():
        if since <= day <= today:
            changed += con.execute(
                "INSERT INTO days(user_id,date,steps,steps_auto) VALUES(?,?,?,1) "
                "ON CONFLICT(user_id,date) DO UPDATE SET steps=excluded.steps, steps_auto=1 "
                "WHERE days.steps IS NULL OR (days.steps_auto=1 AND days.steps<>excluded.steps)",
                (user["id"], day, steps)).rowcount
    if changed:
        con.commit()
