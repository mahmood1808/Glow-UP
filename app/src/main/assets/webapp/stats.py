"""تجميع الأيام وحساب الالتزام."""
from datetime import date, timedelta
import numpy as np
import pandas as pd

import db
import nutrition
import phone
from fitness_calc import REP_EXERCISES, daily_burn, exercise_kcal, reps_kcal

KCAL_OK = 0.10      # داخل النطاق: اليوم محسوب كامل
KCAL_NEAR = 0.20    # قريب من النطاق: نص يوم


def kcal_range(target, tolerance=KCAL_OK):
    return round(target * (1 - tolerance)), round(target * (1 + tolerance))


def kcal_status(eaten, target):
    """'ok' أو 'near' أو 'far'."""
    for status, tolerance in (("ok", KCAL_OK), ("near", KCAL_NEAR)):
        low, high = kcal_range(target, tolerance)
        if low <= round(eaten) <= high:
            return status
    return "far"


def history(user, end=None):
    """صف لكل يوم من أول تسجيل لحد end. اللي ما اتسجلش NaN."""
    end = end or date.today()
    con, uid = db.get(), user["id"]
    args = (uid, end.isoformat())
    q = lambda sql: con.execute(sql, args).fetchall()
    days = {r["date"]: r for r in q("SELECT * FROM days WHERE user_id=? AND date<=?")}
    food = {r["date"]: r["k"] for r in q(
        "SELECT date, SUM(kcal) k FROM foods_log WHERE user_id=? AND date<=? GROUP BY date")}
    water = {r["date"]: r["ml"] for r in q(
        "SELECT date, SUM(ml) ml FROM water_log WHERE user_id=? AND date<=? GROUP BY date")}
    ex = {}
    for r in q("SELECT * FROM exercise_log WHERE user_id=? AND date<=?"):
        ex.setdefault(r["date"], []).append(r)
    # يوم فيه خطوات الموبايل بس مش محسوب "تسجيل" من المستخدم
    entered = {d for d, r in days.items() if r["weight"] is not None or r["food_done"]
               or (r["steps"] is not None and not r["steps_auto"])}
    logged = entered | set(food) | set(water) | set(ex)
    if not logged and not days:
        return pd.DataFrame()
    first = date.fromisoformat(min(logged | set(days)))
    rows, weight_for_burn = [], user["weight"]
    for i in range((end - first).days + 1):
        d = (first + timedelta(i)).isoformat()
        day = days.get(d)
        weight = day["weight"] if day and day["weight"] is not None else np.nan
        steps = day["steps"] if day and day["steps"] is not None else np.nan
        if not np.isnan(weight):
            weight_for_burn = weight
        timed, reps, minutes, extra, sets, extra_steps = [], [], 0.0, 0.0, 0, 0.0
        for r in ex.get(d, []):
            if r["kcal"] is not None:           # تمرين من القسم الجديد: السعرات متحسوبة وقت التسجيل
                extra += r["kcal"]
                minutes += r["minutes"] or 0
                sets += r["sets"] or 0
                extra_steps += phone.CADENCE.get(r["name"], 0) * (r["minutes"] or 0)
            elif r["unit"] == "rep":
                reps.append((r["name"], r["amount"]))
                minutes += r["amount"] * REP_EXERCISES[r["name"]][1] / 60
            else:
                timed.append((r["name"], r["amount"]))
                minutes += r["amount"]
        person = dict(weight=weight_for_burn, height_cm=user["height_cm"],
                      age=user["age"], sex=user["sex"])
        net_steps = steps
        if day and day["steps_auto"] and not np.isnan(steps):
            counted = sum(phone.CADENCE.get(name, 0) * amount for name, amount in timed) + extra_steps
            net_steps = max(steps - counted, 0)
        burn = daily_burn(person, 0 if np.isnan(net_steps) else net_steps, timed, reps) + extra
        ex_kcal = extra + sum(exercise_kcal(n, m, weight_for_burn) for n, m in timed) \
            + sum(reps_kcal(n, c, weight_for_burn) for n, c in reps)
        train = nutrition.training(user, ex_kcal, minutes, sets)
        target = user["kcal_target"] + (train["kcal"] if train else 0)
        done = bool(day and day["food_done"])
        rows.append(dict(
            day=i, date=d, weight=weight, steps=steps, net_steps=net_steps, minutes=minutes, burn=burn,
            ex_kcal=ex_kcal, sets=sets, target=target,
            eaten=food.get(d, 0.0),
            # للتوقع: الأيام اللي أكلها متسجل كامل بس
            food=food.get(d, 0.0) if done and d in food else np.nan,
            water=water.get(d, 0), trained=d in ex, exercises=len(ex.get(d, [])),
            logged=d in logged))
    return pd.DataFrame(rows)


def summary(h, user, n):
    """إحصائيات آخر n يوم (من أول يوم تسجيل)."""
    if h.empty:
        return None
    w = h.iloc[-n:]
    fed = w.dropna(subset=["food"])
    targets = fed.target if "target" in fed else [user["kcal_target"]] * len(fed)
    marks = [kcal_status(v, t) for v, t in zip(fed.food, targets)]
    food_ok, food_near = marks.count("ok"), marks.count("near")
    water_ok = int((w.water >= user["water_target"]).sum())
    steps_ok = int((w.steps >= user["steps_target"]).sum())
    train_days = int(w.trained.sum())
    planned = user["workout_days"] * len(w) / 7
    parts = {
        "الأكل": (food_ok + 0.5 * food_near) / len(w), "المية": water_ok / len(w), "الخطوات": steps_ok / len(w),
        "التمرين": min(train_days / planned, 1) if planned else 1.0,
    }
    weights = w.weight.dropna()
    change = None
    if len(weights) >= 2:
        k = min(3, len(weights) // 2)
        change = float(weights.iloc[-k:].mean() - weights.iloc[:k].mean())
    return dict(
        days=len(w), score=round(100 * sum(parts.values()) / len(parts)),
        parts={k: round(100 * v) for k, v in parts.items()},
        food_ok=food_ok, food_near=food_near, food_days=len(fed), water_ok=water_ok, steps_ok=steps_ok,
        train_days=train_days, exercises=int(w.exercises.sum()), weight_change=change,
        avg_kcal=None if fed.empty else round(fed.food.mean()),
        avg_burn=round(w.burn.mean()), avg_water=round(w.water.mean()),
        avg_steps=None if w.steps.count() == 0 else round(w.steps.mean()))


def streak(h):
    """أيام ورا بعض فيها تسجيل. النهارده لو لسه فاضي ما يقطعش السلسلة."""
    flags = list(h.logged)
    if flags and not flags[-1]:
        flags = flags[:-1]
    n = 0
    while flags and flags.pop():
        n += 1
    return n


def badges(h, user):
    """(اسم الأيقونة, اسم الإنجاز, اتحققت)"""
    week = h.iloc[-7:]
    return [
        ("check", "أول تسجيل", bool(h.logged.any())),
        ("flame", "7 أيام ورا بعض", streak(h) >= 7),
        ("drop", "هدف المية 5 أيام في الأسبوع", int((week.water >= user["water_target"]).sum()) >= 5),
        ("steps", "هدف الخطوات 5 أيام في الأسبوع", int((week.steps >= user["steps_target"]).sum()) >= 5),
        ("dumbbell", "10 أيام تمرين", int(h.trained.sum()) >= 10),
        ("calendar", "30 يوم تسجيل", int(h.logged.sum()) >= 30),
    ]
