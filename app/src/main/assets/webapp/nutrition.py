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


TRAIN_SHARE = {"lose": 0.5, "keep": 0.75, "gain": 1.0}   # نسبة الحرق اللي بنرجّعها في الأكل
TRAIN_CARB_SHARE = (0.50, 0.65)


def training(user, kcal, minutes, sets):
    """تعديل هدف اليوم لو فيه تمرين: سعرات زيادة، بروتين أعلى بعد تمارين الحديد، وكارب أعلى."""
    from exercises import MIN_EXTRA_KCAL
    if kcal < MIN_EXTRA_KCAL:
        return None
    extra = min(kcal * TRAIN_SHARE[user["goal"]], 0.35 * user["kcal_target"])
    strength = sets >= 6
    return dict(kcal=int(round(extra / 10) * 10), burn=round(kcal), minutes=round(minutes), sets=int(sets),
                strength=strength, protein=round(user["weight"] * PROTEIN_PER_KG[user["goal"]] * 0.1) if strength else 0,
                carb_boost=minutes >= 30 or kcal >= 200)


def for_day(user, train):
    """نسخة من المستخدم بهدف اليوم (لو فيه تمرين)."""
    out = dict(user)
    if train:
        out["kcal_target"] = user["kcal_target"] + train["kcal"]
        out["train"] = train
    return out


def targets(user):
    kcal, weight = user["kcal_target"], user["weight"]
    train = user["train"] if "train" in user.keys() else None
    carb_share = TRAIN_CARB_SHARE if train and train["carb_boost"] else CARB_SHARE
    protein_min = round(weight * PROTEIN_PER_KG[user["goal"]]) + (train["protein"] if train else 0)
    return dict(
        kcal=kcal, train=train, carb_share=carb_share,
        protein_min=protein_min,
        protein_max=max(round(weight * PROTEIN_MAX_PER_KG), protein_min + 10),
        carbs=tuple(round(kcal * s / 4) for s in carb_share),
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
    cs = goal["carb_share"]
    cr = f"{round(100 * cs[0])}-{round(100 * cs[1])}%"
    state = _band(c, *cs, 0.05)
    items.append(dict(key="carbs", label="الكارب", state=state, value=round(100 * c),
                      target=cr, say=f"الكارب {round(100 * c)}% من أكلك، "
                      + (f"أعلى من المناسب ({cr})" if c > cs[1] else f"أقل من المناسب ({cr})")))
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


def _item(row, amount):
    p = portion(row, amount)
    return dict(name=row["name"], amount=amount, unit=row.unit, category=row.category,
                **{k: round(v, 1) for k, v in p.items()})


# ---------- البحث عن وجبة بالأرقام ----------
SINGLE_G = tuple(range(25, 401, 25))
COMBO_PROTEIN_G, COMBO_CARB_G = tuple(range(50, 251, 25)), tuple(range(25, 301, 25))
COMBO_VEG_G = 100
BALANCE_W = 1.5
KCAL_W = 2.0                 # السعرات أهم من الباقي في الترتيب
LIKED_EDGE = 0.02            # الأكل اللي بتحبه بياخد أفضلية في الترتيب لو قريب من غيره
MACROS = ("protein", "carbs", "fat")


def catalog(foods, customs=(), disliked=(), category=None):
    """كل الأصناف اللي نقدر نبني منها وجبة: من الداتا ومن أكلات المستخدم."""
    items = []
    pool = foods if category else suggestable(foods)
    if category:
        pool = pool[(pool.category == category) & pool.unit.isin(["g", "ml", "piece"])
                    & pool.protein_g.notna() & (pool.energy_kcal > 0)]
    for i, row in pool.iterrows():
        if row["name"] in disliked:
            continue
        div = 1 if row.unit == "piece" else 100
        items.append(dict(id=f"f{i}", name=row["name"], category=row.category, unit=row.unit, div=div,
                          kcal=row.energy_kcal, protein=row.protein_g, carbs=row.carbohydrate_g,
                          fat=row.fat_g, fiber=row.fiber_g))
    if not category or category == "أكلاتي":
        for c in customs:
            if c["name"] in disliked:
                continue
            per = 1 if c["unit"] == "serving" else 100
            items.append(dict(id=f"c{c['id']}", name=c["name"], category="أكلاتي", unit=c["unit"], div=per,
                              kcal=c["kcal"], protein=c["protein"], carbs=c["carbs"], fat=c["fat"],
                              fiber=0.0))
    return items


def amounts_of(item):
    if item["unit"] == "piece":
        return (0.5, 1, 1.5, 2, 3, 4)
    if item["unit"] == "serving":
        return (0.5, 1, 1.5, 2, 3)
    return SINGLE_G


def scaled(item, amount):
    f = amount / item["div"]
    return {k: (None if item[k] is None else item[k] * f) for k in ("kcal", *MACROS, "fiber")}


def distance(total, goal):
    """بُعد الوجبة عن الهدف (صفر = مطابقة). السعرات أثقل، والأرقام المطلوبة بس هي اللي بتتحسب."""
    err = KCAL_W * abs(total["kcal"] - goal["kcal"]) / goal["kcal"]
    n = KCAL_W
    for k in MACROS:
        if goal.get(k) is not None:
            err += abs((total[k] or 0) - goal[k]) / max(goal[k], 10)
            n += 1
    # الأرقام اللي ما طلبتهاش ما تطلعش مختلة (كله نشا أو من غير دهون خالص)
    kcal = max(total["kcal"], 1)
    carb_share, fat_share = 4 * (total["carbs"] or 0) / kcal, 9 * (total["fat"] or 0) / kcal
    if goal.get("carbs") is None:
        err += BALANCE_W * max(carb_share - 0.65, 0)
    if goal.get("fat") is None:
        err += BALANCE_W * (max(0.12 - fat_share, 0) + max(fat_share - 0.45, 0))
    return err / n


def fit(total, goal):
    """لكل رقم مطلوب: (الاسم، اللي في الوجبة، المطلوب، الحالة ok/near/far)."""
    rows = []
    for key, label, tol in (("kcal", "السعرات", 0.10), ("protein", "البروتين", 0.20),
                            ("carbs", "الكارب", 0.20), ("fat", "الدهون", 0.20)):
        want = goal.get(key)
        if want is None:
            continue
        rel = abs(total[key] - want) / max(want, 10)
        rows.append(dict(label=label, value=round(total[key]), target=round(want),
                         state="ok" if rel <= tol else "near" if rel <= 2 * tol else "far"))
    return rows


def _entry(kind, parts, goal, score):
    total = {k: sum((p[k] or 0) for p in parts) for k in ("kcal", *MACROS, "fiber")}
    return dict(kind=kind, score=score, fit=fit(total, goal),
                items=[dict(id=p["id"], name=p["name"], amount=p["amount"], unit=p["unit"],
                            kcal=round(p["kcal"])) for p in parts],
                total={k: round(v) for k, v in total.items()})


def find_meals(foods, goal, customs=(), saved=(), liked=(), disliked=(), mode="both",
               category=None, limit=8):
    """goal: kcal إجباري، وprotein / carbs / fat اختياري. بيرجع الأقرب للهدف."""
    items = catalog(foods, customs, disliked, category)
    need = [k for k in MACROS if goal.get(k) is not None]
    items = [i for i in items if all(i[k] is not None for k in need)]
    boost = lambda names: -LIKED_EDGE * sum(1 for n in names if n in liked)
    singles, combos = [], []

    if mode in ("single", "both"):
        for item in items:
            best = None
            for amount in amounts_of(item):
                part = dict(item, amount=amount, **scaled(item, amount))
                if not 0.6 * goal["kcal"] <= part["kcal"] <= 1.4 * goal["kcal"]:
                    continue
                score = distance(part, goal)
                if best is None or score < best[0]:
                    best = (score, part)
            if best:
                singles.append(_entry("single", [best[1]], goal, best[0] + boost([item["name"]])))
        for m in saved:
            if all(m.get(k) is not None for k in need) and m["name"] not in disliked:
                part = dict(id=f"m{m['id']}", name=m["name"], amount=1, unit="meal", kcal=m["kcal"],
                            protein=m["protein"], carbs=m["carbs"], fat=m["fat"], fiber=0.0)
                if 0.6 * goal["kcal"] <= part["kcal"] <= 1.4 * goal["kcal"]:
                    singles.append(_entry("meal", [part], goal, distance(part, goal) - LIKED_EDGE))
        singles.sort(key=lambda e: (e["score"], e["items"][0]["name"]))
        singles = singles[:limit]

    if mode in ("combo", "both"):
        def role(cats, key, extra=lambda i: True, count=8):
            pool = [i for i in items if i["category"].startswith(cats) and extra(i) and i["unit"] != "serving"
                    and i["kcal"] > 0]
            pool.sort(key=lambda i: (i["name"] not in liked, -key(i), i["name"]))
            return pool[:count]
        proteins = role(PROTEIN_CATS, lambda i: (i["protein"] or 0) / i["kcal"],
                        lambda i: (i["protein"] or 0) / i["kcal"] >= 0.06, 10)
        carbs = role(CARB_CATS, lambda i: i["fiber"] or 0,
                     lambda i: (i["carbs"] or 0) * 4 >= 0.55 * i["kcal"], 8)
        vegs = role(("خضروات", "خضار"), lambda i: i["fiber"] or 0, count=6)
        best = {}
        for p in proteins:
            for ap in COMBO_PROTEIN_G if p["unit"] != "piece" else (1, 2, 3):
                sp = scaled(p, ap)
                if sp["kcal"] > 1.2 * goal["kcal"] or (sp["protein"] or 0) < 10:
                    continue
                for c in carbs:
                    if c["name"] == p["name"]:
                        continue
                    for ac in COMBO_CARB_G if c["unit"] != "piece" else (0.5, 1, 2, 3):
                        sc = scaled(c, ac)
                        base = {k: (sp[k] or 0) + (sc[k] or 0) for k in sp}
                        if base["kcal"] > 1.4 * goal["kcal"]:
                            continue
                        for v in (None, *vegs):
                            if v is None:
                                total, names, parts = base, (p["name"], c["name"], ""), ((p, ap), (c, ac))
                            else:
                                sv = scaled(v, COMBO_VEG_G if v["unit"] != "piece" else 1)
                                total = {k: base[k] + (sv[k] or 0) for k in base}
                                names = (p["name"], c["name"], v["name"])
                                parts = ((p, ap), (c, ac), (v, COMBO_VEG_G if v["unit"] != "piece" else 1))
                            if not 0.75 * goal["kcal"] <= total["kcal"] <= 1.25 * goal["kcal"]:
                                continue
                            score = distance(total, goal) + boost(names)
                            if names not in best or score < best[names][0]:
                                best[names] = (score, parts)
        chosen, used = [], {}
        for names, (score, parts) in sorted(best.items(), key=lambda kv: (kv[1][0], kv[0])):
            if used.get(names[0], 0) >= 2 or used.get(names[1], 0) >= 3:
                continue          # تنويع: مش نفس البروتين أو النشا في كل النتايج
            used[names[0]] = used.get(names[0], 0) + 1
            used[names[1]] = used.get(names[1], 0) + 1
            chosen.append(_entry("combo", [dict(i, amount=a, **scaled(i, a)) for i, a in parts],
                                 goal, score))
            if len(chosen) == limit:
                break
        combos = chosen
    return dict(singles=singles, combos=combos)


SLOTS = (
    ("الفطار", 0.25, ("بيض", "جبن"), ("عيش",), ("خضروات", "فواكه")),
    ("الغدا", 0.35, ("لحوم", "أسماك"), ("حبوب", "بقوليات"), ("خضروات", "خضار")),
    ("سناك", 0.15, ("جبن",), (), ("فواكه",)),
    ("العشا", 0.25, ("جبن", "بيض", "أسماك"), ("عيش",), ("خضروات",)),
)


def _pick(pool, index):
    """لو فيه أكل بتحبه في الدور ده بنثبت عليه ونلف بينهم بس، ولو لأ بنلف على أحسن 5."""
    favorites = pool[pool.liked]
    if len(favorites):
        return favorites.iloc[index % len(favorites)]
    return pool.iloc[index % min(len(pool), 5)]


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


def plan(user, foods, liked=(), variant=0, disliked=()):
    """نظام يوم كامل بيقترب من سعرات وبروتين المستخدم. variant بيغير الأصناف."""
    goal = targets(user)
    foods = suggestable(foods)
    foods = foods[~foods.name.isin(disliked)]
    out = []
    for n, (slot, share, prot, carb, veg) in enumerate(SLOTS):
        k, p = goal["kcal"] * share, goal["protein_min"] * share * 1.05
        items = []
        pp = _pool(foods, prot, liked, protein=True)
        vp = _pool(foods[foods.energy_kcal <= 100], veg, liked)
        if pp.empty:
            continue
        row = _pick(pp, variant + n)
        amount = _scale(row, want_protein=p * 0.85)
        first = portion(row, amount)
        if first["kcal"] > 0.6 * k:
            amount = _scale(row, want_kcal=0.6 * k)
            first = portion(row, amount)
        items.append(_item(row, amount))
        spent = first["kcal"]
        if not vp.empty:
            v = _pick(vp, variant + n)
            items.append(_item(v, 1 if v.unit == "piece" else 150))
            spent += items[-1]["kcal"]
        if carb and k - spent > 50:
            cp = _pool(foods[(foods.carbohydrate_g * 4 >= 0.6 * foods.energy_kcal.clip(lower=1))
                             & (foods.energy_kcal <= 400)], carb, liked)
            if not cp.empty:
                c = _pick(cp, variant + n)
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
