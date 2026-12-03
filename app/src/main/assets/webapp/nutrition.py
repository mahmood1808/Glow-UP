"""أهداف البروتين والكارب والدهون والسكر والألياف، وتقييم اليوم، واقتراح اللي ناقص.

الأرقام مبنية على إرشادات عامة للبالغين الأصحاء (مش بديل لأخصائي تغذية):
- بروتين: حد أدنى بالجرام لكل كجم (RDA = 0.8، وللتخسيس والتضخيم أعلى حسب
  مواقف ISSN / ESPEN). الحد الأقصى 2.0 جم/كجم.
- كارب 45-60% ودهون 20-35% من السعرات (مدى AMDR عند معهد الطب الأمريكي).
- السكر الحر أقل من 10% من السعرات (منظمة الصحة العالمية). السكر الحر هو
  السكر المضاف، وكمان العسل وسكر العصائر.
- ألياف: 14 جم لكل 1000 سعر (DRI).
"""
import pandas as pd

PROTEIN_PER_KG = {"lose": 1.4, "keep": 1.0, "gain": 1.2}
PROTEIN_MAX_PER_KG = 2.0
CARB_SHARE, FAT_SHARE = (0.45, 0.60), (0.20, 0.35)
SUGAR_MAX_SHARE = 0.10
FIBER_PER_1000 = 14
MEAL_MAX_KCAL = 650         # أكبر وجبة بنقترحها
MIN_COVERAGE = 0.8          # أقل نسبة سعرات ليها بيانات عشان نقيّم

LEVELS = {
    "good": "متوازن",
    "ok": "محتاج تعديل بسيط",
    "low": "ناقص حاجة مهمة",
    "skip": "من غير تقييم",
}

# أصناف ما تتقترحش كحل لنقص البروتين أو الألياف
NOT_SUGGESTED = ("شوكولاتات", "بسكويت", "شيبسي", "حلويات", "إضافات", "مشروبات", "عصائر",
                 "ساندوتشات")
ODD_NAMES = ("بقسماط|بلبن|أطفال|بارميزان|مطحون|سناكس|محشي|مقلي|بالقشطة|بالسمن|سمن|زبدة|مايونيز"
             "|صوص|بصل|ثوم|ليمون|سكر|حلو|عسل|كابوريا|زبيب|قمر الدين|تمر|بلح|رطب|مقرمش|رقائق|بقدونس|مجفف|عجوة|فشار|مخلل|طحينة|مكسرات")
PROTEIN_CATS = ("لحوم", "أسماك", "جبن", "بيض", "بقوليات")
FIBER_CATS = ("خضروات", "فواكه", "بقوليات", "خضار")
CARB_CATS = ("حبوب", "عيش", "بقوليات")


def targets(user):
    kcal, weight = user["kcal_target"], user["weight"]
    return dict(
        kcal=kcal,
        protein_min=round(weight * PROTEIN_PER_KG[user["goal"]]),
        protein_max=round(weight * PROTEIN_MAX_PER_KG),
        carbs=tuple(round(kcal * s / 4) for s in CARB_SHARE),
        fat=tuple(round(kcal * s / 9) for s in FAT_SHARE),
        sugar_max=round(kcal * SUGAR_MAX_SHARE / 4),
        fiber_min=round(FIBER_PER_1000 * kcal / 1000))


def totals(rows):
    """مجاميع اليوم + نسبة السعرات اللي ليها بيانات (الباقي يتحسب صفر)."""
    out = {k: 0.0 for k in ("kcal", "protein", "fat", "carbs", "sugar", "fiber")}
    known = {"macros": 0.0, "sugar": 0.0, "fiber": 0.0}
    for r in rows:
        kcal = r["kcal"] or 0
        for k in out:
            out[k] += r[k] or 0
        if None not in (r["protein"], r["fat"], r["carbs"]):
            known["macros"] += kcal
        if r["sugar"] is not None:
            known["sugar"] += kcal
        if r["fiber"] is not None:
            known["fiber"] += kcal
    total = out["kcal"]
    out["coverage"] = {k: (v / total if total else 1.0) for k, v in known.items()}
    return out


def _band(value, low, high, margin):
    if low <= value <= high:
        return "ok"
    return "near" if low - margin <= value <= high + margin else "low"


def verdict(user, t, min_kcal):
    """تقييم يوم اتقفل تسجيله. المفتاح 'level' واحد من LEVELS."""
    goal = targets(user)
    if t["kcal"] < min_kcal:
        return dict(level="skip", items=[],
                    reason="الأكل المسجل أقل من الحد الأدنى للسعرات، فمش هقيّم اليوم ده.")
    if t["coverage"]["macros"] < MIN_COVERAGE:
        return dict(level="skip", items=[],
                    reason="فيه أصناف من غير بروتين أو كارب أو دهون، فالتقييم مش هيبقى دقيق.")
    energy = 4 * t["protein"] + 4 * t["carbs"] + 9 * t["fat"]
    share = lambda grams, per: per * grams / energy if energy else 0
    items = []

    p, pmin, pmax = t["protein"], goal["protein_min"], goal["protein_max"]
    state = "ok" if pmin <= p <= pmax else ("near" if 0.8 * pmin <= p < pmin or p > pmax else "low")
    items.append(dict(key="protein", label="البروتين", state=state, value=round(p),
                      target=f"{pmin}+ جم", say=f"البروتين {round(p)} من {pmin} جم" if p < pmin
                      else f"البروتين {round(p)} جم، أكتر من اللازم ({pmax} جم)"))

    c = share(t["carbs"], 4)
    state = _band(c, *CARB_SHARE, 0.05)
    items.append(dict(key="carbs", label="الكارب", state=state, value=round(100 * c),
                      target="45-60%", say=f"الكارب {round(100 * c)}% من أكلك، "
                      + ("أعلى من المناسب (45-60%)" if c > CARB_SHARE[1] else "أقل من المناسب (45-60%)")))
    f = share(t["fat"], 9)
    state = _band(f, *FAT_SHARE, 0.05)
    items.append(dict(key="fat", label="الدهون", state=state, value=round(100 * f),
                      target="20-35%", say=f"الدهون {round(100 * f)}% من أكلك، "
                      + ("أعلى من المناسب (20-35%)" if f > FAT_SHARE[1] else "أقل من المناسب (20-35%)")))
    if t["coverage"]["sugar"] >= MIN_COVERAGE:
        s = t["sugar"]
        ratio = s * 4 / t["kcal"] if t["kcal"] else 0
        state = "ok" if ratio <= SUGAR_MAX_SHARE else ("near" if ratio <= 0.15 else "low")
        items.append(dict(key="sugar", label="السكر الحر", state=state, value=round(s),
                          target=f"أقل من {goal['sugar_max']} جم",
                          say=f"السكر الحر {round(s)} جم، والمناسب أقل من {goal['sugar_max']} جم"))
    if t["coverage"]["fiber"] >= MIN_COVERAGE:
        fi, fmin = t["fiber"], goal["fiber_min"]
        state = "ok" if fi >= fmin else ("near" if fi >= 0.7 * fmin else "low")
        items.append(dict(key="fiber", label="الألياف", state=state, value=round(fi),
                          target=f"{fmin}+ جم",
                          say=f"الألياف {round(fi)} من {fmin} جم، زوّد خضار أو فاكهة أو بقوليات"))

    lows = [i for i in items if i["state"] == "low"]
    nears = [i for i in items if i["state"] == "near"]
    protein_low = any(i["key"] == "protein" and i["state"] == "low" for i in items)
    if protein_low or len(lows) >= 2:
        level = "low"
    elif lows or len(nears) >= 2:
        level = "ok"
    else:
        level = "good"
    worst = (lows or nears or [None])[0]
    reason = worst["say"] if worst else "أهدافك من البروتين والألياف والسكر في المدى المناسب."
    return dict(level=level, items=items, reason=reason)


def remaining(user, t):
    goal = targets(user)
    return dict(protein=max(goal["protein_min"] - t["protein"], 0),
                fiber=max(goal["fiber_min"] - t["fiber"], 0),
                kcal=max(goal["kcal"] - t["kcal"], 0))


def portion(row, amount):
    """قيم الصنف لكمية معينة (جرام/ملّي أو عدد لو بالواحدة)."""
    factor = amount if row.unit in ("piece", "spoon") else amount / 100
    return dict(kcal=row.energy_kcal * factor, protein=row.protein_g * factor,
                carbs=row.carbohydrate_g * factor, fat=row.fat_g * factor,
                sugar=row.sugar_g * factor, fiber=row.fiber_g * factor)


def amounts(row):
    if row.unit == "piece":
        return (1, 2, 3)
    if row.category.startswith(("خضروات", "فواكه", "خضار")):
        return (50, 100, 150, 200)
    return (50, 100, 150, 200, 250)


def suggestable(foods):
    ok = ~foods.category.str.startswith(NOT_SUGGESTED) & foods.unit.isin(["g", "piece"])
    ok &= foods.protein_g.notna() & foods.fiber_g.notna() & (foods.energy_kcal > 0)
    ok &= ~foods.name.str.contains(ODD_NAMES)
    ok &= foods.fat_g * 9 <= 0.45 * foods.energy_kcal.clip(lower=1)
    ok &= foods.sugar_g * 4 <= 0.2 * foods.energy_kcal.clip(lower=1) * (
        1 + 2 * foods.category.str.startswith("فواكه"))
    return foods[ok]


def _gain(p, left):
    return min(p["protein"], left["protein"]) / left["protein"] if left["protein"] >= 5 else 0.0, \
           min(p["fiber"], left["fiber"]) / left["fiber"] if left["fiber"] >= 3 else 0.0


def _best(foods, left, cats, liked, weight, skip=()):
    """أحسن صنف في الفئات دي: (درجة, صف, كمية). كل صنف بأحسن كمية ليه."""
    best = []
    pool = foods[foods.category.str.startswith(cats)]
    for i, row in pool.iterrows():
        if row["name"] in skip:
            continue
        top = None
        for amount in amounts(row):
            p = portion(row, amount)
            if p["kcal"] > left["kcal"]:
                continue
            gp, gf = _gain(p, left)
            score = weight[0] * gp + weight[1] * gf - 0.15 * p["kcal"] / max(left["kcal"], 1)
            if top is None or score > top[0]:
                top = (score, amount)
        if top and top[0] > 0.02:
            best.append((top[0] * (1.25 if row["name"] in liked else 1), row, top[1]))
    return sorted(best, key=lambda x: (-x[0], x[1]["name"]))


def _item(row, amount):
    p = portion(row, amount)
    return dict(name=row["name"], amount=amount, unit=row.unit, category=row.category,
                **{k: round(v, 1) for k, v in p.items()})


def suggest(foods, left, liked=(), saved=(), limit=3):
    """وجبات تغطي اللي ناقص. saved = [(اسم, {kcal, protein, fiber})] من وجباته المحفوظة."""
    if left["kcal"] < 120 or (left["protein"] < 5 and left["fiber"] < 3):
        return dict(meals=[], saved=[])
    foods = suggestable(foods)
    left = dict(left, kcal=min(left["kcal"], MEAL_MAX_KCAL))
    mine = []
    for name, p in saved:
        if p["kcal"] <= left["kcal"] and p["kcal"] > 0:
            gp, gf = _gain(p, left)
            if gp + gf >= 0.25:
                mine.append((gp + gf, name, p))
    mine = [dict(name=n, **{k: round(v) for k, v in p.items()})
            for _, n, p in sorted(mine, key=lambda x: -x[0])[:2]]

    meals = []
    proteins = _best(foods, left, PROTEIN_CATS, liked, (1, 0.3))
    first, rest_of = [], []
    for entry in proteins:      # أول صنف من كل فئة الأول، عشان التنوع
        (rest_of if any(e[1].category == entry[1].category for e in first) else first).append(entry)
    for _, row, amount in (first + rest_of)[:limit]:
        items = [_item(row, amount)]
        rest = dict(protein=left["protein"] - items[0]["protein"],
                    fiber=left["fiber"] - items[0]["fiber"],
                    kcal=left["kcal"] - items[0]["kcal"])
        if rest["fiber"] >= 3 and rest["kcal"] > 40:
            side = _best(foods, rest, ("خضروات", "فواكه", "خضار"), liked, (0.2, 1),
                         skip={items[0]["name"]})
            if side:
                items.append(_item(side[0][1], side[0][2]))
        meals.append(dict(items=items, **{k: round(sum(i[k] for i in items))
                                           for k in ("kcal", "protein", "fiber")}))
    return dict(meals=meals, saved=mine)


SLOTS = (
    ("الفطار", 0.25, ("بيض", "جبن"), ("عيش",), ("خضروات", "فواكه")),
    ("الغدا", 0.35, ("لحوم", "أسماك"), ("حبوب", "بقوليات"), ("خضروات", "خضار")),
    ("سناك", 0.15, ("جبن",), (), ("فواكه",)),
    ("العشا", 0.25, ("جبن", "بيض", "أسماك"), ("عيش",), ("خضروات",)),
)


def _pool(foods, cats, liked, protein=False):
    pool = foods[foods.category.str.startswith(cats)].copy()
    if protein:
        pool = pool[(pool.protein_g / pool.energy_kcal.clip(lower=1) >= 0.06)
                    & (pool.fat_g * 9 <= 0.55 * pool.energy_kcal.clip(lower=1))
                    & ~pool.name.str.contains("مقلي|بالسمن|بالقشطة")]
        pool["density"] = pool.protein_g / pool.energy_kcal.clip(lower=1)
    else:
        pool["density"] = 0.0
    pool["liked"] = pool.name.isin(liked)
    return pool.sort_values(["liked", "density", "name"], ascending=[False, False, True])


def _scale(row, want_kcal=None, want_protein=None):
    """الكمية اللي تحقق سعرات أو بروتين معين، مقربة."""
    if want_protein is not None:
        per = max(row.protein_g, 0.01)
        want = want_protein
    else:
        per, want = max(row.energy_kcal, 1), want_kcal
        per = per
    if row.unit == "piece":
        return min(max(round(want / per * 2) / 2, 0.5), 4)
    per_g = (row.protein_g if want_protein is not None else row.energy_kcal) / 100
    return min(max(5 * round(want / max(per_g, 0.01) / 5), 30), 300)


def plan(user, foods, liked=(), variant=0):
    """نظام يوم كامل بيقترب من سعرات وبروتين المستخدم. variant بيغير الأصناف."""
    goal = targets(user)
    foods = suggestable(foods)
    out = []
    for n, (slot, share, prot, carb, veg) in enumerate(SLOTS):
        k, p = goal["kcal"] * share, goal["protein_min"] * share * 1.05
        items = []
        pp = _pool(foods, prot, liked, protein=True)
        vp = _pool(foods[foods.energy_kcal <= 100], veg, liked)
        if pp.empty:
            continue
        row = pp.iloc[(variant + n) % min(len(pp), 5)]
        amount = _scale(row, want_protein=p * 0.85)
        first = portion(row, amount)
        if first["kcal"] > 0.6 * k:
            amount = _scale(row, want_kcal=0.6 * k)
            first = portion(row, amount)
        items.append(_item(row, amount))
        spent = first["kcal"]
        if not vp.empty:
            v = vp.iloc[(variant + n) % min(len(vp), 5)]
            items.append(_item(v, 1 if v.unit == "piece" else 150))
            spent += items[-1]["kcal"]
        if carb and k - spent > 50:
            cp = _pool(foods[(foods.carbohydrate_g * 4 >= 0.6 * foods.energy_kcal.clip(lower=1))
                             & (foods.energy_kcal <= 400)], carb, liked)
            if not cp.empty:
                c = cp.iloc[(variant + n) % min(len(cp), 5)]
                items.append(_item(c, _scale(c, want_kcal=k - spent)))
        out.append(dict(slot=slot, items=items))
    prot_kcal = sum(m["items"][0]["kcal"] for m in out)
    other_kcal = sum(i["kcal"] for m in out for i in m["items"][1:])
    r_prot = min(max(goal["kcal"] / max(prot_kcal + other_kcal, 1), 0.8), 1.0)  # البروتين ما يزيدش
    r_other = min(max((goal["kcal"] - prot_kcal * r_prot) / max(other_kcal, 1), 0.7), 2.4)
    by_name = {r["name"]: r for _, r in foods.iterrows()}
    for m in out:
        m["items"] = [_item(by_name[i["name"]], (
            max(round(i["amount"] * r * 2) / 2, 0.5) if i["unit"] == "piece"
            else 5 * round(i["amount"] * r / 5)))
            for n, i in enumerate(m["items"]) for r in [r_prot if n == 0 else r_other]]
    for m in out:
        m.update({x: round(sum(i[x] for i in m["items"])) for x in ("kcal", "protein", "fiber")})
    return out


def plan_totals(meals):
    return {x: sum(m[x] for m in meals) for x in ("kcal", "protein", "fiber")}


def plan_ready(con, user, days=7, weights=2):
    n = con.execute("SELECT COUNT(*) FROM days d WHERE user_id=? AND food_done=1 AND EXISTS("
                    "SELECT 1 FROM foods_log f WHERE f.user_id=d.user_id AND f.date=d.date)",
                    (user["id"],)).fetchone()[0]
    w = con.execute("SELECT COUNT(*) FROM days WHERE user_id=? AND weight IS NOT NULL",
                    (user["id"],)).fetchone()[0]
    return dict(ready=n >= days and w >= weights, days=n, need_days=days, weights=w,
                need_weights=weights)
