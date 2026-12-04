"""خصائص الموديل (numpy بس، عشان تشتغل على الموبايل)."""
import numpy as np


def window_features(past, age, height, male):
    """past = آخر 28 يوم بأعمدة day, weight, food, burn, steps, minutes."""
    r = dict(age=age, height=height, male=male, weight_now=past.iloc[-7:].weight.mean())
    for n in (7, 14, 28):
        w = past.iloc[-n:]
        m = w.food.notna()
        r[f"balance{n}"] = (w.food[m] - w.burn[m]).mean()
        r[f"food{n}"] = w.food.mean()
        r[f"steps{n}"] = w.steps.mean()
        r[f"minutes{n}"] = w.minutes.mean()
        k = w.weight.notna()
        r[f"slope{n}"] = np.polyfit(w.day[k], w.weight[k], 1)[0]
    return r
