"""النسخة الاحتياطية، وملف البيانات اللي من غير أسماء للبحث."""
import math
import secrets
from datetime import date

import pandas as pd

import stats
from fitness_calc import MET, REP_EXERCISES

MEALS = ("breakfast", "lunch", "dinner", "snack")
FORMAT, RESEARCH, VERSION = "glowup-backup", "glowup-research", 1
MACRO = ("name", "amount", "unit", "kcal", "protein", "fat", "carbs", "sugar", "fiber")
PROFILE = ("age", "sex", "height_cm", "weight", "goal", "kcal_target", "water_target",
           "steps_target", "workout_days", "reminder", "goal_weight", "goal_start", "participant")
TABLES = {
    "days": ("date", "weight", "steps", "food_done", "steps_auto"),
    "foods_log": ("date", *MACRO, "meal"),
    "custom_foods": ("name", "kcal", "unit", "protein", "carbs", "fat"),
    "water_log": ("date", "ml"),
    "exercise_log": ("date", "name", "amount", "unit", "sets", "reps", "load", "kcal", "minutes", "intensity"),
    "predictions": ("made_on", "baseline", "predicted", "method"),
    "food_prefs": ("name", "pref"),
}
ROUTINE_ITEM = ("name", "sets", "reps", "load", "minutes", "intensity")
TEXT = {"intensity", "pref", "meal", "date", "made_on", "name", "unit", "method", "sex", "goal", "reminder", "participant"}
OPTIONAL = {"sets", "reps", "load", "kcal", "minutes", "intensity", "meal", "weight", "steps", "protein", "fat", "carbs", "sugar", "fiber", "goal_weight", "goal_start", "participant"}


def export(con, user):
    uid = user["id"]
    rows = lambda table, cols, key="user_id", value=uid: [
        {c: r[c] for c in cols} for r in
        con.execute(f"SELECT * FROM {table} WHERE {key}=? ORDER BY rowid", (value,))]
    data = {t: rows(t, cols) for t, cols in TABLES.items()}
    data["meals"] = [
        {"name": m["name"], "items": rows("meal_items", MACRO, "meal_id", m["id"])}
        for m in con.execute("SELECT * FROM meals WHERE user_id=? ORDER BY id", (uid,)).fetchall()]
    data["routines"] = [
        {"name": r["name"], "items": rows("routine_items", ROUTINE_ITEM, "routine_id", r["id"])}
        for r in con.execute("SELECT * FROM routines WHERE user_id=? ORDER BY id", (uid,)).fetchall()]
    return {"format": FORMAT, "version": VERSION, "exported_on": date.today().isoformat(),
            "profile": {c: user[c] for c in PROFILE}, **data}


def clean(row, cols):
    """صف من الملف بعد التأكد من أنواع القيم. أي حاجة غلط ترفع ValueError."""
    out = []
    for c in cols:
        v = row.get(c)
        if v is None:
            if c == "steps_auto":
                v = 0
            elif c not in OPTIONAL:
                raise ValueError(c)
        elif c in TEXT:
            if not isinstance(v, str) or len(v) > 200:
                raise ValueError(c)
            if c == "meal" and v not in MEALS:
                v = None
            if c == "pref" and v not in ("like", "dislike"):
                raise ValueError(c)
            if c == "intensity" and v not in ("normal", "high"):
                raise ValueError(c)
            if c in ("date", "made_on"):
                date.fromisoformat(v)
        elif (isinstance(v, bool) or not isinstance(v, (int, float))
              or not math.isfinite(v) or not 0 <= v <= 1_000_000):
            raise ValueError(c)
        out.append(v)
    return out


def check_profile(p, min_kcal):
    values = dict(zip(PROFILE, clean(p, PROFILE)))
    ok = (values["sex"] in min_kcal and values["goal"] in ("lose", "keep", "gain")
          and 18 <= values["age"] <= 90 and 130 <= values["height_cm"] <= 220
          and 35 <= values["weight"] <= 250
          and min_kcal[values["sex"]] <= values["kcal_target"] <= 6000
          and 500 <= values["water_target"] <= 6000 and 1000 <= values["steps_target"] <= 40000
          and values["workout_days"] <= 7)
    if not ok:
        raise ValueError("profile")
    return values


def restore(con, user, data, min_kcal):
    """يستبدل بيانات المستخدم الحالي بالنسخة. يا كله ينجح يا مفيش حاجة تتغير."""
    uid = user["id"]
    try:
        if data["format"] != FORMAT or data["version"] != VERSION:
            raise ValueError("format")
        profile = check_profile(data["profile"], min_kcal)
        with con:
            for table in (*TABLES, "meals", "routines"):
                con.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
            con.execute("UPDATE users SET " + ",".join(f"{c}=?" for c in PROFILE)
                        + " WHERE id=?", (*profile.values(), uid))
            insert = lambda table, cols, values, key="user_id", owner=uid: con.execute(
                f"INSERT INTO {table}({key},{','.join(cols)}) VALUES({','.join('?' * (len(cols) + 1))})",
                (owner, *values))
            for table, cols in TABLES.items():
                for row in (data.get(table, []) if table == "food_prefs" else data[table]):
                    values = clean(row, cols)
                    if table == "exercise_log":
                        if row.get("kcal") is not None:       # تمرين من القسم الجديد
                            if row["unit"] not in ("min", "set"):
                                raise ValueError("exercise")
                        else:
                            known = REP_EXERCISES if row["unit"] == "rep" else MET
                            if row["unit"] not in ("rep", "min") or row["name"] not in known:
                                raise ValueError("exercise")
                    insert(table, cols, values)
            for routine in data.get("routines", []):
                new = insert("routines", ("name",), clean(routine, ("name",))).lastrowid
                for item in routine["items"]:
                    insert("routine_items", ROUTINE_ITEM, clean(item, ROUTINE_ITEM), "routine_id", new)
            for meal in data["meals"]:
                new = insert("meals", ("name",), clean(meal, ("name",))).lastrowid
                for item in meal["items"]:
                    insert("meal_items", MACRO, clean(item, MACRO), "meal_id", new)
    except (KeyError, TypeError, AttributeError, OverflowError) as e:
        raise ValueError("bad file") from e
    except con.IntegrityError as e:
        raise ValueError("bad file") from e


def participant_code(con, user):
    if user["participant"]:
        return user["participant"]
    code = secrets.token_hex(4)
    con.execute("UPDATE users SET participant=? WHERE id=?", (code, user["id"]))
    con.commit()
    return code


def research(con, user):
    """من غير اسم مستخدم ولا أسماء أكل ولا تواريخ: رقم اليوم ويوم الأسبوع بس."""
    h = stats.history(user)
    exercises, macros = {}, {}
    for r in con.execute("SELECT * FROM exercise_log WHERE user_id=? ORDER BY id", (user["id"],)):
        exercises.setdefault(r["date"], []).append(
            {"name": r["name"], "amount": r["amount"], "unit": r["unit"]})
    for r in con.execute(
            "SELECT date, SUM(protein) protein, SUM(fat) fat, SUM(carbs) carbs, SUM(sugar) sugar,"
            " SUM(fiber) fiber FROM foods_log"
            " WHERE user_id=? GROUP BY date", (user["id"],)):
        macros[r["date"]] = {k: r[k] for k in ("protein", "fat", "carbs", "sugar", "fiber")}
    auto = {r["date"]: r["steps_auto"] for r in con.execute(
        "SELECT date, steps_auto FROM days WHERE user_id=?", (user["id"],))}
    number = lambda v: None if pd.isna(v) else round(float(v), 2)
    days = []
    for _, r in h.iterrows():
        days.append({
            "day": int(r.day), "weekday": date.fromisoformat(r.date).weekday(),
            "weight": number(r.weight), "steps": number(r.steps),
            "steps_source": None if pd.isna(r.steps) else ("phone" if auto.get(r.date) else "manual"),
            "food_complete": bool(not pd.isna(r.food)),
            "kcal_logged": number(r.eaten), **macros.get(r.date, {}),
            "water_ml": int(r.water), "burn_estimate": number(r.burn),
            "exercises": exercises.get(r.date, [])})
    return {"format": RESEARCH, "version": VERSION, "participant": participant_code(con, user),
            "profile": {c: user[c] for c in ("age", "sex", "height_cm", "weight", "goal",
                                             "kcal_target", "water_target", "steps_target")},
            "days": days}
