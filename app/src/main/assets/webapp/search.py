"""بحث ذكي في أسماء الأكل بالعربي (والمصري).

بيتحمّل: اختلاف الهمزات والتاء المربوطة والياء (مانجه/مانجا/مانجو)، "ال" وحروف الجر
(بال، وال، لل)، الجمع (لحم/لحوم)، المرادفات (فراخ/دجاج، عيش/خبز، رز/أرز)،
اللي بيكتب جزء من الكلمة (عصي)، وغلطة أو اتنين في الإملاء.
مفيش موديل ولا إنترنت: قواعد وحساب بس، فبيشتغل أوفلاين على الموبايل.
"""
import re

TASHKEEL = re.compile("[ً-ٰٟـ]")
LETTERS = {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه",
           "ک": "ك", "ی": "ي", "ڤ": "ف"}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# حروف بتتنطق قريب من بعض: بنستخدمها في مقارنة أضعف
PHONETIC = str.maketrans("ثصذظضط", "سسززدت")
PREFIXES = ("وبال", "وال", "بال", "كال", "فال", "لل", "ال")
SUFFIXES = ("ات", "ين", "ون")

# كل سطر مجموعة كلمات معناها واحد عند الشخص اللي بيدور على أكل
SYNONYMS = [
    "لحم لحوم", "دجاج فراخ فرخ فروج", "سمك اسماك", "عيش خبز رغيف", "ارز رز",
    "بطاطس بطاط بطاطا", "مكرون معكرون باستا اسباجتي سباجتي", "لبن حليب",
    "عصير عصاير عصائر جوس", "زبادي زباد روب يوجورت يوغورت يوغرت يوجرت جوجورت", "طماطم طماطس",
    "طعمي فلافل", "قهو كوفي", "كولا كوكاكولا", "غازي صودا", "حلويات حلو سكريات",
    "فاكه فواكه", "خضار خضروات خضر", "برجر همبرجر همبورجر هامبورجر برغر",
    "ساندوتش سندوتش ساندويتش سندويتش ساندوش", "بسكويت بسكوت بيسكويت",
    "شوكولات شيكولات شوكلات شوكولا شيكولا", "فراول فريز", "برتقال برتقان", "ليمون لمون",
    "سجق سوسيس", "مانج منج", "شيبس شيبسي تشيبس", "قشط قشد", "جمبري جمبر ربيان",
    "كبد كبده", "بيض بيضه", "شاي تي", "حمص حمّص", "كنافه كنافا", "بقلاوه بقلاوا",
    "مياه ماء ميه", "نشويات كارب", "بروتين بروتينات", "دهون دسم",
    # تمارين
    "بنك بنش bench", "اسكوات سكوات سكوت squat squats", "تراي ترايسبس triceps tricep",
    "باي بايسبس biceps bicep curl", "ضغط بوش بوشاب push", "عقله بولاب pullup pull",
    "ديدلفت ديدليفت deadlift", "ظهر ضهر back", "رجل ارجل رجلين legs leg", "صدر chest",
    "كتف اكتاف shoulder shoulders", "بطن abs كور core", "موخره جلوت glutes glute",
    "سمانه calf calves", "فخذ افخاذ thigh", "كارديو cardio", "ساعد forearm", "كرنش crunch",
    "بلانك plank", "جري ركض running run", "مشي walking walk", "سباحه swim swimming",
    "يوجا yoga", "اطاله ستريتش stretch stretching", "لونجز طعان lunge lunges",
    "ديبس dips متوازي", "كيبل cable", "دامبل dumbbell دمبل", "بار barbell", "مكنه جهاز machine",
]
def norm(text):
    text = TASHKEEL.sub("", str(text)).translate(DIGITS).lower()
    for a, b in LETTERS.items():
        text = text.replace(a, b)
    return re.sub(r"[^\w]+", " ", text).strip()


def stem(word):
    if len(word) >= 3 and word[0] == "و" and word[1:] in GROUPS:
        word = word[1:]
    for prefix in PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= 2:
            word = word[len(prefix):]
            break
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    if len(word) >= 4 and word[-1] in "اويه":
        word = word[:-1]
    return word


GROUPS = {}
for _line in SYNONYMS:
    _words = [norm(w) for w in _line.split()]
    for _w in _words:
        GROUPS.setdefault(_w, set()).update(_words)
        GROUPS.setdefault(stem(_w), set()).update(_words)


STOP = {"عضلات", "عضله", "تمرين", "تمارين", "بتاع", "بتاعه", "علي", "في", "من", "و"}


def tokens(text):
    return [(w, stem(w)) for w in norm(text).split()]


def distance(a, b, limit):
    """مسافة التعديل (بتحسب تبديل حرفين جنب بعض بغلطة واحدة). بترجع limit+1 لو أبعد."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            value = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + cost)
            if prev2 and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                value = min(value, prev2[j - 2] + 1)
            row.append(value)
        if min(row) > limit:
            return limit + 1
        prev2, prev = prev, row
    return prev[-1]


def token_score(q, t):
    """أحسن تطابق بين كلمة مكتوبة (q) وكلمة في الاسم (t). كل واحدة (أصلية، جذع). 0 = مفيش."""
    (qn, qs), (tn, ts) = q, t
    if qn == tn or qs == ts:
        return 1.0
    if ts in GROUPS.get(qs, ()) or tn in GROUPS.get(qn, ()):
        return 0.92
    if len(qs) >= 2 and (ts.startswith(qs) or tn.startswith(qn)):
        return 0.85 if len(qs) >= 3 else 0.7
    if qs.translate(PHONETIC) == ts.translate(PHONETIC) and len(qs) >= 3:
        return 0.8
    if len(qs) >= 3 and len(ts) >= 3 and (qs in ts or ts in qs and len(ts) >= 4):
        return 0.6
    if len(qs) >= 5:
        limit = 1 if len(qs) < 7 else 2
        if distance(qs, ts, limit) <= limit or distance(qs.translate(PHONETIC), ts.translate(PHONETIC), limit) <= limit:
            return 0.55
    return 0.0


def prepare(name, category=""):
    """بيجهز اسم صنف للبحث مرة واحدة."""
    return dict(name=tokens(name), category=tokens(category))


def score(query, entry):
    """(عدد الكلمات اللي اتلاقت، الدرجة) لصنف جهزناه بـ prepare."""
    matched, total = 0, 0.0
    for position, q in enumerate(query):
        best = max((token_score(q, t) for t in entry["name"]), default=0.0)
        best = max(best, 0.5 * max((token_score(q, t) for t in entry["category"]), default=0.0))
        if best:
            matched += 1
            total += best + (0.08 if position == 0 and entry["name"] and
                             token_score(q, entry["name"][0]) >= 0.85 else 0)
    return matched, total / max(len(query), 1) - 0.01 * len(entry["name"])


def rank(text, entries, limit=80):
    """entries: [(مفتاح, prepared)]. بيرجع المفاتيح من الأقرب. الكلمات كلها لازم تتلاقي،
    ولو مفيش ولا صنف بيطابق كله بنعرض بالأصناف اللي اتطابق فيها نص الكلمات على الأقل."""
    query = tokens(text)
    query = [t for t in query if t[0] not in STOP] or query
    if not query:
        return []
    scored = []
    for key, entry in entries:
        matched, value = score(query, entry)
        if matched:
            scored.append((matched, value, key))
    scored.sort(key=lambda s: (-s[0], -s[1], str(s[2])))
    full = [s for s in scored if s[0] == len(query)]
    if full or len(query) == 1:
        chosen = full
    else:
        need = -(-len(query) // 2)
        chosen = full + [s for s in scored if need <= s[0] < len(query)]
    return [key for _, _, key in chosen[:limit]]
