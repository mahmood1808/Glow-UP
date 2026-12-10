"""داتا التمارين: التحميل، التصنيف (بيت / جيم / رياضة + مجموعات العضلات)، البحث، وحساب السعرات."""
from pathlib import Path

import pandas as pd

import search

MODES = (("gym", "جيم", "dumbbell"), ("home", "بيت", "home"), ("sport", "رياضة", "ball"))
MODE_KEYS = tuple(k for k, _, _ in MODES)
SETS_REST = 60          # راحة افتراضية بين المجموعات بالثواني
MIN_EXTRA_KCAL = 40     # أقل حرق نعتبره يوم تمرين في تعديل الأكل

# مجموعات العضلات اللي بتظهر كتصنيفات (بالترتيب)
MUSCLE_GROUP = {
    "صدر": "صدر", "ظهر": "ظهر", "كتف": "كتف", "باي": "باي", "تراي": "تراي", "ساعد": "ساعد",
    "بطن": "بطن", "رجل": "رجل", "فخذ أمامي": "رجل", "فخذ خلفي": "رجل", "فخذ داخلي": "رجل",
    "سمانة": "رجل", "مؤخرة": "مؤخرة", "جسم كامل": "جسم كامل"}
GROUP_ORDER = ["صدر", "ظهر", "كتف", "باي", "تراي", "ساعد", "بطن", "رجل", "مؤخرة", "جسم كامل",
               "كارديو وHIIT", "مرونة ويوجا"]
GROUP_ICON = {"صدر": "dumbbell", "ظهر": "dumbbell", "كتف": "dumbbell", "باي": "dumbbell", "تراي": "dumbbell",
              "ساعد": "dumbbell", "بطن": "flame", "رجل": "steps", "مؤخرة": "steps", "جسم كامل": "flame",
              "كارديو وHIIT": "flame", "مرونة ويوجا": "leaf"}
# الرياضات: كلمة في الاسم -> مجموعة
SPORT_RULES = (
    ("كورة", "كورة وألعاب"), ("كرة", "كورة وألعاب"), ("تنس", "كورة وألعاب"), ("هوكي", "كورة وألعاب"),
    ("رغبي", "كورة وألعاب"), ("بولينج", "كورة وألعاب"), ("جولف", "كورة وألعاب"), ("بادل", "كورة وألعاب"),
    ("سباحة", "مية"), ("تجديف", "مية"), ("كاياك", "مية"), ("تزلج على الماء", "مية"),
    ("ملاكمة", "قتال"), ("كيك", "قتال"), ("فنون قتالية", "قتال"),
    ("جري", "مشي وجري"), ("مشي", "مشي وجري"), ("هرولة", "مشي وجري"), ("هايكنج", "مشي وجري"),
    ("عجلة", "عجل وتزلج"), ("سكيت", "عجل وتزلج"), ("تزلج", "عجل وتزلج"), ("ركوب", "عجل وتزلج"))
SPORT_ORDER = ["كورة وألعاب", "مية", "قتال", "مشي وجري", "عجل وتزلج", "أنشطة تانية"]


def _list(value):
    return [x.strip() for x in str(value or "").split("،") if x.strip()]


def group_of(row, mode):
    if mode == "sport":
        for word, group in SPORT_RULES:
            if word in row["name"]:
                return group
        return "أنشطة تانية"
    if row["category"] in ("كارديو", "HIIT"):
        return "كارديو وHIIT"
    if row["category"] in ("مرونة", "يوجا"):
        return "مرونة ويوجا"
    return MUSCLE_GROUP.get(row["muscle"], "جسم كامل")


def is_sport(row):
    return row["category"] == "رياضة" or "بره" in row["places"]


def modes_of(row):
    """الأقسام اللي التمرين بيظهر فيها."""
    out = []
    if is_sport(row):
        out.append("sport")
    if row["category"] != "رياضة":
        if "جيم" in row["places"]:
            out.append("gym")
        if "بيت" in row["places"]:
            out.append("home")
    return out or ["sport"]


class Library:
    def __init__(self, path):
        raw = pd.read_csv(Path(path), encoding="utf-8-sig").fillna("")
        self.items = []
        for r in raw.itertuples(index=False):
            row = dict(
                name=r.اسم_التمرين, english=r.الاسم_بالإنجليزي, category=r.الفئة, muscle=r.العضلة_الأساسية,
                helpers=_list(r.العضلات_المساعدة), equipment=r.الأداة, places=_list(r.المكان), level=r.المستوى,
                kind="time" if r.طريقة_القياس == "دقايق" else "reps", met=float(r.MET),
                met_high=float(r.صعوبة_مرتفعة_MET) if r.صعوبة_مرتفعة_MET != "" else float(r.MET),
                secs=float(r.ثواني_للعدّة_الواحدة) if r.ثواني_للعدّة_الواحدة != "" else 3.0,
                weighted=r.يحتاج_وزن == "نعم", goals=_list(r.الهدف), how=r.وصف_قصير, mistakes=r.أخطاء_شائعة,
                easier=r.بديل_أسهل, harder=r.بديل_أصعب)
            row["modes"] = modes_of(row)
            # تمارين الجيم بأسمائها الإنجليزي المتعارف عليها، والباقي بالعربي
            row["display"] = row["english"] if "gym" in row["modes"] and row["english"] else row["name"]
            row["groups"] = {m: group_of(row, m) for m in row["modes"]}
            self.items.append(row)
        self.by_name = {r["name"]: r for r in self.items}
        self.entries = [(i, search.prepare(
            f'{r["name"]} {r["english"]}',
            f'{r["muscle"]} {" ".join(r["helpers"])} {r["equipment"]} {r["category"]}'))
            for i, r in enumerate(self.items)]

    def shown(self, name):
        item = self.by_name.get(name)
        return item["display"] if item else name

    def group_names(self, mode):
        order = SPORT_ORDER if mode == "sport" else GROUP_ORDER
        counts = {}
        for r in self.items:
            if mode in r["modes"]:
                counts[r["groups"][mode]] = counts.get(r["groups"][mode], 0) + 1
        return [dict(name=g, count=counts[g]) for g in order if g in counts]

    def find(self, text="", mode="gym", groups=(), limit=80):
        """mode='all' بيدور في كله."""
        allowed = [(i, e) for i, e in self.entries
                   if mode == "all" or mode in self.items[i]["modes"]]
        if groups:
            allowed = [(i, e) for i, e in allowed
                       if any(self.items[i]["groups"].get(m) in groups
                              for m in ([mode] if mode != "all" else self.items[i]["modes"]))]
        if search.tokens(text):
            order = search.rank(text, allowed, limit=1000)
        else:
            order = [i for i, _ in sorted(allowed, key=lambda p: (self.items[p[0]]["level"] != "مبتدئ",
                                                                  self.items[p[0]]["name"]))]
        return [self.items[i] for i in order[:limit]], len(order)


def duration_minutes(item, intensity="normal", *, minutes=None, sets=None, reps=None, rest=SETS_REST):
    """الوقت الفعلي للتمرين بالدقايق (فيه الراحة بين المجموعات)."""
    if item["kind"] == "time":
        return float(minutes or 0)
    return float(sets or 0) * (float(reps or 0) * item["secs"] + float(rest)) / 60


def kcal_for(item, weight_kg, intensity="normal", **kw):
    """السعرات الصافية فوق الراحة: (MET - 1) × الوزن × الساعات."""
    met = item["met_high"] if intensity == "high" else item["met"]
    return max(met - 1, 0) * weight_kg * duration_minutes(item, intensity, **kw) / 60
