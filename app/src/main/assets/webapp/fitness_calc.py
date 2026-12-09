"""حسابات السعرات والحرق وتوقع الوزن (تقديرات، مش قياسات طبية). للبالغين."""
import pandas as pd

MET = {
    "مشي متوسط": 3.8,
    "جري 8 كم/ساعة": 8.5,
    "عجلة ثابتة": 6.8,
    "حديد عادي": 3.5,
    "حديد عالي": 6.0,
    "نط حبل": 11.0,
    "سباحة متوسطة": 5.8,
    "كورة ودي": 7.0,
}
# تمارين بالعدّة: (MET, ثواني العدّة الواحدة - افتراض)
REP_EXERCISES = {
    "ضغط": (3.8, 3),
    "بطن": (3.8, 3),
    "بيربي": (7.5, 4),
}
KCAL_PER_KG = 7700          # تقريب
ACTIVITY_FACTOR = 1.2       # الحركة العادية
BASE_STEPS = 3000           # افتراض: داخلة في الحركة العادية
MACROS = ["energy_kcal", "protein_g", "fat_g", "carbohydrate_g", "sugar_g", "fiber_g"]


def load_foods(path):
    df = pd.read_csv(path, encoding="utf-8-sig").rename(columns={
        "اسم_الطعام": "name", "السعرات_الحرارية_لكل_100جرام": "energy_kcal",
        "البروتين_جرام": "protein_g", "الدهون_جرام": "fat_g",
        "الكاربوهيدرات_جرام": "carbohydrate_g", "الفئة": "category",
        "السكر_المضاف_جرام": "sugar_g", "الألياف_جرام": "fiber_g"})
    df["unit"] = df.category.map(lambda c: "ml" if c.startswith(("مشروبات", "عصائر")) else "g")
    # أصناف بالواحدة: السعرات في العمود للواحدة مش لكل 100 جم
    df.loc[df["الوحدة"] == "واحدة", "unit"] = "piece"
    df.loc[df["الوحدة"] == "معلقة", "unit"] = "spoon"     # السعرات للمعلقة الصغيرة
    return df


def search_food(df, text):
    return df[df.name.str.contains(text, regex=False)]


def food_nutrition(df, row_id, grams):
    """row_id = رقم الصف. للمشروبات grams = ملّي، وللأصناف بالواحدة = العدد."""
    if grams <= 0:
        raise ValueError("الكمية لازم تكون أكبر من صفر")
    row = df.loc[row_id]
    factor = grams if row.unit in ("piece", "spoon") else grams / 100
    return {c: None if pd.isna(row[c]) else round(float(row[c]) * factor, 1) for c in MACROS}


def bmr(weight, height_cm, age, sex):
    """Mifflin-St Jeor. sex: 'male' أو 'female'."""
    offset = {"male": 5, "female": -161}[sex]
    return 10 * weight + 6.25 * height_cm - 5 * age + offset


def exercise_kcal(name, minutes, weight):
    if minutes < 0:
        raise ValueError("المدة ما تنفعش بالسالب")
    return (MET[name] - 1) * weight * minutes / 60


def reps_kcal(name, reps, weight):
    if reps < 0:
        raise ValueError("العدد ما ينفعش بالسالب")
    met, seconds = REP_EXERCISES[name]
    return (met - 1) * weight * reps * seconds / 3600


def steps_kcal(steps, weight, height_cm):
    """الخطوات = خطوات اليوم من غير المشي/الجري المتسجل كتمرين."""
    extra = max(steps - BASE_STEPS, 0)
    km = extra * (height_cm / 100) * 0.415 / 1000
    return km * weight * 0.5


def daily_burn(user, steps=0, exercises=(), reps=(), extra=0.0):
    """exercises = [(اسم التمرين, الدقايق), ...]  reps = [(اسم التمرين, العدد), ...]"""
    base = bmr(**user) * ACTIVITY_FACTOR
    walk = steps_kcal(steps, user["weight"], user["height_cm"])
    sport = sum(exercise_kcal(n, m, user["weight"]) for n, m in exercises)
    sport += sum(reps_kcal(n, r, user["weight"]) for n, r in reps)
    return base + walk + sport + extra


def predict_weight(weight, days_log, horizon=7):
    """days_log = [(سعرات الأكل, سعرات الحرق), ...] للأيام المتسجلة بالكامل."""
    if not days_log:
        raise ValueError("مفيش أيام متسجلة")
    avg = sum(i - b for i, b in days_log) / len(days_log)
    return weight + avg * horizon / KCAL_PER_KG


if __name__ == "__main__":
    user = {"weight": 80, "height_cm": 175, "age": 25, "sex": "male"}
    burn = daily_burn(user, steps=8000, exercises=[("حديد عادي", 45)])
    print(f"الحرق اليومي: {burn:.0f} سعر")
    next_w = predict_weight(user["weight"], [(2000, burn)] * 7)
    print(f"الوزن المتوقع بعد أسبوع: {next_w:.2f} كجم")

    foods = load_foods("foods.csv")
    found = search_food(foods, "فول مدمس")
    print(found.to_string())
    print(food_nutrition(foods, found.index[0], 250))
