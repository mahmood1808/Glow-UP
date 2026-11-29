"""موديل توقع الوزن: التدريب (على داتا simulated) والاستخدام."""
import json
from pathlib import Path
import numpy as np
import pandas as pd

from fitness_calc import KCAL_PER_KG
from features import window_features

MODEL_PATH = Path(__file__).with_name("model.json")


def equation_change(balance, days=7):
    return balance * days / KCAL_PER_KG


def train(path=MODEL_PATH):
    """التدريب على الكمبيوتر بس (محتاج scikit-learn). المعاملات بتتحفظ JSON."""
    from sklearn.linear_model import RidgeCV
    from sklearn.preprocessing import StandardScaler
    from simulate_train import simulate, make_samples

    s = make_samples(simulate(0))
    cols = [c for c in s.columns if c not in ("uid", "t", "target")]
    scaler = StandardScaler().fit(s[cols])
    ridge = RidgeCV(alphas=np.logspace(-2, 3, 20))
    ridge.fit(scaler.transform(s[cols]), s.target - equation_change(s.balance14))
    path.write_text(json.dumps(dict(
        columns=cols, mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist(),
        coef=ridge.coef_.tolist(), intercept=float(ridge.intercept_))), encoding="utf-8")


def load():
    if not MODEL_PATH.exists():
        train()
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def correction(bundle, x):
    """تصحيح Ridge لتوقع المعادلة."""
    z = (x - np.array(bundle["mean"])) / np.array(bundle["scale"])
    return float(z @ np.array(bundle["coef"]) + bundle["intercept"])


def predict(bundle, history, age, height, male):
    """history: DataFrame صف لكل يوم متتالي (day, weight, food, burn, steps, minutes).
    الناقص NaN. يرجع None لو مفيش بيانات كفاية حتى للمعادلة."""
    last14, last7 = history.iloc[-14:], history.iloc[-7:]
    known = history.weight.dropna()
    fed = last14.dropna(subset=["food"])
    if known.empty or len(fed) < 3:
        return None
    now = last7.weight.mean() if last7.weight.count() else known.iloc[-1]
    balance = (fed.food - fed.burn).mean()
    change, method = equation_change(balance), "المعادلة"
    past = history.iloc[-28:]
    enough = (len(past) == 28 and last7.weight.count() >= 4 and last7.food.count() >= 4
              and past.steps.count() >= 14 and past.weight.count() >= 14
              and 18 <= age <= 50)
    if enough:
        past = past.copy()
        if "net_steps" in past:       # خطوات من غير اللي اتحسبت كتمرين
            past["steps"] = past.net_steps
        past["steps"] = past.steps.fillna(past.steps.mean())
        feats = window_features(past, age, height, male)
        x = pd.DataFrame([feats])[bundle["columns"]]
        if not x.isna().any().any():
            change = equation_change(feats["balance14"]) + correction(bundle, x.to_numpy(float)[0])
            method = "موديل ML (Ridge)"
    month = change * 30 / 7
    return {"now": float(now), "week": float(now + change), "week_change": float(change),
            "month": float(now + month), "month_change": float(month), "method": method,
            "balance": float(balance), "fast": bool(-change > 0.01 * now)}


if __name__ == "__main__":
    train()
    print("اتحفظ الموديل في", MODEL_PATH)
