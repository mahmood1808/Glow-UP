import json
import math
import os
import secrets
from datetime import date, timedelta
from functools import wraps
from pathlib import Path

import pandas as pd
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import backup
import nutrition
import db
import insights
import ml
import phone
import reminders
import stats
from fitness_calc import MET, REP_EXERCISES, bmr, exercise_kcal, load_foods, reps_kcal

BASE = Path(__file__).parent
# مكان البيانات: على الموبايل بيبقى منفصل عن ملفات التطبيق
DATA = Path(os.environ.get("GLOWUP_DATA") or BASE / "instance")
ANDROID = bool(os.environ.get("GLOWUP_ANDROID"))
MINE = "أكلاتي"
ICONS = {"مشروبات ساخنة": "mug", "عصائر": "juice", "إضافات": "spoon", "مشروبات": "cup", "شوكولاتات": "chocolate", "بسكويت": "cookie", "شيبسي": "chips",
         "حبوب": "bowl", "بقوليات": "bean", "لحوم": "meat", "أسماك": "fish",
         "خضار ومحاشي": "pot", "ساندوتشات": "sandwich", "حلويات": "cake", "خضروات": "carrot",
         "فواكه": "apple", "جبن": "cheese", "بيض": "egg", "عيش": "bread", MINE: "bookmark"}
# المجاميع اللي ينفع يتضاف عليها تحلية، وأنواع التحلية (بالمعلقة الصغيرة)
SWEETENABLE = ("مشروبات ساخنة", "عصائر")
SWEETENERS = {"sugar": ("سكر", "سكر أبيض (معلقة صغيرة)"),
              "honey": ("عسل نحل", "عسل نحل طبيعي (معلقة صغيرة)")}
GOALS = {"lose": ("تخسيس", -400), "keep": ("تثبيت", 0), "gain": ("زيادة", 300)}
MIN_KCAL = {"male": 1500, "female": 1200}


def normalize(text):
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(a, b)
    return text.strip().lower().replace("خبز", "عيش")      # البحث بأي الكلمتين


def secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    f = DATA / "secret_key"
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_text(secrets.token_hex(32))
    return f.read_text()


def number(name, low, high, cast=float):
    """رقم من الفورم داخل حدود، وإلا ValueError برسالة."""
    try:
        v = cast(request.form[name])
    except (KeyError, ValueError):
        raise ValueError("اكتب رقم صحيح")
    if not math.isfinite(v) or not low <= v <= high:
        raise ValueError(f"القيمة لازم تكون بين {low} و {high}")
    return v


def parse_date(text):
    try:
        d = date.fromisoformat(text or "")
    except ValueError:
        return date.today()
    return max(min(d, date.today()), date.today() - timedelta(365))


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secret_key(), DATABASE=str(DATA / "app.db"),
                      PERMANENT_SESSION_LIFETIME=timedelta(days=365),
                      SESSION_COOKIE_SAMESITE="Lax",
                      ANDROID=ANDROID, STEPS_FILE=str(DATA / "phone_steps.json"),
                      MAX_CONTENT_LENGTH=20 * 1024 * 1024)
    app.config.update(test_config or {})
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(db.close)
    with app.app_context():
        db.init()

    foods = load_foods(BASE / "foods.csv")
    search_names = foods.name.map(normalize)
    categories = [(c, next((v for k, v in ICONS.items() if c.startswith(k)), "bowl"),
                   int((foods.category == c).sum()))
                  for c in [MINE, *foods.category.unique()]]
    model = ml.load()
    sweeteners = {key: {"label": label, "kcal": float(foods[foods.name == name].energy_kcal.iloc[0])}
                  for key, (label, name) in SWEETENERS.items()}

    def set_active(value):
        """التنبيه بيتحسب لصاحب الحساب المفتوح على الموبايل."""
        f = Path(app.config["STEPS_FILE"]).with_name("active_user")
        if not f.exists() or f.read_text() != value:
            f.write_text(value)

    @app.before_request
    def prepare():
        g.user = None
        if "uid" in session:
            g.user = db.get().execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
        g.phone_steps = None
        if app.config["ANDROID"] and request.endpoint != "static":
            if g.user:
                phone.sync(db.get(), g.user, Path(app.config["STEPS_FILE"]))
                set_active(str(g.user["id"]))
            # الخدمة تشتغل لو أي حساب على الموبايل مفعل العد
            g.phone_steps = bool(db.get().execute(
                "SELECT 1 FROM users WHERE phone_steps_since IS NOT NULL").fetchone())
        if ANDROID:
            session.permanent = True     # يفضل داخل بعد قفل التطبيق
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        if request.method == "POST" and not secrets.compare_digest(
                request.form.get("csrf", "").encode(), session["csrf"].encode()):
            abort(400)

    def login_required(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if not g.user:
                return redirect(url_for("login"))
            if not g.user["kcal_target"] and view.__name__ not in (
                    "profile", "data_page", "export_backup", "restore_backup"):
                return redirect(url_for("profile"))
            return view(*a, **kw)
        return wrapped

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if len(name) < 3 or len(password) < 8:
                flash("الاسم 3 حروف على الأقل وكلمة السر 8 على الأقل")
            elif db.get().execute("SELECT 1 FROM users WHERE username=?", (name,)).fetchone():
                flash("الاسم ده مستخدم")
            else:
                cur = db.get().execute("INSERT INTO users(username,password) VALUES(?,?)",
                                       (name, generate_password_hash(password, method="pbkdf2:sha256")))
                db.get().commit()
                session.clear()
                session["uid"] = cur.lastrowid
                return redirect(url_for("profile"))
        return render_template("auth.html", register=True)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            row = db.get().execute("SELECT * FROM users WHERE username=?",
                                   (request.form.get("username", "").strip(),)).fetchone()
            if row and check_password_hash(row["password"], request.form.get("password", "")):
                session.clear()
                session["uid"] = row["id"]
                return redirect(url_for("today"))
            flash("الاسم أو كلمة السر غلط")
        return render_template("auth.html", register=False)

    @app.post("/logout")
    def logout():
        session.clear()
        if app.config["ANDROID"]:
            set_active("")
        return redirect(url_for("login"))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        if request.method == "POST":
            try:
                f = request.form
                sex, goal = f.get("sex"), f.get("goal")
                if sex not in MIN_KCAL or goal not in GOALS:
                    raise ValueError("اختار النوع والهدف")
                age = number("age", 18, 90, int)
                height = number("height_cm", 130, 220)
                weight = number("weight", 35, 250)
                if goal == "lose" and weight / (height / 100) ** 2 < 18.5:
                    raise ValueError("وزنك أقل من الطبيعي، فخطة التخسيس مش متاحة. استشير دكتور")
                if f.get("kcal_target", "").strip():
                    kcal = number("kcal_target", MIN_KCAL[sex], 6000, int)
                else:
                    need = bmr(weight, height, age, sex) * 1.2
                    kcal = max(round(need + GOALS[goal][1]), MIN_KCAL[sex])
                goal_weight = goal_start = None
                if goal != "keep" and f.get("goal_weight", "").strip():
                    goal_weight = number("goal_weight", 35, 250)
                    if goal_weight / (height / 100) ** 2 < 18.5:
                        low = math.ceil(18.5 * (height / 100) ** 2)
                        raise ValueError(f"الوزن المستهدف أقل من الطبيعي لطولك. أقل هدف مناسب {low} كجم")
                    same = g.user["goal_weight"] == goal_weight and g.user["goal"] == goal
                    if not same and (goal_weight >= weight if goal == "lose" else goal_weight <= weight):
                        raise ValueError("الوزن المستهدف لازم يكون "
                                         + ("أقل" if goal == "lose" else "أعلى") + " من وزنك الحالي")
                    goal_start = g.user["goal_start"] if same else weight
                reminder = f.get("reminder", "") or "21:00"
                values = (age, sex, height, weight, goal, kcal,
                          number("water_target", 500, 6000, int),
                          number("steps_target", 1000, 40000, int),
                          number("workout_days", 0, 7, int), reminder[:5], goal_weight, goal_start,
                          g.user["id"])
            except ValueError as e:
                flash(str(e))
            else:
                db.get().execute(
                    "UPDATE users SET age=?,sex=?,height_cm=?,weight=?,goal=?,kcal_target=?,"
                    "water_target=?,steps_target=?,workout_days=?,reminder=?,goal_weight=?,"
                    "goal_start=? WHERE id=?", values)
                db.get().commit()
                flash("اتحفظت الخطة")
                return redirect(url_for("today"))
        return render_template("profile.html", goals=GOALS)

    def back(d):
        return redirect(url_for("today", date=d.isoformat()))

    def finished_days():
        """السجل لحد آخر يوم خلص: النهارده يدخل بس لو المستخدم قفل تسجيل أكله."""
        h = stats.history(g.user)
        if not h.empty and pd.isna(h.food.iloc[-1]):
            h = h.iloc[:-1]
        return h

    def forecast(h):
        """التوقع الحالي، ويتحفظ عشان نقارنه بالحقيقة بعدين."""
        if h.empty:
            return None
        p = ml.predict(model, h, g.user["age"], g.user["height_cm"],
                       int(g.user["sex"] == "male"))
        insights.record_prediction(h, g.user, p)
        return p

    def liked_foods():
        return {r["name"] for r in db.get().execute(
            "SELECT name FROM foods_log WHERE user_id=? GROUP BY name HAVING COUNT(*)>=2",
            (g.user["id"],))}

    def saved_meal_macros():
        rows = db.get().execute(
            "SELECT m.name, SUM(i.kcal) kcal, SUM(i.protein) protein, SUM(COALESCE(i.fiber,0)) fiber"
            " FROM meals m JOIN meal_items i ON i.meal_id=m.id WHERE m.user_id=? GROUP BY m.id"
            " HAVING COUNT(i.protein)=COUNT(*)", (g.user["id"],))
        return [(r["name"], dict(kcal=r["kcal"] or 0, protein=r["protein"] or 0, fiber=r["fiber"] or 0))
                for r in rows]

    def day_nutrition(d, day, food, totals, meals):
        """أهداف التغذية، وتقييم اليوم لو اتقفل، أو اقتراح اللي ناقص لو لسه."""
        done = bool(day and day["food_done"])
        info = dict(goal=nutrition.targets(g.user), done=done, verdict=None, suggest=None,
                    left=nutrition.remaining(g.user, totals), levels=nutrition.LEVELS)
        if done:
            info["verdict"] = nutrition.verdict(g.user, totals, MIN_KCAL[g.user["sex"]])
        elif food or d == date.today():
            info["suggest"] = nutrition.suggest(foods, info["left"], liked_foods(), saved_meal_macros())
        return info

    @app.route("/")
    @login_required
    def today():
        d = parse_date(request.args.get("date"))
        con, key = db.get(), (g.user["id"], d.isoformat())
        rows = lambda t: con.execute(
            f"SELECT * FROM {t} WHERE user_id=? AND date=? ORDER BY id", key).fetchall()
        day = con.execute("SELECT * FROM days WHERE user_id=? AND date=?", key).fetchone()
        food, water = rows("foods_log"), rows("water_log")
        weight = (day and day["weight"]) or g.user["weight"]
        exercises = []
        for r in rows("exercise_log"):
            calc = reps_kcal if r["unit"] == "rep" else exercise_kcal
            exercises.append(dict(r, kcal=calc(r["name"], r["amount"], weight)))
        h = stats.history(g.user, d)
        totals = nutrition.totals(food)
        partial = any(r["protein"] is None or r["fat"] is None or r["carbs"] is None for r in food)
        recent = con.execute(
            "SELECT * FROM foods_log WHERE id IN (SELECT MAX(id) FROM foods_log WHERE user_id=?"
            " GROUP BY name, amount, unit) ORDER BY id DESC LIMIT 6", (g.user["id"],)).fetchall()
        mine = con.execute("SELECT * FROM custom_foods WHERE user_id=? ORDER BY name",
                           (g.user["id"],)).fetchall()
        forecast(finished_days())
        meals = con.execute(
            "SELECT m.id, m.name, COUNT(i.id) n, SUM(i.kcal) kcal FROM meals m"
            " JOIN meal_items i ON i.meal_id=m.id WHERE m.user_id=? GROUP BY m.id ORDER BY m.name",
            (g.user["id"],)).fetchall()
        nutri = day_nutrition(d, day, food, totals, meals)
        score = None
        if not h.empty:
            score = dict(streak=stats.streak(h), badges=stats.badges(h, g.user))
        return render_template(
            "today.html", nutri=nutri, sweeteners=sweeteners, meals=meals, kcal_low=stats.kcal_range(g.user["kcal_target"])[0],
            kcal_high=stats.kcal_range(g.user["kcal_target"])[1],
            status=stats.kcal_status(sum(r["kcal"] or 0 for r in food), g.user["kcal_target"]),
            categories=categories, recent=recent, mine=mine, score=score, d=d, prev=d - timedelta(1), next=d + timedelta(1),
            is_today=d == date.today(), day=day, food=food, water=water,
            water_total=sum(r["ml"] for r in water), exercises=exercises, totals=totals,
            partial=partial, burn=h.burn.iloc[-1] if not h.empty else None,
            met=MET, rep_ex=REP_EXERCISES)

    @app.get("/api/foods")
    @login_required
    def api_foods():
        words = normalize(request.args.get("q", "")).split()
        category = request.args.get("cat", "")
        if not words and not category:
            return jsonify([])
        matches = lambda name: all(w in normalize(name) for w in words)
        result = []
        if category in ("", MINE):
            rows = db.get().execute("SELECT * FROM custom_foods WHERE user_id=? ORDER BY name",
                                    (g.user["id"],))
            result = [dict(id=f"c{r['id']}", name=r["name"], kcal=r["kcal"], unit=r["unit"],
                           mine=True) for r in rows if matches(r["name"])]
        if category != MINE:
            mask = search_names.map(lambda n: all(w in n for w in words)).astype(bool)
            if category:
                mask &= foods.category == category
            found = foods[mask]
            late = ~search_names[mask].str.startswith(" ".join(words))
            found = found.assign(late=late).sort_values(["late", "name"])
            result += [dict(id=str(i), name=r["name"], kcal=float(r.energy_kcal), unit=r.unit,
                            mine=False, sweet=r.category.startswith(SWEETENABLE))
                       for i, r in found.iterrows()]
        return jsonify(result[:80])

    def log_food(d, *items):
        """كل صنف: (الاسم، الكمية، الوحدة، سعرات، بروتين، دهون، كارب، سكر، ألياف)."""
        for name, amount, unit, kcal, *macros in items:
            macros = (*macros, None, None, None, None, None)[:5]
            db.get().execute(
                "INSERT INTO foods_log(user_id,date,name,amount,unit,kcal,protein,fat,carbs,sugar,fiber)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (g.user["id"], d.isoformat(), name, amount, unit, kcal, *macros))
        db.get().commit()
        names = " + ".join(item[0] for item in items)
        flash(f"اتضاف: {names} ({round(sum(item[3] for item in items))} سعر)")

    def table_food(row, amount):
        factor = amount if row.unit in ("piece", "spoon") else amount / 100
        v = lambda c: None if pd.isna(row[c]) else float(row[c]) * factor
        return (row["name"], amount, row.unit, v("energy_kcal"), v("protein_g"),
                v("fat_g"), v("carbohydrate_g"), v("sugar_g"), v("fiber_g"))

    def sweetener(row):
        """صف التحلية المطلوبة مع المشروب، أو None. ValueError لو العدد غلط."""
        if not row.category.startswith(SWEETENABLE) or not request.form.get("spoons"):
            return None
        spoons = number("spoons", 0, 10)
        if not spoons:
            return None
        kind = request.form.get("sweet")
        if kind not in SWEETENERS:
            raise ValueError("اختار نوع التحلية")
        match = foods[foods.name == SWEETENERS[kind][1]]
        return table_food(match.iloc[0], spoons)

    @app.post("/food")
    @login_required
    def add_food():
        d = parse_date(request.form.get("date"))
        fid = request.form.get("food_id", "")
        try:
            if fid.startswith("c"):
                own = db.get().execute("SELECT * FROM custom_foods WHERE id=? AND user_id=?",
                                       (int(fid[1:]), g.user["id"])).fetchone()
                if not own:
                    raise KeyError
            else:
                own, row = None, foods.loc[int(fid)]
        except (ValueError, KeyError, OverflowError):
            flash("اختار الأكلة من القايمة")
            return back(d)
        unit = own["unit"] if own else row.unit
        low, high = {"serving": (0.25, 50), "piece": (0.5, 30), "spoon": (0.5, 30)}.get(unit, (1, 3000))
        try:
            amount = number("amount", low, high)
            extra = None if own else sweetener(row)
        except ValueError as e:
            flash(str(e))
            return back(d)
        if own:
            per = 1 if own["unit"] == "serving" else 100
            scale = lambda v: None if v is None else v * amount / per
            log_food(d, (own["name"], amount, own["unit"], own["kcal"] * amount / per,
                         scale(own["protein"]), scale(own["fat"]), scale(own["carbs"])))
        else:
            log_food(d, table_food(row, amount), *([extra] if extra else []))
        return back(d)

    @app.post("/food/custom")
    @login_required
    def add_custom():
        """أكلة مش موجودة: تتسجل وتتحفظ للمستخدم ده بس."""
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "").strip()[:80]
        try:
            if not name:
                raise ValueError("اكتب اسم الأكلة")
            kcal = number("kcal", 0, 5000)
            grams = number("grams", 1, 3000) if request.form.get("grams", "").strip() else None
            macros = [request.form.get(k, "").strip() for k in ("protein", "carbs", "fat")]
            if any(macros) and not all(macros):
                raise ValueError("اكتب البروتين والكارب والدهون كلهم، أو سيبهم كلهم فاضيين")
            protein, carbs, fat = (number(k, 0, 3000) for k in ("protein", "carbs", "fat")) \
                if all(macros) else (None, None, None)
            if protein is not None and 4 * protein + 4 * carbs + 9 * fat > kcal * 1.35 + 30:
                raise ValueError("البروتين والكارب والدهون أكبر من السعرات اللي كتبتها، راجع الأرقام")
        except ValueError as e:
            flash(str(e))
            return back(d)
        unit = "g" if grams else "serving"
        stored = kcal * 100 / grams if grams else kcal
        keep = (lambda v: None if v is None else v * 100 / grams) if grams else (lambda v: v)
        protein, carbs, fat = keep(protein), keep(carbs), keep(fat)
        con = db.get()
        old = con.execute("SELECT id FROM custom_foods WHERE user_id=? AND name=?",
                          (g.user["id"], name)).fetchone()
        if old:
            con.execute("UPDATE custom_foods SET kcal=?, unit=?, protein=?, carbs=?, fat=? WHERE id=?",
                        (stored, unit, protein, carbs, fat, old["id"]))
        else:
            con.execute("INSERT INTO custom_foods(user_id,name,kcal,unit,protein,carbs,fat)"
                        " VALUES(?,?,?,?,?,?,?)", (g.user["id"], name, stored, unit, protein, carbs, fat))
        back_ = (lambda v: None if v is None else v * grams / 100) if grams else (lambda v: v)
        log_food(d, (name, grams or 1, unit, kcal, back_(protein), back_(fat), back_(carbs)))
        return back(d)

    @app.post("/food/custom/<int:item>/edit")
    @login_required
    def edit_custom(item):
        """تعديل أكلة محفوظة من غير ما تتمسح. القيم بنفس أساس الحفظ (للحصة أو لكل 100 جم)."""
        d = parse_date(request.form.get("date"))
        row = db.get().execute("SELECT * FROM custom_foods WHERE id=? AND user_id=?",
                               (item, g.user["id"])).fetchone()
        if not row:
            abort(404)
        try:
            kcal = number("kcal", 0, 5000)
            macros = [request.form.get(k, "").strip() for k in ("protein", "carbs", "fat")]
            if any(macros) and not all(macros):
                raise ValueError("اكتب البروتين والكارب والدهون كلهم، أو سيبهم كلهم فاضيين")
            protein, carbs, fat = (number(k, 0, 3000) for k in ("protein", "carbs", "fat")) \
                if all(macros) else (None, None, None)
            if protein is not None and 4 * protein + 4 * carbs + 9 * fat > kcal * 1.35 + 30:
                raise ValueError("البروتين والكارب والدهون أكبر من السعرات اللي كتبتها، راجع الأرقام")
        except ValueError as e:
            flash(str(e))
            return back(d)
        db.get().execute("UPDATE custom_foods SET kcal=?, protein=?, carbs=?, fat=? WHERE id=?",
                         (kcal, protein, carbs, fat, item))
        db.get().commit()
        flash(f"اتعدلت: {row['name']}")
        return back(d)

    @app.post("/food/again/<int:item>")
    @login_required
    def again(item):
        d = parse_date(request.form.get("date"))
        r = db.get().execute("SELECT * FROM foods_log WHERE id=? AND user_id=?",
                             (item, g.user["id"])).fetchone()
        if not r:
            abort(404)
        log_food(d, tuple(r[k] for k in backup.MACRO))
        return back(d)

    @app.post("/meal/save")
    @login_required
    def save_meal():
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "").strip()[:60]
        chosen = set(request.form.getlist("item"))
        con = db.get()
        items = [r for r in con.execute(
            "SELECT * FROM foods_log WHERE user_id=? AND date=? ORDER BY id",
            (g.user["id"], d.isoformat())) if str(r["id"]) in chosen]
        if not name or not items:
            flash("اكتب اسم الوجبة واختار صنف واحد على الأقل")
            return back(d)
        con.execute("DELETE FROM meals WHERE user_id=? AND name=?", (g.user["id"], name))
        meal = con.execute("INSERT INTO meals(user_id,name) VALUES(?,?)",
                           (g.user["id"], name)).lastrowid
        for r in items:
            con.execute("INSERT INTO meal_items(meal_id," + ",".join(backup.MACRO) + ")"
                        " VALUES(?" + ",?" * len(backup.MACRO) + ")",
                        (meal, *(r[k] for k in backup.MACRO)))
        con.commit()
        flash(f"اتحفظت وجبة: {name}")
        return back(d)

    @app.post("/meal/add/<int:meal>")
    @login_required
    def add_meal(meal):
        d = parse_date(request.form.get("date"))
        con = db.get()
        row = con.execute("SELECT * FROM meals WHERE id=? AND user_id=?",
                          (meal, g.user["id"])).fetchone()
        if not row:
            abort(404)
        con.execute(
            "INSERT INTO foods_log(user_id,date," + ",".join(backup.MACRO) + ")"
            " SELECT ?,?," + ",".join(backup.MACRO) + " FROM meal_items"
            " WHERE meal_id=? ORDER BY id", (g.user["id"], d.isoformat(), meal))
        con.commit()
        flash(f"اتضافت وجبة: {row['name']}")
        return back(d)

    @app.post("/plan/apply")
    @login_required
    def apply_plan():
        # الرقم بيتحسب هنا تاني، مش بيتاخد من الفورم
        info = insights.actual_burn(finished_days(), g.user, MIN_KCAL[g.user["sex"]])
        if not info["ready"] or not info["reliable"]:
            flash("البيانات الحالية ما تكفيش لتعديل الخطة")
        else:
            db.get().execute("UPDATE users SET kcal_target=? WHERE id=?",
                             (info["target"], g.user["id"]))
            db.get().commit()
            flash(f"اتحدثت خطتك: {info['target']} سعر في اليوم")
        return redirect(url_for("statistics"))

    @app.get("/plan")
    @login_required
    def diet_plan():
        ready = nutrition.plan_ready(db.get(), g.user)
        variant = request.args.get("v", 0, int) % 1000
        meals = nutrition.plan(g.user, foods, liked_foods(), variant) if ready["ready"] else []
        return render_template("plan.html", ready=ready, meals=meals, variant=variant,
                               goal=nutrition.targets(g.user),
                               total=nutrition.plan_totals(meals) if meals else None)

    @app.get("/api/reminder")
    @login_required
    def api_reminder():
        """التنبيه الذكي للمتصفح: نفس قواعد تطبيق الموبايل."""
        steps = phone.read(Path(app.config["STEPS_FILE"])) if app.config["ANDROID"] else {}
        return jsonify(reminders.build(db.get(), g.user, date.today(), steps))

    @app.post("/water")
    @login_required
    def add_water():
        d = parse_date(request.form.get("date"))
        try:
            ml_ = number("ml", 1, 3000, int)
        except ValueError as e:
            flash(str(e))
        else:
            db.get().execute("INSERT INTO water_log(user_id,date,ml) VALUES(?,?,?)",
                             (g.user["id"], d.isoformat(), ml_))
            db.get().commit()
        return back(d)

    @app.post("/exercise")
    @login_required
    def add_exercise():
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "")
        if name not in MET and name not in REP_EXERCISES:
            abort(400)
        unit = "rep" if name in REP_EXERCISES else "min"
        try:
            amount = number("amount", 1, 2000 if unit == "rep" else 360)
        except ValueError as e:
            flash(str(e))
        else:
            db.get().execute(
                "INSERT INTO exercise_log(user_id,date,name,amount,unit) VALUES(?,?,?,?,?)",
                (g.user["id"], d.isoformat(), name, amount, unit))
            db.get().commit()
        return back(d)

    @app.post("/day")
    @login_required
    def save_day():
        d = parse_date(request.form.get("date"))
        try:
            weight = number("weight", 35, 250) if request.form.get("weight") else None
            steps = number("steps", 0, 80000, int) if request.form.get("steps") else None
        except ValueError as e:
            flash(str(e))
            return back(d)
        done = 1 if request.form.get("food_done") else 0
        # خانة خطوات فاضية: نرجع لعداد الموبايل (لو متفعل)
        db.get().execute(
            "INSERT INTO days(user_id,date,weight,steps,food_done) VALUES(?,?,?,?,?) "
            "ON CONFLICT(user_id,date) DO UPDATE SET weight=excluded.weight,"
            "steps=excluded.steps,steps_auto=0,food_done=excluded.food_done",
            (g.user["id"], d.isoformat(), weight, steps, done))
        db.get().commit()
        flash("اتحفظ")
        return back(d)

    @app.post("/delete/<kind>/<int:item>")
    @login_required
    def delete(kind, item):
        table = {"food": "foods_log", "water": "water_log", "exercise": "exercise_log",
                 "custom": "custom_foods", "meal": "meals"}.get(kind)
        if not table:
            abort(404)
        cur = db.get().execute(f"DELETE FROM {table} WHERE id=? AND user_id=?", (item, g.user["id"]))
        db.get().commit()
        if not cur.rowcount:
            abort(404)
        return back(parse_date(request.form.get("date")))

    @app.post("/steps/auto")
    @login_required
    def auto_steps():
        if not app.config["ANDROID"]:
            abort(404)
        con = db.get()
        if request.form.get("on") == "1":
            # موبايل واحد = شخص واحد
            con.execute("UPDATE users SET phone_steps_since=NULL WHERE id<>?", (g.user["id"],))
            con.execute("UPDATE users SET phone_steps_since=COALESCE(phone_steps_since,?)"
                        " WHERE id=?", (date.today().isoformat(), g.user["id"]))
            flash("اتفعل عد الخطوات من الموبايل")
        else:
            con.execute("UPDATE users SET phone_steps_since=NULL WHERE id=?", (g.user["id"],))
            flash("اتوقف عد الخطوات")
        con.commit()
        return redirect(url_for("profile", _anchor="steps"))

    def download(content, name):
        return Response(json.dumps(content, ensure_ascii=False), mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"',
                                 "Cache-Control": "no-store"})

    @app.get("/data")
    @login_required
    def data_page():
        return render_template("data.html")

    @app.get("/backup")
    @login_required
    def export_backup():
        if not g.user["kcal_target"]:
            flash("لسه مفيش بيانات تتحفظ")
            return redirect(url_for("data_page"))
        return download(backup.export(db.get(), g.user), f"glowup-backup-{date.today()}.json")

    @app.post("/restore")
    @login_required
    def restore_backup():
        upload = request.files.get("file")
        if not upload or not request.form.get("confirm"):
            flash("اختار الملف ووافق على الاستبدال")
            return redirect(url_for("data_page"))
        try:
            data = json.loads(upload.read().decode("utf-8-sig"))
            backup.restore(db.get(), g.user, data, MIN_KCAL)
        except (ValueError, RecursionError):
            flash("الملف ده مش نسخة احتياطية سليمة، وما اتغيرش أي حاجة")
            return redirect(url_for("data_page"))
        flash("رجعت بياناتك")
        return redirect(url_for("today"))

    @app.post("/research")
    @login_required
    def export_research():
        if not request.form.get("consent"):
            flash("لازم توافق الأول")
            return redirect(url_for("data_page"))
        content = backup.research(db.get(), g.user)
        return download(content, f"glowup-research-{content['participant']}.json")

    @app.route("/stats")
    @login_required
    def statistics():
        h = finished_days()
        week, month = stats.summary(h, g.user, 7), stats.summary(h, g.user, 30)
        prediction = forecast(h)
        extra = dict(
            report=insights.weekly_report(h, g.user), goal=insights.goal_progress(h, g.user),
            actual=insights.actual_burn(h, g.user, MIN_KCAL[g.user["sex"]]),
            accuracy=insights.accuracy(g.user))
        chart = []
        if not h.empty:
            for _, r in h.iloc[-30:].iterrows():
                chart.append(dict(
                    date=r.date[5:], food=None if pd.isna(r.food) else round(r.food),
                    weight=None if pd.isna(r.weight) else round(r.weight, 1),
                    water=int(r.water), steps=None if pd.isna(r.steps) else int(r.steps),
                    trained=bool(r.trained),
                    status=None if pd.isna(r.food) else
                    stats.kcal_status(r.food, g.user["kcal_target"])))
        week_nutri = []
        if not h.empty:
            for _, r in h.iloc[-7:].iterrows():
                if pd.isna(r.food):
                    continue
                rows = db.get().execute("SELECT * FROM foods_log WHERE user_id=? AND date=?",
                                        (g.user["id"], r.date)).fetchall()
                week_nutri.append(dict(date=r.date[5:], **nutrition.verdict(
                    g.user, nutrition.totals(rows), MIN_KCAL[g.user["sex"]])))
        extra["week_nutri"] = week_nutri
        extra["levels"] = nutrition.LEVELS
        low, high = stats.kcal_range(g.user["kcal_target"])
        return render_template("stats.html", **extra, low=low, high=high, week=week, month=month, p=prediction, chart=chart,
                               streak=0 if h.empty else stats.streak(h))

    return app


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
