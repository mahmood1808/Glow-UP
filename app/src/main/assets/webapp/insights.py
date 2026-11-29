"""الحرق الفعلي، هدف الوزن، دقة التوقع، والتقرير الأسبوعي."""
from datetime import date, timedelta
import numpy as np

import db
import stats
from fitness_calc import KCAL_PER_KG, bmr

WINDOW, MIN_FOOD_DAYS, MIN_WEIGHTS = 28, 21, 16
MAX_LOSS_KCAL = 550          # حوالي نص كيلو في الأسبوع


def weekly_trend(h):
    """تغير الوزن بالكيلو في الأسبوع من آخر 28 يوم، أو None."""
    if h.empty:
        return None
    w = h.iloc[-WINDOW:].dropna(subset=["weight"])
    if len(w) < 8 or w.day.iloc[-1] - w.day.iloc[0] < 14:
        return None
    return float(np.polyfit(w.day, w.weight, 1)[0] * 7)


def current_weight(h, user):
    if not h.empty:
        recent = h.iloc[-7:].weight.dropna()
        if recent.empty:
            recent = h.weight.dropna().iloc[-1:]
        if not recent.empty:
            return float(recent.mean())
    return float(user["weight"])


def actual_burn(h, user, min_kcal):
    """الحرق = متوسط الأكل - (ميل الوزن × 7700). يرجع dict فيه ready."""
    w = h.iloc[-WINDOW:] if not h.empty else h
    food_days = int(w.food.count()) if len(w) else 0
    weights = int(w.weight.count()) if len(w) else 0
    ready = (len(w) == WINDOW and food_days >= MIN_FOOD_DAYS and weights >= MIN_WEIGHTS
             and w.iloc[:7].weight.count() >= 3 and w.iloc[-7:].weight.count() >= 3)
    result = dict(ready=False, days=len(w), food_days=food_days, weights=weights,
                  need_days=WINDOW, need_food=MIN_FOOD_DAYS, need_weights=MIN_WEIGHTS)
    if not ready:
        return result
    known = w.dropna(subset=["weight"])
    slope = np.polyfit(known.day, known.weight, 1)[0]        # كجم في اليوم
    burn = float(w.food.mean() - slope * KCAL_PER_KG)
    if not 800 <= burn <= 6000:
        return result
    now = current_weight(h, user)
    goal = user["goal"]
    if goal == "lose" and (now / (user["height_cm"] / 100) ** 2 < 18.5
                           or (user["goal_weight"] and now <= user["goal_weight"])):
        goal = "keep"
    change = {"lose": -min(MAX_LOSS_KCAL, now * 0.0075 * KCAL_PER_KG / 7), "keep": 0, "gain": 300}[goal]
    target = int(min(max(round((burn + change) / 10) * 10, min_kcal), 6000))
    # حرق أقل من حرق الراحة غالبًا معناه أكل مش متسجل، فما نقترحش نقلل
    reliable = burn >= bmr(now, user["height_cm"], user["age"], user["sex"]) * 1.05
    result.update(ready=True, burn=round(burn), equation=round(w.burn.mean()),
                  avg_food=round(w.food.mean()), change=float(slope * (WINDOW - 1)),
                  target=target, plan=goal, rate=float((target - burn) * 7 / KCAL_PER_KG),
                  reliable=bool(reliable))
    return result


def goal_progress(h, user, today=None):
    goal, start = user["goal_weight"], user["goal_start"]
    if not goal or not start or user["goal"] == "keep":
        return None
    today = today or date.today()
    now = current_weight(h, user)
    losing = user["goal"] == "lose"
    reached = now <= goal if losing else now >= goal
    total = start - goal
    done = 1.0 if reached else min(max((start - now) / total, 0), 1) if total else 0
    out = dict(goal=goal, start=start, now=now, reached=reached, percent=round(100 * done),
               left=abs(now - goal), rate=weekly_trend(h), eta=None, weeks=None, fast=False)
    rate = out["rate"]
    if rate is not None and not reached:
        toward = -rate if losing else rate
        if toward >= 0.1 and out["left"] / toward <= 104:
            weeks = out["left"] / toward
            out.update(weeks=int(np.ceil(weeks)), eta=today + timedelta(days=round(weeks * 7)))
        out["fast"] = toward > 0.01 * now
    return out


def record_prediction(h, user, prediction, today=None):
    """يحفظ أول توقع لكل يوم مرجعي، وما يعدلوش بعد كده."""
    today = today or date.today()
    if h.empty or not prediction or h.iloc[-7:].weight.count() < 4:
        return
    made_on = h.date.iloc[-1]
    if date.fromisoformat(made_on) < today - timedelta(1):
        return
    db.get().execute(
        "INSERT OR IGNORE INTO predictions(user_id,made_on,baseline,predicted,method)"
        " VALUES(?,?,?,?,?)",
        (user["id"], made_on, prediction["now"], prediction["week"], prediction["method"]))
    db.get().commit()


def accuracy(user, today=None):
    """يقارن التوقعات اللي أسبوعها خلص بمتوسط الوزن الحقيقي. أسابيع من غير تداخل."""
    today = today or date.today()
    con = db.get()
    rows = con.execute("SELECT * FROM predictions WHERE user_id=? ORDER BY made_on",
                       (user["id"],)).fetchall()
    done, pending, covered = [], None, None
    for r in rows:
        made = date.fromisoformat(r["made_on"])
        start, end = made + timedelta(1), made + timedelta(7)
        if covered and made < covered:
            continue
        if end >= today:
            pending = dict(end=end, predicted=r["predicted"])
            covered = end
            continue
        weights = [x["weight"] for x in con.execute(
            "SELECT weight FROM days WHERE user_id=? AND date BETWEEN ? AND ? AND weight IS NOT NULL",
            (user["id"], start.isoformat(), end.isoformat()))]
        if len(weights) < 4:
            continue
        actual = sum(weights) / len(weights)
        done.append(dict(start=start, end=end, predicted=r["predicted"], actual=actual,
                         error=r["predicted"] - actual, steady=r["baseline"] - actual,
                         method=r["method"]))
        covered = end
    mean = lambda key: sum(abs(x[key]) for x in done) / len(done) if done else None
    return dict(rows=done[::-1][:8], count=len(done), mae=mean("error"),
                steady_mae=mean("steady"), pending=pending)


def weekly_report(h, user):
    """جمل مكتوبة عن آخر 7 أيام مقارنة بالـ 7 اللي قبلهم."""
    if len(h) < 7:
        return None
    week = stats.summary(h, user, 7)
    before = stats.summary(h.iloc[:-7], user, 7) if len(h) >= 14 else None
    low, high = stats.kcal_range(user["kcal_target"])
    lines = []
    headline = f"التزامك الأسبوع ده {week['score']}%"
    if before:
        diff = week["score"] - before["score"]
        headline += ("، زي الأسبوع اللي قبله تقريبًا." if abs(diff) < 5 else
                     f"، أعلى من الأسبوع اللي قبله بـ {diff} نقطة." if diff > 0 else
                     f"، أقل من الأسبوع اللي قبله بـ {-diff} نقطة.")
    else:
        headline += "."
    if week["food_days"]:
        lines.append(f"سجلت أكلك كامل {week['food_days']} من 7 أيام، منهم {week['food_ok']} داخل النطاق.")
        if week["avg_kcal"] < low:
            lines.append(f"متوسط أكلك {week['avg_kcal']} سعر، وده أقل من النطاق. كل كفايتك.")
        elif week["avg_kcal"] > high:
            lines.append(f"متوسط أكلك {week['avg_kcal']} سعر، أعلى من النطاق بحوالي {week['avg_kcal'] - high}.")
        else:
            lines.append(f"متوسط أكلك {week['avg_kcal']} سعر، وده داخل النطاق.")
    else:
        lines.append("مفيش أيام أكل متسجلة كاملة الأسبوع ده.")
    # الويك إند (الجمعة والسبت) من آخر 28 يوم
    month = h.iloc[-28:].dropna(subset=["food"])
    off = month.date.map(lambda d: date.fromisoformat(d).weekday() in (4, 5)).astype(bool)
    if off.sum() >= 2 and (~off).sum() >= 5:
        gap = round(month.food[off].mean() - month.food[~off].mean())
        if abs(gap) >= 150:
            lines.append(f"في آخر 4 أسابيع أكلك يوم الجمعة والسبت {'أعلى' if gap > 0 else 'أقل'} "
                         f"من باقي الأيام بحوالي {abs(gap)} سعر.")
    planned = user["workout_days"]
    if planned:
        lines.append(f"اتمرنت {week['train_days']} أيام من {planned} في خطتك.")
    lines.append(f"وصلت لهدف المية {week['water_ok']} أيام، ولهدف الخطوات {week['steps_ok']} أيام.")
    now, prev = h.iloc[-7:].weight.dropna(), h.iloc[-14:-7].weight.dropna()
    if len(now) >= 3 and len(prev) >= 3:
        delta = float(now.mean() - prev.mean())
        lines.append("متوسط وزنك ثابت تقريبًا عن الأسبوع اللي قبله." if abs(delta) < 0.15 else
                     f"متوسط وزنك {'نزل' if delta < 0 else 'زاد'} {abs(delta):.1f} كجم عن الأسبوع اللي قبله.")
    tips = {"الأكل": "سجل أكلك كامل كل يوم وحاول تفضل داخل النطاق.",
            "المية": "خلي إزازة مية جنبك وسجلها أول بأول.",
            "الخطوات": "زود مشي قصير في يومك.",
            "التمرين": "حدد مواعيد التمرين من أول الأسبوع."}
    weakest = min(week["parts"], key=week["parts"].get)
    tip = tips[weakest] if week["parts"][weakest] < 80 else "أسبوعك متوازن، كمل بنفس النظام."
    return dict(headline=headline, lines=lines, tip=tip,
                start=h.date.iloc[-7], end=h.date.iloc[-1])
