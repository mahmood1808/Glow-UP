import json
import math
import os
import secrets
from datetime import datetime, date, timedelta
from functools import wraps
from pathlib import Path

import pandas as pd
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import backup
import nutrition
import db
import exercises
import insights
import ml
import phone
import reminders
import search
import stats
from fitness_calc import MET, REP_EXERCISES, bmr, exercise_kcal, load_foods, reps_kcal

BASE = Path(__file__).parent
# مكان البيانات: على الموبايل بيبقى منفصل عن ملفات التطبيق
DATA = Path(os.environ.get("GLOWUP_DATA") or BASE / "instance")
ANDROID = bool(os.environ.get("GLOWUP_ANDROID"))
MINE = "أكلاتي"
SLOTS = (("breakfast", "الفطار", "mug"), ("lunch", "الغدا", "bowl"),
         ("dinner", "العشا", "pot"), ("snack", "سناك", "apple"))
SLOT_KEYS = tuple(k for k, _, _ in SLOTS)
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


MANUAL = -1


def current_day(user):
    """اليوم الحالي عند المستخدم: بالساعة اللي اختارها يبدأ منها اليوم، أو باليد."""
    start = user["day_start"] if user and user["day_start"] is not None else 0
    if start == MANUAL:
        try:
            return min(date.fromisoformat(user["day_current"]), date.today())
        except (TypeError, ValueError):
            return date.today()
    return (datetime.now() - timedelta(hours=start)).date()


def parse_date(text):
    now = current_day(g.user)
    try:
        d = date.fromisoformat(text or "")
    except ValueError:
        return now
    return max(min(d, now), now - timedelta(365))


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
    library = exercises.Library(BASE / "exercises.csv")
    app.jinja_env.globals["shown"] = library.shown
    food_entries = [(i, search.prepare(r["name"], r["category"])) for i, r in foods.iterrows()]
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

    def back(d, page="today"):
        return redirect(url_for(page, date=d.isoformat()))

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

    def food_prefs():
        """(بحبه، مش بحبه): اللي دوست عليه، والأكل اللي بتسجله كتير بيتحسب بحبه."""
        con = db.get()
        rows = con.execute("SELECT name, pref FROM food_prefs WHERE user_id=?", (g.user["id"],)).fetchall()
        disliked = {r["name"] for r in rows if r["pref"] == "dislike"}
        liked = {r["name"] for r in rows if r["pref"] == "like"}
        liked |= {r["name"] for r in con.execute(
            "SELECT name FROM foods_log WHERE user_id=? GROUP BY name HAVING COUNT(*)>=2", (g.user["id"],))}
        return liked - disliked, disliked

    def explicit_likes():
        return {r["name"] for r in db.get().execute(
            "SELECT name FROM food_prefs WHERE user_id=? AND pref='like'", (g.user["id"],))}

    def saved_meal_macros():
        rows = db.get().execute(
            "SELECT m.id, m.name, SUM(i.kcal) kcal, SUM(i.protein) protein, SUM(i.carbs) carbs,"
            " SUM(i.fat) fat FROM meals m JOIN meal_items i ON i.meal_id=m.id WHERE m.user_id=?"
            " GROUP BY m.id HAVING COUNT(i.protein)=COUNT(*) AND COUNT(i.carbs)=COUNT(*)"
            " AND COUNT(i.fat)=COUNT(*)", (g.user["id"],))
        return [dict(r) for r in rows]

    def day_workout(d, rows=None):
        """تمارين اليوم بسعراتها، وتعديل هدف الأكل بسببها."""
        con = db.get()
        if rows is None:
            rows = con.execute("SELECT * FROM exercise_log WHERE user_id=? AND date=? ORDER BY id",
                               (g.user["id"], d.isoformat())).fetchall()
        day = con.execute("SELECT weight FROM days WHERE user_id=? AND date=?",
                          (g.user["id"], d.isoformat())).fetchone()
        weight = (day and day["weight"]) or g.user["weight"]
        items, kcal, minutes, sets = [], 0.0, 0.0, 0
        for r in rows:
            if r["kcal"] is not None:
                k, m = r["kcal"], r["minutes"] or 0
                sets += r["sets"] or 0
                if r["sets"]:
                    label = f"{r['sets']} × {r['reps']}" + (f" بوزن {r['load']:g} كجم" if r["load"] else "")
                else:
                    label = f"{m:g} دقيقة"
                if r["intensity"] == "high":
                    label += "، شدة عالية"
            elif r["unit"] == "rep":
                k = reps_kcal(r["name"], r["amount"], weight)
                m = r["amount"] * REP_EXERCISES[r["name"]][1] / 60
                label = f"{r['amount']:g} عدّة"
            else:
                k, m = exercise_kcal(r["name"], r["amount"], weight), r["amount"]
                label = f"{r['amount']:g} دقيقة"
            kcal, minutes = kcal + k, minutes + m
            items.append(dict(r, kcal=k, minutes=m, label=label))
        train = nutrition.training(g.user, kcal, minutes, sets)
        return dict(items=items, kcal=kcal, minutes=minutes, sets=sets, train=train)

    def day_nutrition(d, day, food, totals, du):
        """أهداف التغذية، وتقييم اليوم لو اتقفل، أو الناقص لو لسه."""
        done = bool(day and day["food_done"])
        info = dict(goal=nutrition.targets(du), done=done, verdict=None,
                    left=nutrition.remaining(du, totals), levels=nutrition.LEVELS)
        if done:
            info["verdict"] = nutrition.verdict(du, totals, MIN_KCAL[g.user["sex"]])
        return info

    def day_core(d):
        """اللي صفحة يومي وصفحة الأكل بيشتركوا فيه."""
        con = db.get()
        key = (g.user["id"], d.isoformat())
        day = con.execute("SELECT * FROM days WHERE user_id=? AND date=?", key).fetchone()
        food = con.execute("SELECT * FROM foods_log WHERE user_id=? AND date=? ORDER BY id", key).fetchall()
        work = day_workout(d)
        du = nutrition.for_day(g.user, work["train"])
        low, high = stats.kcal_range(du["kcal_target"])
        eaten = sum(r["kcal"] or 0 for r in food)
        slots = []
        for slot, name, icon_name in SLOTS:
            rows = [r for r in food if r["meal"] == slot]
            slots.append(dict(key=slot, name=name, icon=icon_name, rows=rows,
                              kcal=round(sum(r["kcal"] or 0 for r in rows))))
        return dict(d=d, prev=d - timedelta(1), next=d + timedelta(1), is_today=d == current_day(g.user),
                    new_day_ready=g.user["day_start"] == MANUAL and current_day(g.user) < date.today(),
                    day=day, food=food, totals=nutrition.totals(food), kcal_low=low, kcal_high=high,
                    status=stats.kcal_status(eaten, du["kcal_target"]), slots=slots, work=work, du=du,
                    target=du["kcal_target"], base_target=g.user["kcal_target"],
                    other=[r for r in food if r["meal"] not in SLOT_KEYS])

    @app.route("/")
    @login_required
    def today():
        d = parse_date(request.args.get("date"))
        ctx = day_core(d)
        con, key = db.get(), (g.user["id"], d.isoformat())
        rows = lambda t: con.execute(
            f"SELECT * FROM {t} WHERE user_id=? AND date=? ORDER BY id", key).fetchall()
        day, water = ctx["day"], rows("water_log")
        weight = (day and day["weight"]) or g.user["weight"]
        h = stats.history(g.user, d)
        forecast(finished_days())
        last_weight = con.execute(
            "SELECT weight, date FROM days WHERE user_id=? AND weight IS NOT NULL AND date<? "
            "ORDER BY date DESC LIMIT 1", (g.user["id"], d.isoformat())).fetchone()
        nutri = day_nutrition(d, day, ctx["food"], ctx["totals"], ctx["du"])
        score = None
        if not h.empty:
            score = dict(streak=stats.streak(h), badges=stats.badges(h, g.user))
        return render_template(
            "today.html", **ctx, nutri=nutri, score=score, water=water, last_weight=last_weight,
            water_total=sum(r["ml"] for r in water),
            burn=h.burn.iloc[-1] if not h.empty else None)

    @app.get("/food")
    @login_required
    def food_page():
        d = parse_date(request.args.get("date"))
        ctx = day_core(d)
        con = db.get()
        recent = con.execute(
            "SELECT * FROM foods_log WHERE id IN (SELECT MAX(id) FROM foods_log WHERE user_id=?"
            " GROUP BY name, amount, unit) ORDER BY id DESC LIMIT 6", (g.user["id"],)).fetchall()
        mine = con.execute("SELECT * FROM custom_foods WHERE user_id=? ORDER BY name",
                           (g.user["id"],)).fetchall()
        meals = con.execute(
            "SELECT m.id, m.name, COUNT(i.id) n, SUM(i.kcal) kcal FROM meals m"
            " JOIN meal_items i ON i.meal_id=m.id WHERE m.user_id=? GROUP BY m.id ORDER BY m.name",
            (g.user["id"],)).fetchall()
        partial = any(r["protein"] is None or r["fat"] is None or r["carbs"] is None
                      for r in ctx["food"])
        return render_template(
            "food.html", **ctx, nutri=day_nutrition(d, ctx["day"], ctx["food"], ctx["totals"], ctx["du"]),
            sweeteners=sweeteners, meals=meals, categories=categories, recent=recent, mine=mine,
            partial=partial)

    @app.get("/settings")
    @login_required
    def settings():
        return render_template("settings.html", start=g.user["day_start"], current=current_day(g.user))

    @app.post("/settings/day")
    @login_required
    def day_settings():
        try:
            start = int(request.form.get("day_start", 0))
        except ValueError:
            start = 0
        if start != MANUAL and not 0 <= start <= 11:
            start = 0
        con = db.get()
        con.execute("UPDATE users SET day_start=?, day_current=? WHERE id=?", (
            start, date.today().isoformat() if start == MANUAL else None, g.user["id"]))
        con.commit()
        flash("اتحفظ ميعاد اليوم الجديد")
        return redirect(url_for("settings"))

    @app.post("/day/new")
    @login_required
    def new_day():
        """في الوضع اليدوي: ابدأ اليوم الجديد دلوقتي."""
        if g.user["day_start"] == MANUAL:
            con = db.get()
            con.execute("UPDATE users SET day_current=? WHERE id=?", (date.today().isoformat(), g.user["id"]))
            con.commit()
            flash("بدأ يوم جديد")
        return redirect(url_for("today"))

    @app.get("/api/foods")
    @login_required
    def api_foods():
        text = request.args.get("q", "").strip()
        chosen = [c for c in request.args.getlist("cat") if c]
        if not search.tokens(text) and not chosen:
            return jsonify([])
        take_mine = not chosen or MINE in chosen
        table = [c for c in chosen if c != MINE]
        result = []
        if take_mine:
            rows = list(db.get().execute("SELECT * FROM custom_foods WHERE user_id=? ORDER BY name",
                                         (g.user["id"],)))
            if search.tokens(text):
                order = search.rank(text, [(r["id"], search.prepare(r["name"])) for r in rows])
                by_id = {r["id"]: r for r in rows}
                rows = [by_id[i] for i in order]
            result = [dict(id=f"c{r['id']}", name=r["name"], kcal=r["kcal"], unit=r["unit"],
                           mine=True, category=MINE) for r in rows]
        if not chosen or table:
            allowed = [(i, e) for i, e in food_entries if not table or foods.category[i] in table]
            if search.tokens(text):
                order = search.rank(text, allowed)
            else:
                order = sorted((i for i, _ in allowed), key=lambda i: foods.name[i])
            for i in order:
                r = foods.loc[i]
                result.append(dict(id=str(i), name=r["name"], kcal=float(r.energy_kcal), unit=r.unit,
                                   mine=False, sweet=r.category.startswith(SWEETENABLE),
                                   category=r.category))
        return jsonify(result[:80])

    def slot_of(form):
        """الوجبة المطلوبة، ولو مش محددة بنخمنها من الساعة."""
        value = form.get("meal")
        if value in SLOT_KEYS:
            return value
        hour = datetime.now().hour
        return "breakfast" if hour < 11 else "lunch" if hour < 16 else "dinner" if hour < 21 else "snack"

    def log_food(d, *items):
        """كل صنف: (الاسم، الكمية، الوحدة، سعرات، بروتين، دهون، كارب، سكر، ألياف)."""
        for name, amount, unit, kcal, *macros in items:
            macros = (*macros, None, None, None, None, None)[:5]
            db.get().execute(
                "INSERT INTO foods_log(user_id,date,name,amount,unit,kcal,protein,fat,carbs,sugar,fiber,meal)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (g.user["id"], d.isoformat(), name, amount, unit, kcal, *macros, slot_of(request.form)))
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
            return back(d, "food_page")
        unit = own["unit"] if own else row.unit
        low, high = {"serving": (0.25, 50), "piece": (0.5, 30), "spoon": (0.5, 30)}.get(unit, (1, 3000))
        try:
            amount = number("amount", low, high)
            extra = None if own else sweetener(row)
        except ValueError as e:
            flash(str(e))
            return back(d, "food_page")
        if own:
            per = 1 if own["unit"] == "serving" else 100
            scale = lambda v: None if v is None else v * amount / per
            log_food(d, (own["name"], amount, own["unit"], own["kcal"] * amount / per,
                         scale(own["protein"]), scale(own["fat"]), scale(own["carbs"])))
        else:
            log_food(d, table_food(row, amount), *([extra] if extra else []))
        return back(d, "food_page")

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
            return back(d, "food_page")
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
        return back(d, "food_page")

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
            return back(d, "food_page")
        db.get().execute("UPDATE custom_foods SET kcal=?, protein=?, carbs=?, fat=? WHERE id=?",
                         (kcal, protein, carbs, fat, item))
        db.get().commit()
        flash(f"اتعدلت: {row['name']}")
        return back(d, "food_page")

    @app.post("/food/again/<int:item>")
    @login_required
    def again(item):
        d = parse_date(request.form.get("date"))
        r = db.get().execute("SELECT * FROM foods_log WHERE id=? AND user_id=?",
                             (item, g.user["id"])).fetchone()
        if not r:
            abort(404)
        log_food(d, tuple(r[k] for k in backup.MACRO))
        return back(d, "food_page")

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
            return back(d, "food_page")
        con.execute("DELETE FROM meals WHERE user_id=? AND name=?", (g.user["id"], name))
        meal = con.execute("INSERT INTO meals(user_id,name) VALUES(?,?)",
                           (g.user["id"], name)).lastrowid
        for r in items:
            con.execute("INSERT INTO meal_items(meal_id," + ",".join(backup.MACRO) + ")"
                        " VALUES(?" + ",?" * len(backup.MACRO) + ")",
                        (meal, *(r[k] for k in backup.MACRO)))
        con.commit()
        flash(f"اتحفظت وجبة: {name}")
        return back(d, "food_page")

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
            "INSERT INTO foods_log(user_id,date,meal," + ",".join(backup.MACRO) + ")"
            " SELECT ?,?,?," + ",".join(backup.MACRO) + " FROM meal_items"
            " WHERE meal_id=? ORDER BY id", (g.user["id"], d.isoformat(), slot_of(request.form), meal))
        con.commit()
        flash(f"اتضافت وجبة: {row['name']}")
        return back(d, "food_page")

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
        liked, disliked = food_prefs()
        meals = nutrition.plan(g.user, foods, liked, variant, disliked) if ready["ready"] else []
        return render_template("plan.html", d=current_day(g.user), ready=ready, meals=meals, variant=variant, liked=liked,
                               explicit=explicit_likes(),
                               goal=nutrition.targets(g.user),
                               total=nutrition.plan_totals(meals) if meals else None)

    def safe_next(default):
        target = request.form.get("next", "")
        return target if target.startswith("/") and not target.startswith("//") else default

    @app.get("/find")
    @login_required
    def find_page():
        d = parse_date(request.args.get("date"))
        limits = {"kcal": (50, 2500), "protein": (0, 300), "carbs": (0, 500), "fat": (0, 200)}
        goal, error, results = {}, None, None
        for key, (low, high) in limits.items():
            raw = request.args.get(key, "").strip()
            if not raw:
                continue
            try:
                value = float(raw)
                if not low <= value <= high:      # nan بيفشل هنا كمان
                    raise ValueError
                goal[key] = value
            except ValueError:
                error = f"{ {'kcal': 'السعرات', 'protein': 'البروتين', 'carbs': 'الكارب', 'fat': 'الدهون'}[key] } لازم يكون رقم بين {low} و{high}"
        mode = request.args.get("mode") if request.args.get("mode") in ("single", "combo", "both") else "both"
        category = request.args.get("cat", "")
        if category not in set(foods.category) | {MINE}:
            category = ""
        if "kcal" in request.args and not error and "kcal" not in goal:
            error = "اكتب السعرات اللي عايزها"
        if goal.get("kcal") and not error:
            liked, disliked = food_prefs()
            customs = [dict(r) for r in db.get().execute(
                "SELECT * FROM custom_foods WHERE user_id=?", (g.user["id"],))]
            results = nutrition.find_meals(foods, goal, customs, saved_meal_macros(), liked, disliked,
                                           mode, category or None)
        liked, disliked = food_prefs()
        return render_template(
            "find.html", d=d, goal=goal, error=error, results=results, mode=mode, category=category,
            categories=[c for c in foods.category.unique()] + [MINE], liked=liked, slots=SLOTS,
            slot=slot_of(request.args), searched="kcal" in request.args)

    @app.post("/find/log")
    @login_required
    def find_log():
        d = parse_date(request.form.get("date"))
        parts = []
        try:
            for raw in request.form.getlist("item")[:6]:
                fid, _, text = raw.partition(":")
                amount = float(text)
                if not math.isfinite(amount) or not 0 < amount <= 3000:
                    raise ValueError
                if fid.startswith("c"):
                    own = db.get().execute("SELECT * FROM custom_foods WHERE id=? AND user_id=?",
                                           (int(fid[1:]), g.user["id"])).fetchone()
                    if not own:
                        raise KeyError
                    per = 1 if own["unit"] == "serving" else 100
                    scale = lambda v: None if v is None else v * amount / per
                    parts.append((own["name"], amount, own["unit"], own["kcal"] * amount / per,
                                  scale(own["protein"]), scale(own["fat"]), scale(own["carbs"])))
                elif fid.startswith("f"):
                    parts.append(table_food(foods.loc[int(fid[1:])], amount))
                else:
                    raise ValueError
        except (ValueError, KeyError, OverflowError):
            parts = []
        if not parts:
            flash("اختار وجبة من النتايج")
        else:
            log_food(d, *parts)
        return back(d, "food_page")

    @app.post("/pref")
    @login_required
    def set_pref():
        name = request.form.get("name", "").strip()[:120]
        pref = request.form.get("pref")
        if not name or pref not in ("like", "dislike", "none"):
            abort(400)
        con = db.get()
        if pref == "none":
            con.execute("DELETE FROM food_prefs WHERE user_id=? AND name=?", (g.user["id"], name))
            flash(f"رجعنا {name} للوضع العادي")
        else:
            con.execute("INSERT INTO food_prefs(user_id,name,pref) VALUES(?,?,?) ON CONFLICT(user_id,name)"
                        " DO UPDATE SET pref=excluded.pref", (g.user["id"], name, pref))
            flash(f"مش هنقترح {name} تاني" if pref == "dislike" else f"هنقدّم {name} في الاقتراحات")
        con.commit()
        return redirect(safe_next(url_for("prefs_page")))

    @app.get("/prefs")
    @login_required
    def prefs_page():
        rows = db.get().execute("SELECT name, pref FROM food_prefs WHERE user_id=? ORDER BY name",
                                (g.user["id"],)).fetchall()
        return render_template("prefs.html", d=current_day(g.user), disliked=[r["name"] for r in rows if r["pref"] == "dislike"],
                               liked=[r["name"] for r in rows if r["pref"] == "like"])

    @app.get("/api/reminder")
    @login_required
    def api_reminder():
        """التنبيه الذكي للمتصفح: نفس قواعد تطبيق الموبايل."""
        steps = phone.read(Path(app.config["STEPS_FILE"])) if app.config["ANDROID"] else {}
        return jsonify(reminders.build(db.get(), g.user, current_day(g.user), steps))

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

    # ---------- قسم التمرين ----------
    def primary_group(name):
        item = library.by_name.get(name)
        if not item:
            return None
        return item["groups"].get("gym") or item["groups"].get("home") or next(iter(item["groups"].values()))

    def parse_workout(form):
        """بيرجع dict بالقيم المتأكد منها، أو ValueError برسالة."""
        item = library.by_name.get(form.get("name", ""))
        if not item:
            raise ValueError("اختار تمرين من القايمة")
        intensity = "high" if form.get("intensity") == "high" else "normal"

        def num(key, low, high, cast=float, default=None):
            raw = str(form.get(key) or "").strip()
            if not raw:
                if default is None:
                    raise ValueError("كمّل الخانات")
                return default
            try:
                v = cast(raw)
            except ValueError:
                raise ValueError("اكتب رقم صحيح")
            if not math.isfinite(v) or not low <= v <= high:
                raise ValueError(f"القيمة لازم تكون بين {low:g} و{high:g}")
            return v

        out = dict(item=item, name=item["name"], intensity=intensity, sets=None, reps=None, load=None,
                   minutes=None, rest=int(num("rest", 0, 600, float, exercises.SETS_REST)))
        if item["kind"] == "time":
            out["minutes"] = num("minutes", 1, 600)
        else:
            out["sets"], out["reps"] = int(num("sets", 1, 30, int)), int(num("reps", 1, 300, int))
            out["load"] = num("load", 0, 500, float, 0.0) or None
        return out

    def insert_workout(d, w, weight):
        """بيسجل تمرين ومعاه السعرات اللي اتحسبت وقتها."""
        item = w["item"]
        kw = dict(minutes=w["minutes"], sets=w["sets"], reps=w["reps"], rest=w["rest"])
        minutes = exercises.duration_minutes(item, w["intensity"], **kw)
        kcal = exercises.kcal_for(item, weight, w["intensity"], **kw)
        amount = w["minutes"] if item["kind"] == "time" else w["sets"] * w["reps"]
        db.get().execute(
            "INSERT INTO exercise_log(user_id,date,name,amount,unit,sets,reps,load,kcal,minutes,intensity)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (g.user["id"], d.isoformat(), w["name"], amount, "min" if item["kind"] == "time" else "set",
             w["sets"], w["reps"], w["load"], kcal, minutes, w["intensity"]))
        return kcal

    def weight_on(d):
        day = db.get().execute("SELECT weight FROM days WHERE user_id=? AND date=?",
                               (g.user["id"], d.isoformat())).fetchone()
        return (day and day["weight"]) or g.user["weight"]

    def routines_of():
        con = db.get()
        out = []
        for r in con.execute("SELECT * FROM routines WHERE user_id=? ORDER BY name", (g.user["id"],)):
            items = con.execute("SELECT * FROM routine_items WHERE routine_id=? ORDER BY id", (r["id"],)).fetchall()
            est = sum(exercises.kcal_for(library.by_name[i["name"]], g.user["weight"], i["intensity"] or "normal",
                                         minutes=i["minutes"], sets=i["sets"], reps=i["reps"])
                      for i in items if i["name"] in library.by_name)
            out.append(dict(r, items=items, n=len(items), est=round(est)))
        return out

    def own_routine(rid):
        r = db.get().execute("SELECT * FROM routines WHERE id=? AND user_id=?", (rid, g.user["id"])).fetchone()
        if not r:
            abort(404)
        return r

    @app.get("/workout")
    @login_required
    def workout_page():
        d = parse_date(request.args.get("date"))
        ctx = day_core(d)
        con = db.get()
        recent = con.execute(
            "SELECT name FROM exercise_log WHERE user_id=? AND kcal IS NOT NULL GROUP BY name"
            " ORDER BY MAX(id) DESC LIMIT 8", (g.user["id"],)).fetchall()
        week = {}
        since = (d - timedelta(6)).isoformat()
        for r in con.execute("SELECT name, sets FROM exercise_log WHERE user_id=? AND date BETWEEN ? AND ?"
                             " AND sets IS NOT NULL", (g.user["id"], since, d.isoformat())):
            group = primary_group(r["name"])
            if group:
                week[group] = week.get(group, 0) + r["sets"]
        train_days = con.execute(
            "SELECT COUNT(DISTINCT date) FROM exercise_log WHERE user_id=? AND date BETWEEN ? AND ?",
            (g.user["id"], since, d.isoformat())).fetchone()[0]
        return render_template(
            "workout.html", **ctx, modes=exercises.MODES, routines=routines_of(), recent=[r["name"] for r in recent],
            week=sorted(week.items(), key=lambda p: -p[1]), train_days=train_days,
            weight_kg=weight_on(d),
            mode_counts={m: sum(1 for i in library.items if m in i["modes"]) for m in exercises.MODE_KEYS})

    @app.get("/api/exercises")
    @login_required
    def api_exercises():
        mode = request.args.get("mode", "gym")
        if mode not in (*exercises.MODE_KEYS, "all"):
            mode = "gym"
        exact = request.args.get("name")
        if exact:
            item = library.by_name.get(exact)
            return jsonify([item] if item else [])
        limit = min(max(request.args.get("limit", 80, int), 1), 120)
        found, total = library.find(request.args.get("q", ""), mode, request.args.getlist("group"), limit)
        for item in found:
            item["group"] = item["groups"].get(mode) or next(iter(item["groups"].values()))
        return jsonify(dict(items=found, total=total, groups=library.group_names(mode) if mode != "all" else []))

    @app.get("/api/exercise/last")
    @login_required
    def api_exercise_last():
        name = request.args.get("name", "")
        con = db.get()
        rows = con.execute(
            "SELECT date, sets, reps, load, minutes, intensity FROM exercise_log WHERE user_id=? AND name=?"
            " AND kcal IS NOT NULL ORDER BY date DESC, id DESC LIMIT 3", (g.user["id"], name)).fetchall()
        best = con.execute(
            "SELECT MAX(load) FROM exercise_log WHERE user_id=? AND name=? AND load IS NOT NULL",
            (g.user["id"], name)).fetchone()[0]
        return jsonify(dict(last=[dict(r) for r in rows], best_load=best))

    @app.post("/workout/log")
    @login_required
    def workout_log():
        d = parse_date(request.form.get("date"))
        try:
            w = parse_workout(request.form)
        except ValueError as e:
            flash(str(e))
        else:
            kcal = insert_workout(d, w, weight_on(d))
            db.get().commit()
            flash(f"اتسجل {library.shown(w['name'])}، حرق حوالي {round(kcal)} سعر")
        return back(d, "workout_page")

    @app.post("/workout/routine/save-day")
    @login_required
    def routine_from_day():
        d = parse_date(request.form.get("date"))
        name = request.form.get("name", "").strip()[:60]
        con = db.get()
        rows = con.execute("SELECT * FROM exercise_log WHERE user_id=? AND date=? AND kcal IS NOT NULL ORDER BY id",
                           (g.user["id"], d.isoformat())).fetchall()
        if not name:
            flash("اكتب اسم للروتين")
        elif not rows:
            flash("سجل تمارين الأول وبعدين احفظها كروتين")
        else:
            rid = con.execute("INSERT INTO routines(user_id,name) VALUES(?,?)", (g.user["id"], name)).lastrowid
            for r in rows:
                con.execute("INSERT INTO routine_items(routine_id,name,sets,reps,load,minutes,intensity)"
                            " VALUES(?,?,?,?,?,?,?)", (rid, r["name"], r["sets"], r["reps"], r["load"],
                                                       None if r["sets"] else r["minutes"], r["intensity"]))
            con.commit()
            flash(f"اتحفظ روتين {name}")
        return back(d, "workout_page")

    @app.post("/workout/routine/add")
    @login_required
    def routine_add():
        """بيضيف تمرين لروتين موجود، أو لروتين جديد بالاسم."""
        d = parse_date(request.form.get("date"))
        con = db.get()
        try:
            w = parse_workout(request.form)
            target = request.form.get("routine", "")
            if target == "new":
                name = request.form.get("new_name", "").strip()[:60]
                if not name:
                    raise ValueError("اكتب اسم الروتين الجديد")
                rid = con.execute("INSERT INTO routines(user_id,name) VALUES(?,?)", (g.user["id"], name)).lastrowid
            else:
                rid = own_routine(int(target))["id"]
        except ValueError as e:
            flash(str(e))
            return back(d, "workout_page")
        con.execute("INSERT INTO routine_items(routine_id,name,sets,reps,load,minutes,intensity) VALUES(?,?,?,?,?,?,?)",
                    (rid, w["name"], w["sets"], w["reps"], w["load"], w["minutes"], w["intensity"]))
        con.commit()
        flash(f"اتضاف {library.shown(w['name'])} للروتين")
        return back(d, "workout_page")

    @app.get("/workout/routine/<int:rid>")
    @login_required
    def routine_page(rid):
        r = own_routine(rid)
        items = db.get().execute("SELECT * FROM routine_items WHERE routine_id=? ORDER BY id", (rid,)).fetchall()
        d = parse_date(request.args.get("date"))
        shown = [dict(i, item=library.by_name.get(i["name"])) for i in items]
        total = sum(exercises.kcal_for(x["item"], weight_on(d), x["intensity"] or "normal", minutes=x["minutes"],
                                       sets=x["sets"], reps=x["reps"]) for x in shown if x["item"])
        return render_template("routine.html", r=r, items=shown, d=d, total=round(total))

    @app.post("/workout/routine/<int:rid>/item/<int:item>")
    @login_required
    def routine_item(rid, item):
        own_routine(rid)
        con = db.get()
        row = con.execute("SELECT * FROM routine_items WHERE id=? AND routine_id=?", (item, rid)).fetchone()
        if not row:
            abort(404)
        if request.form.get("remove"):
            con.execute("DELETE FROM routine_items WHERE id=?", (item,))
        else:
            try:
                w = parse_workout({**request.form, "name": row["name"]})
            except ValueError as e:
                flash(str(e))
            else:
                con.execute("UPDATE routine_items SET sets=?,reps=?,load=?,minutes=?,intensity=? WHERE id=?",
                            (w["sets"], w["reps"], w["load"], w["minutes"], w["intensity"], item))
        con.commit()
        return redirect(url_for("routine_page", rid=rid, date=request.form.get("date", "")))

    @app.post("/workout/routine/<int:rid>/rename")
    @login_required
    def routine_rename(rid):
        own_routine(rid)
        name = request.form.get("name", "").strip()[:60]
        if name:
            db.get().execute("UPDATE routines SET name=? WHERE id=?", (name, rid))
            db.get().commit()
        return redirect(url_for("routine_page", rid=rid, date=request.form.get("date", "")))

    @app.post("/workout/routine/<int:rid>/delete")
    @login_required
    def routine_delete(rid):
        own_routine(rid)
        db.get().execute("DELETE FROM routines WHERE id=?", (rid,))
        db.get().commit()
        flash("اتمسح الروتين")
        return back(parse_date(request.form.get("date")), "workout_page")

    @app.post("/workout/routine/<int:rid>/log")
    @login_required
    def routine_log(rid):
        r = own_routine(rid)
        d = parse_date(request.form.get("date"))
        con = db.get()
        weight, total, count = weight_on(d), 0.0, 0
        for row in con.execute("SELECT * FROM routine_items WHERE routine_id=? ORDER BY id", (rid,)):
            try:
                w = parse_workout(dict(name=row["name"], sets=row["sets"] or "", reps=row["reps"] or "",
                                       load=row["load"] or "", minutes=row["minutes"] or "",
                                       intensity=row["intensity"] or "normal"))
            except ValueError:
                continue
            total += insert_workout(d, w, weight)
            count += 1
        con.commit()
        flash(f"اتسجل روتين {r['name']}: {count} تمرين، حرق حوالي {round(total)} سعر" if count else "الروتين فاضي")
        return back(d, "workout_page")

    def upsert_day(d, **fields):
        """بيغير الخانات المطلوبة بس في سجل اليوم."""
        con = db.get()
        con.execute("INSERT OR IGNORE INTO days(user_id,date) VALUES(?,?)", (g.user["id"], d.isoformat()))
        for column, value in fields.items():
            assert column in ("weight", "steps", "steps_auto", "food_done")
            con.execute(f"UPDATE days SET {column}=? WHERE user_id=? AND date=?",
                        (value, g.user["id"], d.isoformat()))
        con.commit()

    def day_form(page="today"):
        d = parse_date(request.form.get("date"))
        return d, page if request.form.get("next") != "food" else "food_page"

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
        upsert_day(d, weight=weight, steps=steps, steps_auto=0,
                   food_done=1 if request.form.get("food_done") else 0)
        flash("اتحفظ")
        return back(d)

    @app.post("/day/weight")
    @login_required
    def save_weight():
        d, page = day_form()
        try:
            weight = number("weight", 35, 250) if request.form.get("weight", "").strip() else None
        except ValueError as e:
            flash(str(e))
            return back(d, page)
        upsert_day(d, weight=weight)
        flash("اتحفظ الوزن" if weight else "اتمسح الوزن")
        return back(d, page)

    @app.post("/day/steps")
    @login_required
    def save_steps():
        d, page = day_form()
        try:
            steps = number("steps", 0, 80000, int) if request.form.get("steps", "").strip() else None
        except ValueError as e:
            flash(str(e))
            return back(d, page)
        # خانة فاضية: نرجع لعداد الموبايل (لو متفعل)
        upsert_day(d, steps=steps, steps_auto=0)
        flash("اتحفظت الخطوات")
        return back(d, page)

    @app.post("/day/done")
    @login_required
    def save_done():
        d, page = day_form()
        upsert_day(d, food_done=1 if request.form.get("done") == "1" else 0)
        flash("اتقفل تسجيل أكل اليوم" if request.form.get("done") == "1" else "اتفتح تسجيل أكل اليوم")
        return back(d, page)

    @app.post("/delete/<kind>/<int:item>")
    @login_required
    def delete(kind, item):
        table = {"food": "foods_log", "water": "water_log", "exercise": "exercise_log",
                 "custom": "custom_foods", "meal": "meals"}.get(kind)
        if not table:
            abort(404)
        page = "food_page" if kind in ("food", "custom", "meal") else "workout_page" if kind == "exercise" else "today"
        cur = db.get().execute(f"DELETE FROM {table} WHERE id=? AND user_id=?", (item, g.user["id"]))
        db.get().commit()
        if not cur.rowcount:
            abort(404)
        return back(parse_date(request.form.get("date")), page)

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
                    stats.kcal_status(r.food, r.target)))
        week_nutri = []
        if not h.empty:
            for _, r in h.iloc[-7:].iterrows():
                if pd.isna(r.food):
                    continue
                rows = db.get().execute("SELECT * FROM foods_log WHERE user_id=? AND date=?",
                                        (g.user["id"], r.date)).fetchall()
                train = nutrition.training(g.user, r.ex_kcal, r.minutes, r.sets)
                week_nutri.append(dict(date=r.date[5:], **nutrition.verdict(
                    nutrition.for_day(g.user, train), nutrition.totals(rows), MIN_KCAL[g.user["sex"]])))
        extra["week_nutri"] = week_nutri
        extra["levels"] = nutrition.LEVELS
        low, high = stats.kcal_range(g.user["kcal_target"])
        return render_template("stats.html", **extra, low=low, high=high, week=week, month=month, p=prediction, chart=chart,
                               streak=0 if h.empty else stats.streak(h))

    return app


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
