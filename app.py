"""TengImkonAI — server. Faqat Python standart kutubxonasi (3.10+), pip shart emas.

    python app.py                  serverni ishga tushirish
    python app.py admin EMAIL      moderator yaratish yoki parolini yangilash
    python app.py reset EMAIL      foydalanuvchi parolini yangilash
    python app.py demo             namunaviy vakansiyalarni qo'shish (ixtiyoriy)
    python app.py huquq            lex.uz hujjatlarining matnini yuklab olish
"""
import base64, getpass, hashlib, hmac, io, json, os, re, secrets, sqlite3, sys, threading, time, wave
import urllib.error, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from collections import OrderedDict, defaultdict, deque
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent


def load_env():
    f = ROOT / "config.env"
    if f.exists():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()
env = os.environ.get
HOST, PORT = env("HOST", "0.0.0.0"), int(env("PORT", "8000"))
GEMINI_KEY, GEMINI_MODEL = env("GEMINI_API_KEY", ""), env("GEMINI_MODEL", "gemini-3.8-flash")
TTS_URL, TTS_API = env("TTS_URL", "http://127.0.0.1:8001").rstrip("/"), env("TTS_API", "navoiy")
SECURE_COOKIE = env("SECURE_COOKIE", "0") == "1"
DB = Path(env("DB_PATH", str(ROOT / "data" / "karyera.db")))

CATS = {"v": "Ko‘zi ojiz / zaif ko‘ruvchi", "h": "Kar / zaif eshituvchi", "m": "Tayanch-harakat tizimi cheklangan"}
FIELDS = {"it": "Kompyuter va IT", "law": "Huquq", "phil": "Filologiya / Matn terish", "craft": "Hunarmandchilik",
          "econ": "Iqtisodiyot / Buxgalteriya", "other": "Boshqa"}
FMTS = {"r": "Masofaviy", "o": "Ofisda", "f": "Moslashuvchan grafik"}
ACCESS = {"ramp": "Zinasiz kirish yoki pandus", "lift": "Lift", "wc": "Moslashtirilgan hojatxona", "reader": "Ekran o‘quvchiga mos dasturlar",
          "sign": "Surdo-tarjimon", "text": "Yozma muloqot", "transport": "Transport yordami"}

# Inklyuziv ish joyi indeksi: 5 yo‘nalish × 4 mezon × 5 ball = 100.
# Bu o‘zini baholash ko‘rsatkichi; moderator tekshirmaguncha sertifikat hisoblanmaydi.
INDEX_CRITERIA = {
    "physical": [
        ("step_free", "Binoga zinasiz kirish yoki pandus"),
        ("lift", "Qavatlar orasida lift yoki teng kirish imkoniyati"),
        ("restroom", "Moslashtirilgan hojatxona"),
        ("transport", "Transport yoki avtoturargohdan qulay foydalanish"),
    ],
    "digital": [
        ("keyboard", "Sayt va ish tizimlari klaviatura bilan boshqariladi"),
        ("screen_reader", "Sayt va hujjatlar ekran o‘quvchi bilan ishlaydi"),
        ("contrast", "Shrift va kontrastni moslashtirish mumkin"),
        ("accessible_docs", "Hujjatlar tahrirlanadigan, qulay formatda"),
    ],
    "communication": [
        ("written", "Yozma muloqot kanali mavjud"),
        ("captions", "Video va uchrashuvlarda subtitr yoki matnli izoh"),
        ("sign_support", "Zarur bo‘lsa surdo-tarjimon xizmati"),
        ("alternative_channel", "Telefon bilan cheklanmagan aloqa usuli"),
    ],
    "recruitment": [
        ("accessible_vacancies", "Vakansiya e’lonlari sodda va qulay formatda"),
        ("skill_assessment", "Baholash ko‘nikmaga asoslanadi"),
        ("flexible_interview", "Suhbatning muqobil formatlari taklif etiladi"),
        ("accommodation_request", "Moslashtirishni so‘rash tartibi ochiq"),
    ],
    "workplace": [
        ("remote_hybrid", "Masofaviy yoki gibrid ish imkoniyati"),
        ("flexible_hours", "Moslashuvchan ish vaqti"),
        ("assistive_tech", "Yordamchi texnologiyalar taqdim etiladi"),
        ("onboarding", "Moslashtirilgan onboarding yoki mentorlik"),
    ],
}
INDEX_KEYS = {key for group in INDEX_CRITERIA.values() for key, _ in group}


def index_score(answers):
    return 5 * sum(answers.get(key) is True for key in INDEX_KEYS)


VALIDATION_OUTCOMES = {"ready": "Suhbatga taklif qilishga tayyor", "declined": "Taklif qilishga tayyor emas", "followup": "Qo‘shimcha ma’lumot kerak"}
VALIDATION_REASONS = {
    "no_position": "Hozir bo‘sh ish o‘rni yo‘q",
    "skills": "Ko‘nikmalar mos kelmadi",
    "cv": "CVni yaxshilash kerak",
    "accessibility": "Moslashtirish imkoniyati yetarli emas",
    "process": "Ichki jarayon yoki muddat",
    "other": "Boshqa sabab",
}


def validation_summary(rows):
    rows = [dict(r) for r in rows]
    ready = sum(r["outcome"] == "ready" for r in rows)
    declined = sum(r["outcome"] == "declined" for r in rows)
    followup = sum(r["outcome"] == "followup" for r in rows)
    cv_codes = {code for r in rows for code in str(r["cv_codes"]).split(",") if code in ("A", "B")}
    reasons = {}
    for r in rows:
        if r["outcome"] == "declined" and r["reason"]:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    count = len(rows)
    complete = 3 <= count <= 5 and cv_codes == {"A", "B"}
    return {
        "contacts": count, "ready": ready, "declined": declined, "followup": followup,
        "cv_a_shown": "A" in cv_codes, "cv_b_shown": "B" in cv_codes,
        "criteria_complete": complete, "confirmed": ready >= 2,
        "decision": "confirmed" if ready >= 2 else ("not_confirmed" if complete else "incomplete"),
        "reasons": reasons,
    }


def has_contact_details(value):
    if "@" in value:
        return True
    digits = re.sub(r"\\D", "", value)
    return len(digits) >= 9


APP_STATUS = ("new", "review", "interview", "accepted", "rejected")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, pw TEXT NOT NULL,
 name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN('seeker','employer','admin')), org TEXT DEFAULT '',
 cv TEXT DEFAULT '', cv_data TEXT NOT NULL DEFAULT '{}', cv_photo TEXT NOT NULL DEFAULT '',
 cv_visible INTEGER NOT NULL DEFAULT 0, share_needs INTEGER NOT NULL DEFAULT 0, share_photo INTEGER NOT NULL DEFAULT 0,
 verified INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS vacancies(id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 title TEXT NOT NULL, org TEXT NOT NULL, city TEXT NOT NULL, salary TEXT NOT NULL, field TEXT NOT NULL, fmts TEXT NOT NULL,
 cats TEXT NOT NULL, descr TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', demo INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, vacancy INTEGER NOT NULL REFERENCES vacancies(id) ON DELETE CASCADE,
 seeker INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, note TEXT NOT NULL, cv TEXT NOT NULL,
 cv_data TEXT NOT NULL DEFAULT '{}', cv_photo TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL DEFAULT 'new', created INTEGER NOT NULL, UNIQUE(vacancy,seeker));
CREATE TABLE IF NOT EXISTS news(id INTEGER PRIMARY KEY, link TEXT UNIQUE NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
 source TEXT NOT NULL, relevant INTEGER NOT NULL, published INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, url TEXT UNIQUE NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
 body TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saved(user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 vacancy INTEGER NOT NULL REFERENCES vacancies(id) ON DELETE CASCADE, PRIMARY KEY(user_id,vacancy));
CREATE TABLE IF NOT EXISTS employer_accessibility(
 employer INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 answers TEXT NOT NULL DEFAULT '{}', notes TEXT NOT NULL DEFAULT '',
 score INTEGER NOT NULL DEFAULT 0, verified INTEGER NOT NULL DEFAULT 0,
 verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS candidate_invites(
 id INTEGER PRIMARY KEY, employer INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 seeker INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 vacancy INTEGER NOT NULL REFERENCES vacancies(id) ON DELETE CASCADE,
 message TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending'
 CHECK(status IN('pending','accepted','declined')),
 created INTEGER NOT NULL, updated INTEGER NOT NULL,
 UNIQUE(employer,seeker,vacancy));
CREATE TABLE IF NOT EXISTS validation_records(
 id INTEGER PRIMARY KEY, label TEXT NOT NULL UNIQUE,
 role TEXT NOT NULL CHECK(role IN('hr','employer')),
 cv_codes TEXT NOT NULL, outcome TEXT NOT NULL CHECK(outcome IN('ready','declined','followup')),
 reason TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
"""


# DATABASE_URL berilsa (masalan Neon) PostgreSQL, aks holda kompyuterdagi SQLite ishlatiladi.
# Neon "psql '...'" ko'rinishida ham beradi, shuning uchun manzilning o'zi ajratib olinadi.
DB_URL = env("DATABASE_URL", "").strip()
DUPLICATE = (sqlite3.IntegrityError,)
if DB_URL:
    found = re.search(r"postgres(?:ql)?://[^\s'\"]+", DB_URL)
    if not found:
        sys.exit("DATABASE_URL noto‘g‘ri: postgresql://... ko‘rinishida bo‘lishi kerak")
    DB_URL = found.group(0)
    try:
        import psycopg
    except ImportError:
        sys.exit("PostgreSQL kutubxonasi yo‘q: pip install -r requirements.txt")
    DUPLICATE += (psycopg.IntegrityError,)


class Row(dict):
    """sqlite3.Row kabi: ustun nomi yoki tartib raqami bilan o'qiladi."""

    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


def row_factory(cursor):
    names = [col.name for col in cursor.description or ()]
    return lambda values: Row(zip(names, values))


class Postgres:
    """Kod SQLite uslubida yozilgan so'rovlarni PostgreSQL uchun moslaydi."""

    def __init__(self):
        self.conn = psycopg.connect(DB_URL, row_factory=row_factory, prepare_threshold=None, connect_timeout=15)

    def execute(self, sql, args=()):
        if sql.startswith("INSERT OR IGNORE"):
            sql = sql.replace("INSERT OR IGNORE", "INSERT", 1) + " ON CONFLICT DO NOTHING"
        sql = sql.replace("instr(", "strpos(").replace("?", "%s")
        args = [int(a) if isinstance(a, bool) else a for a in args]
        try:
            return self.conn.execute(sql, args or None)
        except psycopg.DataError as e:
            raise ValueError(str(e))

    def commit(self):
        self.conn.commit()

    def close(self):
        self.conn.close()


def db():
    if DB_URL:
        return Postgres()
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init_db():
    added = (("users", "profile"), ("vacancies", "access"), ("users", "cv_visible"),
             ("users", "share_needs"), ("users", "verified"), ("users", "cv_data"),
             ("users", "cv_photo"), ("users", "share_photo"),
             ("applications", "cv_data"), ("applications", "cv_photo"))  # eski bazani yangilash
    if DB_URL:
        c = db()
        schema = SCHEMA.replace("id INTEGER PRIMARY KEY", "id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY")
        for statement in filter(str.strip, schema.split(";")):
            c.execute(statement)
        for table, column in added:
            if column in ("cv_visible", "share_needs", "verified", "share_photo"):
                coldef = "INTEGER NOT NULL DEFAULT 0"
            else:
                coldef = "TEXT NOT NULL DEFAULT '{}'" if column == "cv_data" else "TEXT NOT NULL DEFAULT ''"
            c.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {coldef}")
    else:
        DB.parent.mkdir(parents=True, exist_ok=True)
        c = db()
        c.executescript(SCHEMA)
        for table, column in added:
            if column not in [r[1] for r in c.execute(f"PRAGMA table_info({table})")]:
                if column in ("cv_visible", "share_needs", "verified", "share_photo"):
                    coldef = "INTEGER NOT NULL DEFAULT 0"
                else:
                    coldef = "TEXT NOT NULL DEFAULT '{}'" if column == "cv_data" else "TEXT NOT NULL DEFAULT ''"
                c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {coldef}")
    if not c.execute("SELECT 1 FROM meta WHERE key='docs_seeded'").fetchone():
        for url, title, summary in SEED_DOCS:
            c.execute("INSERT OR IGNORE INTO docs(url,title,summary,created) VALUES(?,?,?,?)", (url, title, summary, int(time.time())))
        c.execute("INSERT INTO meta VALUES('docs_seeded','1')")
    c.commit()
    c.close()


class Err(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def check_pw(pw, stored):
    salt = base64.b64decode(stored.split("$")[0])
    return hmac.compare_digest(hash_pw(pw, salt), stored)


DUMMY_HASH = hash_pw(secrets.token_hex(8))
HITS, LOCK = defaultdict(deque), threading.Lock()


def limit(key, n, seconds):
    now = time.time()
    with LOCK:
        q = HITS[key]
        while q and q[0] < now - seconds:
            q.popleft()
        if len(q) >= n:
            raise Err("So‘rovlar juda ko‘p. Birozdan keyin urinib ko‘ring.", 429)
        q.append(now)


def text(d, key, label, max_len=200, required=True):
    v = d.get(key, "")
    if not isinstance(v, str):
        raise Err(f"{label}: noto‘g‘ri qiymat")
    v = v.strip()
    if required and not v:
        raise Err(f"{label} kiritilmagan")
    if len(v) > max_len:
        raise Err(f"{label} juda uzun (ko‘pi bilan {max_len} belgi)")
    return v


def choice(d, key, options, label):
    v = d.get(key)
    if not isinstance(v, str) or v not in options:
        raise Err(f"{label} tanlanmagan")
    return v




EDUCATION_LEVELS = {
    "secondary": "Umumiy o‘rta ta’lim",
    "vocational": "Professional / o‘rta maxsus ta’lim",
    "bachelor": "Bakalavr",
    "master": "Magistr",
    "phd": "PhD / doktorantura",
    "other": "Boshqa"
}
DIPLOMA_STATUSES = {"yes": "Diplom bor", "in_progress": "Hozir o‘qiyapman", "no": "Diplom yo‘q"}
EXPERIENCE_LEVELS = {
    "none": "Tajriba yo‘q",
    "lt1": "1 yildan kam",
    "1_3": "1–3 yil",
    "3_5": "3–5 yil",
    "5_10": "5–10 yil",
    "10plus": "10 yildan ortiq"
}


def decode_cv_data(raw):
    try:
        value = json.loads(raw or "{}") if isinstance(raw, str) else raw
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def clean_cv_data(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise Err("Rezyume ma’lumotlari noto‘g‘ri")
    limits = {
        "full_name": ("Ism-familiya", 100), "email": ("Email", 150),
        "phone": ("Telefon", 30), "city": ("Shahar yoki tuman", 80),
        "position": ("Maqsadli lavozim", 120), "edu": ("Ta’lim muassasasi", 150),
        "specialty": ("Mutaxassislik", 120), "graduation_year": ("Bitirgan yil", 4),
        "experience_role": ("Lavozim", 120), "experience_company": ("Tashkilot", 120),
        "experience_details": ("Tajriba tafsilotlari", 1200), "skills": ("Ko‘nikmalar", 1500),
        "languages": ("Tillar", 500), "certificates": ("Sertifikatlar", 600),
        "portfolio": ("Portfolio havolasi", 250)
    }
    result = {key: text(raw, key, label, maximum, False)
              for key, (label, maximum) in limits.items()}
    for key, allowed, label in (
        ("education_level", EDUCATION_LEVELS, "Ta’lim darajasi"),
        ("diploma_status", DIPLOMA_STATUSES, "Diplom holati"),
        ("experience_years", EXPERIENCE_LEVELS, "Ish tajribasi"),
        ("field", FIELDS, "Yo‘nalish"),
        ("fmt", FMTS, "Ish formati")
    ):
        value = raw.get(key, "")
        if value is None:
            value = ""
        if not isinstance(value, str) or (value and value not in allowed):
            raise Err(f"{label} tanlovi noto‘g‘ri")
        result[key] = value
    year = result["graduation_year"]
    if year and (not re.fullmatch(r"(?:19|20|21)\d{2}", year) or int(year) > 2100):
        raise Err("Bitirgan yilni to‘g‘ri kiriting")
    email = result["email"]
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise Err("Rezyumedagi email noto‘g‘ri")
    portfolio = result["portfolio"]
    if portfolio:
        parsed = urlparse(portfolio)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise Err("Portfolio havolasi http:// yoki https:// bilan boshlansin")
    return result


def clean_cv_photo(value):
    if value in ("", None):
        return ""
    if not isinstance(value, str) or len(value) > 480_000:
        raise Err("Rasm hajmi katta. Iltimos, kichikroq rasm tanlang")
    match = re.fullmatch(r"data:image/jpeg;base64,([A-Za-z0-9+/]+={0,2})", value)
    if not match:
        raise Err("Rasm JPG formatida bo‘lishi kerak")
    try:
        raw = base64.b64decode(match.group(1), validate=True)
    except (ValueError, base64.binascii.Error):
        raise Err("Rasm fayli buzilgan")
    if len(raw) > 350_000 or not raw.startswith(b"\xff\xd8") or not raw.endswith(b"\xff\xd9"):
        raise Err("Rasm fayli noto‘g‘ri yoki hajmi katta")
    return value


def load_cv_data(user_row):
    return decode_cv_data(user_row["cv_data"] if user_row and "cv_data" in user_row.keys() else "{}")


def flags(d, key, options, label):
    v = d.get(key)
    if not isinstance(v, str) or not v or set(v) - set(options):
        raise Err(f"{label}: kamida bittasini tanlang")
    return "".join(k for k in options if k in v)


def access_list(d, key):
    v = d.get(key, [])
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, list):
        raise Err("Qulaylik belgilari noto‘g‘ri")
    return [k for k in ACCESS if k in v]


def match(profile, v):
    """Moslik faqat ko‘nikma, ish formati va qulayliklarga qaraydi; toifa ballni pasaytirmaydi."""
    score, maximum, why = 0, 0, []
    maximum += 35
    if profile["field"] == v["field"]:
        score += 35; why.append("yo‘nalish mos")
    else:
        why.append("yo‘nalish boshqa")
    maximum += 20
    if profile["fmt"] in v["fmts"]:
        score += 20; why.append("ish formati mos")
    else:
        why.append("ish formati mos emas")
    skills = profile.get("skills", "").strip()
    if skills:
        maximum += 25
        body = (v["title"] + " " + v["descr"]).casefold()
        hits = [w for w in set(re.findall(r"\w{3,}", skills.casefold())) if w[:5] in body]
        if hits:
            score += min(25, 5 * len(hits)); why.append("ko‘nikma: " + ", ".join(sorted(hits)[:4]))
        else:
            why.append("ko‘nikmalar e’lon matnida topilmadi")
    needs = profile.get("access", [])
    have = set(v.get("access", "").split(","))
    maximum += 20
    missing = [ACCESS[k] for k in needs if k not in have]
    score += 20 if not needs else round(20 * (len(needs) - len(missing)) / len(needs))
    if missing:
        why.append("ko‘rsatilmagan qulaylik: " + ", ".join(missing))
    elif needs:
        why.append("kerakli qulayliklar ko‘rsatilgan")
    return round(100 * score / maximum) if maximum else 0, why


def load_profile(u):
    try:
        return json.loads(u["profile"]) if u and u["role"] == "seeker" and u["profile"] else None
    except ValueError:
        return None


# ---------------- Gemini ----------------
def gemini(prompt, model=GEMINI_MODEL):
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                         "generationConfig": {"responseMimeType": "application/json"}}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.load(r)
    return json.loads("".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"]))


def gemini_retry(prompt):
    for model in dict.fromkeys((GEMINI_MODEL, "gemini-3.1-flash-lite")):
        try:
            return gemini(prompt, model)
        except (urllib.error.URLError, TimeoutError) as e:
            code = getattr(e, "code", None)
            if (code and code not in (429, 500, 503)) or model == "gemini-3.1-flash-lite":
                raise
            print("Gemini javob bermadi, zaxira model sinalmoqda:", code or type(e).__name__)


def ai(prompt, valid, fallback):
    """Gemini ishlamasa, qoidaga asoslangan javob qaytadi va bu foydalanuvchiga aytiladi."""
    if GEMINI_KEY:
        try:
            r = gemini_retry(prompt)
            if valid(r):
                return {**r, "source": "Gemini"}
            print("Gemini: javob formati noto‘g‘ri")
        except urllib.error.HTTPError as e:
            print("Gemini xatosi:", e.code, e.read()[:300])
        except Exception as e:
            print("Gemini xatosi:", type(e).__name__, e)
    return {**fallback(), "source": "Zaxira tizim (AI ulanmagan)"}


def is_text(x):
    return isinstance(x, str) and bool(x.strip())


def text_list(x):
    return isinstance(x, list) and bool(x) and all(is_text(i) for i in x)


TOOLS = {
    "v": ["NVDA — Windows uchun bepul ekran o‘quvchi", "TalkBack yoki VoiceOver — telefonda ekran o‘quvchi", "Windows Magnifier — ekranni kattalashtirish"],
    "h": ["Live Transcribe — Android’da nutqni matnga aylantirish", "Windows Live Captions — avtomatik subtitr (tillar cheklangan)", "Sound Notifications — tovushlarni vizual bildirishnomaga aylantirish"],
    "m": ["Windows Voice Access — ovoz bilan boshqarish (asosan ingliz tilida)", "Ekran klaviaturasi va Sticky Keys", "Google Docs ovozli terish"],
}


def career(d):
    cat = d.get("cat", "")
    if cat is None:
        cat = ""
    if not isinstance(cat, str) or cat not in CATS and cat != "":
        raise Err("Moslashtirish ehtiyoji noto‘g‘ri")
    field = choice(d, "field", FIELDS, "Yo‘nalish")
    fmt = choice(d, "fmt", FMTS, "Ish formati")
    cv_data = clean_cv_data(d)
    skills, city, edu = cv_data["skills"], cv_data["city"], cv_data["edu"]
    education = EDUCATION_LEVELS.get(cv_data["education_level"], "ko‘rsatilmagan")
    diploma = DIPLOMA_STATUSES.get(cv_data["diploma_status"], "ko‘rsatilmagan")
    experience = EXPERIENCE_LEVELS.get(cv_data["experience_years"], "ko‘rsatilmagan")
    c = db()
    rows = [dict(r) for r in c.execute("SELECT id,title,org,salary,field,fmts,cats,descr,access FROM vacancies WHERE status='approved' ORDER BY id DESC LIMIT 300")]
    c.close()
    words = {w for w in re.findall(r"\w{3,}", skills.lower())}

    def score(v):
        body = (v["title"] + " " + v["descr"]).lower()
        return 5 * (v["field"] == field) + 2 * (fmt in v["fmts"]) + sum(w[:5] in body for w in words)

    suitable = sorted((v for v in rows if v["field"] == field or score(v) > 2), key=score, reverse=True)
    prof = {"cat": cat, "field": field, "fmt": fmt, "skills": skills, "access": []}
    matches = [{"id": v["id"], "title": v["title"], "org": v["org"], "salary": v["salary"],
                "score": match(prof, v)[0], "why": "; ".join(match(prof, v)[1]) + "."} for v in suitable[:3]]
    show = d.get("showCat") is True

    def fallback():
        base = {"it": ["Veb-saytlar testlovchisi", "Ma’lumotlar operatori", "Texnik yordam chati mutaxassisi"],
                "law": ["Huquqiy maslahat yordamchisi", "Hujjatlar bo‘yicha mutaxassis", "Kadrlar hujjatlari mutaxassisi"],
                "phil": ["Muharrir va korrektor", "Matn terish operatori", "Kontent yozuvchi"],
                "craft": ["Buyurtma asosida ishlovchi hunarmand", "To‘garak o‘qituvchisi", "Internet orqali sotuvchi hunarmand"],
                "econ": ["Buxgalter yordamchisi", "Ma’lumotlar tahlilchisi", "Elektron hisobotlar operatori"],
                "other": ["Ma’lumotlar operatori", "Onlayn yordamchi", "Kontent moderatori"]}[field]
        sk = [item.strip() for item in re.split(r"[,;\n]+", skills) if item.strip()]
        focus = f"{FIELDS[field]} yo‘nalishida {FMTS[fmt].lower()} ishga qiziqaman."
        if sk:
            focus += " Asosiy ko‘nikmalarim: " + ", ".join(sk[:8]) + "."
        if cv_data["experience_years"] == "none":
            focus += " Ish tajribam hozircha yo‘q, o‘rganish va amaliy rivojlanishga tayyorman."
        elif cv_data["experience_years"]:
            focus += f" Ish tajribam: {experience.lower()}."
        if show and cat:
            focus += " Ish joyida moslashtirish imkoniyatlari muhim."
        return {"careers": [{"title": title, "why": "Yo‘nalishingiz va ko‘nikmalaringizga mos. Vazifalarni moslashtirish imkoniyatini ish beruvchi bilan kelishing."} for title in base], "cv": focus}

    r = ai(f"""Sen inklyuziv karyera maslahatchisisan. Faqat o‘zbek tilida, lotin alifbosida javob ber.
Nomzod profili: yo‘nalish={FIELDS[field]}; ish formati={FMTS[fmt]}; shahar={city};
ta’lim darajasi={education}; ta’lim muassasasi={edu}; mutaxassislik={cv_data["specialty"]};
diplom holati={diploma}; bitirgan yil={cv_data["graduation_year"]};
ish tajribasi={experience}; lavozim={cv_data["experience_role"]};
tashkilot={cv_data["experience_company"]}; tajriba tafsilotlari={cv_data["experience_details"]};
ko‘nikmalar={skills}; tillar={cv_data["languages"]}; sertifikatlar={cv_data["certificates"]}.
Ushbu ma’lumotlardan foydalanib 3 ta mos kasb va har biri nega mosligini yoz.
"cv" maydonida rasmiy rezyume uchun 3–5 gapdan iborat qisqa "Kasbiy profil" yoz; boshqa bo‘limlarni takrorlama.
Diplom, ish tajribasi, yutuq yoki raqamlarni o‘ylab topma; ma’lumot yo‘q bo‘lsa da’vo qilma.
Ism, email, telefon va rasm AI tahliliga berilmaydi. {'' if show else "Nogironlik yoki moslashtirish ehtiyojini rezyumeda tilga olma."}
Faqat JSON: {{"careers":[{{"title":"","why":""}}],"cv":""}}""",
           lambda result: isinstance(result, dict) and is_text(result.get("cv")) and isinstance(result.get("careers"), list) and result["careers"]
           and all(isinstance(item, dict) and is_text(item.get("title")) and is_text(item.get("why")) for item in result["careers"]),
           fallback)
    universal_tools = ["NVDA / TalkBack / VoiceOver — ekran o‘quvchi", "Subtitr va nutqni matnga aylantirish vositalari",
                       "Klaviatura, shrift va kontrast sozlamalari"]
    return {"careers": r["careers"][:3], "cv": r["cv"], "source": r["source"], "matches": matches,
            "tools": TOOLS.get(cat, universal_tools)}


def employer_advice(d):
    vac = text(d, "title", "Vakansiya nomi", 120)

    def fallback():
        return {"who": "Mos toifa vazifalar tarkibiga bog‘liq. Vazifalarning ko‘rish, eshitish va harakat talab qiladigan qismlarini ajratib, nomzod bilan birga baholang.",
                "steps": ["Nomzoddan qanday moslashtirish kerakligini so‘rang.", "Ish joyiga kirish va ish stoli qulayligini tekshiring.", "Yozma va og‘zaki ko‘rsatma kanallarini ta’minlab, murabbiy biriktiring."]}

    return ai(f"""O'zbek tilida (lotin) javob ber. Vakansiya: "{vac}". Qaysi nogironlik toifasidagi mutaxassis bu ishni samarali bajara olishini va ish joyini moslashtirishning 3 ta aniq qadamini yoz. Soliq va subsidiya haqida yozma.
Faqat JSON: {{"who":"","steps":["","",""]}}""",
              lambda r: isinstance(r, dict) and is_text(r.get("who")) and text_list(r.get("steps")), fallback)


def interview(d):
    q, a = text(d, "question", "Savol", 300), text(d, "answer", "Javob", 2000)

    def fallback():
        n = len(a.split())
        return {"tips": ["Javob qisqa. 3–5 gap bilan to‘ldiring." if n < 15 else "Javob juda uzun. Asosiy fikrni qisqartiring." if n > 120 else "Javob uzunligi yaxshi.",
                         "Aniq misol keltiring: loyiha, amaliyot yoki natija.", "Ish beruvchiga qanday foyda keltirishingiz bilan yakunlang."]}

    return ai(f"""Ish suhbati murabbiyisan. O'zbek tilida 3 ta qisqa, xushmuomala, aniq maslahat ber. Savol: {q}\nJavob: {a}
Faqat JSON: {{"tips":["","",""]}}""", lambda r: isinstance(r, dict) and text_list(r.get("tips")), fallback)


# ---------------- Ovoz (Navoiy TTS) ----------------
TTS_CACHE = OrderedDict()  # faqat xotirada: shaxsiy matnlar diskka yozilmaydi


def tts(sentence):
    key = hashlib.sha256(sentence.encode()).hexdigest()
    with LOCK:
        if key in TTS_CACHE:
            TTS_CACHE.move_to_end(key)
            return TTS_CACHE[key]
    headers = {"Content-Type": "application/json"}
    if TTS_API == "ovozli":  # OVOZLI TA'LIM AI — Navoiy serveri
        url = TTS_URL + "/v1/tts"
        body = {"text": sentence[:350], "language": "uz", "emotion": env("VOICE_EMOTION", "calm"), "speed": float(env("VOICE_SPEED", "1.0"))}
        if env("TTS_API_KEY"):
            headers["x-api-key"] = env("TTS_API_KEY")
    elif TTS_API == "openai":
        url, body = TTS_URL + "/v1/audio/speech", {"model": env("TTS_MODEL", "navoiy"), "voice": env("TTS_VOICE", "default"), "input": sentence, "response_format": "pcm"}
    else:
        url, body = TTS_URL + "/synthesize", {"text": sentence}
        if TTS_API == "navoiy":
            token = env("TTS_API_KEY")
            if not token:
                raise Err("Navoiy TTS uchun TTS_API_KEY sozlanmagan", 503)
            headers["Authorization"] = f"Bearer {token}"
    try:
        req = urllib.request.Request(url, json.dumps(body).encode(), headers)
        with urllib.request.urlopen(req, timeout=120) as r:
            ctype, audio = r.headers.get("Content-Type", ""), r.read()
        if TTS_API == "ovozli" and not audio.startswith(b"RIFF"):
            raise ValueError(f"WAV kutilgan edi, kelgani: {ctype} {audio[:80]!r}")
    except urllib.error.HTTPError as e:
        print("TTS xatosi:", e.code, e.read()[:200])
        raise Err("Navoiy ovoz serveri so‘rovni rad etdi", 503)
    except Exception as e:
        print("TTS xatosi:", e)
        raise Err("Navoiy ovoz serveri javob bermadi", 503)
    if not audio.startswith(b"RIFF"):  # xom PCM (24 kHz, 16 bit, mono)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000), w.writeframes(audio)
        audio = buf.getvalue()
    with LOCK:
        TTS_CACHE[key] = audio
        while len(TTS_CACHE) > 200:
            TTS_CACHE.popitem(last=False)
    return audio


def tts_alive():
    try:
        urllib.request.urlopen(TTS_URL + "/health", timeout=1.5).close()
        return True
    except Exception:
        return False


# ---------------- Huquqiy hujjatlar ----------------
SEED_DOCS = [
    ("https://lex.uz/docs/-5049511", "Nogironligi bo‘lgan shaxslarning huquqlari to‘g‘risidagi Qonun (O‘RQ-641, 15.10.2020)",
     "Qisqacha mazmun (rasmiy matn emas).\n6-modda: nogironlik belgisiga ko‘ra kamsitish taqiqlanadi.\n7-modda: ish, ta’lim, sog‘liqni saqlash va axborotdan teng foydalanish imkoniyati.\n9-modda: obyektlar va xizmatlar qulay bo‘lishi kerak.\n11-modda: davlat siyosati, jumladan inklyuziv ta’lim.\n42–43-moddalar mehnat huquqi va bandlikka bag‘ishlangan, ularni to‘liq matndan o‘qing."),
    ("https://lex.uz/uz/docs/-5501227", "BMTning Nogironlar huquqlari to‘g‘risidagi konvensiyasi",
     "Qisqacha mazmun (rasmiy matn emas). O‘zbekiston uni 2021-yil 7-iyundagi O‘RQ-695-son Qonun bilan ratifikatsiya qilgan.\n3-modda: qadr-qimmat, mustaqillik, kamsitmaslik, teng imkoniyat.\n5-modda: tenglik va oqilona moslashtirish.\n9-modda: binolar, transport, axborot va xizmatlarning qulayligi.\n27-modda mehnat va bandlikka bag‘ishlangan, uni to‘liq matndan o‘qing."),
    ("https://huquqplus.uz/materials/mehnat/1832", "Mehnat munosabatlarida huquqlar va imtiyozlar (Huquq Plus sharhi)",
     "Huquq Plus sharhi asosidagi qisqacha mazmun (Mehnat kodeksining rasmiy matni emas).\n425-modda: nogironligi sababli ishga olmaslik yoki ish beruvchi tashabbusi bilan bo‘shatish mumkin emas, tibbiy-ijtimoiy ekspert komissiyasi xulosasi bo‘yicha istisno bor.\n427-modda: I va II guruh uchun haftalik ish vaqti 36 soatdan oshmaydi. Tungi va qo‘shimcha ish, xizmat safari rozilik bilan.\n143-modda: yengilroq ishga rozilik bilan o‘tkazish.\n167-modda: qisqartirishda malaka va unumdorlik teng bo‘lsa, afzallik."),
    ("https://lex.uz/ru/docs/7518498", "Nogironligi bo‘lgan shaxslar bandligi bo‘yicha Prezident Farmoni (PF-85, 08.05.2025), ruscha matn",
     "Qisqacha mazmun (rasmiy matn emas).\nI va II guruh xodimga eng kam ish haqidan kam bo‘lmagan maosh to‘laydigan nodavlat yuridik shaxs ijtimoiy soliqni 1 foiz hisoblaydi. Yakka tartibdagi tadbirkor bu xodimlar uchun ijtimoiy soliq to‘lamaydi.\nIsh sharoiti yaratgan tadbirkorlarga shartlar bajarilganda subsidiya nazarda tutilgan."),
]


class PageText(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "select", "button", "noscript", "title"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4"}
    VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "area", "base", "col", "embed", "track", "param"}

    def __init__(self):
        super().__init__()
        self.all, self.main, self.skip, self.depth = [], [], 0, 0

    def add(self, s):
        self.all.append(s)
        if self.depth:
            self.main.append(s)

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if self.depth and tag not in self.VOID:
            self.depth += 1
        elif dict(attrs).get("id") == "divCont":
            self.depth = 1
        if tag in self.BLOCK:
            self.add("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if self.depth and tag not in self.VOID:
            self.depth -= 1
        if tag in self.BLOCK:
            self.add("\n")

    def handle_data(self, data):
        if not self.skip:
            self.add(data)


def https_get(url, hosts, max_bytes):
    def allowed(u):
        p = urlparse(u)
        return p.scheme == "https" and p.hostname in hosts

    if not allowed(url):
        raise Err("Bu manzildan yuklashga ruxsat yo‘q")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 TengImkonAI"})
    with urllib.request.urlopen(req, timeout=15) as r:
        if not allowed(r.geturl()):
            raise Err("Manba boshqa saytga yo‘naltirdi")
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise Err("Fayl juda katta")
    return data


def lex_text(url):
    try:
        raw = https_get(url, {"lex.uz", "www.lex.uz"}, 6_000_000).decode("utf-8", "replace")
    except Err:
        raise
    except Exception as e:
        print("lex.uz xatosi:", e)
        raise Err("lex.uz javob bermadi", 502)
    p = PageText()
    p.feed(raw)
    lines = [" ".join(x.split()) for x in "".join(p.main or p.all).split("\n")]
    body = "\n".join(x for x in lines if x)
    if len(body) < 1000:
        raise Err("Matn ajratib olinmadi. Matnni qo‘lda nusxalab qo‘ying.", 502)
    return body[:400_000]


# ---------------- Yangiliklar ----------------
FEEDS = [u.strip() for u in env("NEWS_FEEDS", "https://kun.uz/news/rss").split(",") if u.strip()]
KEYWORDS = ("nogiron", "imkoniyati cheklangan", "inklyuziv", "bandlik", "ish orin", "ishga joylash", "vakansiya", "mehnat", "subsidiya",
            "nafaqa", "kozi ojiz", "zaif eshit", "zaif koruvchi", "ijtimoiy himoya", "kasbga", "ish haqi")
NEWS_LOCK = threading.Lock()
NEWS_STATE = {"checked": 0.0, "error": False}


def plain_uz(s):
    """Yangi imlodagi harflarni odatdagi yozuvga o'tkazadi (ovoz va qidiruv uchun)."""
    for a, b in (("ş", "sh"), ("Ş", "Sh"), ("ç", "ch"), ("Ç", "Ch"), ("ğ", "g‘"), ("Ğ", "G‘"), ("ö", "o‘"), ("Ö", "O‘")):
        s = s.replace(a, b)
    return s


def clean(s, n):
    return plain_uz(" ".join(unescape(re.sub(r"<[^>]*>", " ", s or "")).split()))[:n]


def is_relevant(s):
    s = re.sub(r"[‘’ʻʼ'`]", "", s.casefold())
    return any(k in s for k in KEYWORDS)


def refresh_news(c):
    with NEWS_LOCK:
        if time.time() - NEWS_STATE["checked"] < 600:
            return
        NEWS_STATE.update(checked=time.time(), error=False)
        for feed in FEEDS:
            try:
                host = urlparse(feed).hostname
                data = https_get(feed, {host}, 2_000_000)
                if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
                    raise ValueError("xavfli XML")
                for item in ET.fromstring(data).iter("item"):
                    title, link = clean(item.findtext("title"), 300), (item.findtext("link") or "").strip()
                    if not title or not link.startswith("https://"):
                        continue
                    summary = clean(item.findtext("description"), 600)
                    try:
                        when = int(parsedate_to_datetime(item.findtext("pubDate")).timestamp())
                    except Exception:
                        when = int(time.time())
                    c.execute("INSERT OR IGNORE INTO news(link,title,summary,source,relevant,published) VALUES(?,?,?,?,?,?)",
                              (link, title, summary, host, is_relevant(title + " " + summary), when))
            except Exception as e:
                NEWS_STATE["error"] = True
                print("Yangiliklar xatosi:", feed, e)
        c.execute("DELETE FROM news WHERE relevant=0 AND published<?", (int(time.time()) - 30 * 86400,))
        c.commit()


# ---------------- API ----------------
ROUTES = []


def route(method, pattern, roles=None):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), roles, fn))
        return fn
    return deco


def public_user(u):
    if not u:
        return None
    return {**{k: u[k] for k in ("id", "email", "name", "role", "org", "cv")},
            "profile": load_profile(u), "cv_data": load_cv_data(u),
            "cv_visible": bool(u["cv_visible"]), "share_needs": bool(u["share_needs"]),
            "share_photo": bool(u["share_photo"]), "verified": bool(u["verified"])}


def redact_candidate_cv(value, share_needs=False):
    """CV katalogida aloqa ma'lumotlarini yashiradi; ehtiyojlar faqat alohida rozilikda ko'rinadi."""
    safe = []
    for line in str(value or "").splitlines():
        if not share_needs and re.search(r"(nogironlik|toifa|moslashtirish ehtiyoji)", line, re.I):
            continue
        line = re.sub(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", "[aloqa ma'lumoti rozilikdan so‘ng beriladi]", line, flags=re.I)
        line = re.sub(r"(?<!\w)(?:\+?998[\s()-]?)?(?:\(?\d{2}\)?[\s-]?)\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\w)",
                      "[telefon raqami yashirilgan]", line)
        safe.append(line)
    return "\n".join(safe).strip()


def start_session(h, c, uid):
    token = secrets.token_urlsafe(32)
    c.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
    c.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), uid, int(time.time()) + 7 * 86400))
    h.cookie = f"sid={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={7 * 86400}" + ("; Secure" if SECURE_COOKIE else "")


@route("GET", "/api/status")
def r_status(h, c, u, d):
    stats = c.execute("""SELECT (SELECT COUNT(*) FROM vacancies WHERE status='approved' AND demo=0) vacancies,
      (SELECT COUNT(*) FROM users WHERE role='employer' AND email<>'demo@karyera.local') employers, (SELECT COUNT(*) FROM users WHERE role='seeker') seekers""").fetchone()
    return {"user": public_user(u), "gemini": bool(GEMINI_KEY), "tts": tts_alive(), "stats": dict(stats)}


@route("POST", "/api/register")
def r_register(h, c, u, d):
    limit(("reg", h.ip), 10, 3600)
    email = text(d, "email", "Email", 150).lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise Err("Email noto‘g‘ri")
    pw = d.get("password")
    if not isinstance(pw, str) or not 8 <= len(pw) <= 128:
        raise Err("Parol 8–128 belgidan iborat bo‘lsin")
    role = choice(d, "role", ("seeker", "employer"), "Foydalanuvchi turi")
    name = text(d, "name", "Ism va familiya", 100)
    org = text(d, "org", "Tashkilot nomi", 150, role == "employer")
    try:
        c.execute("INSERT INTO users(email,pw,name,role,org,created) VALUES(?,?,?,?,?,?)", (email, hash_pw(pw), name, role, org, int(time.time())))
    except DUPLICATE:
        raise Err("Bu email bilan akkaunt mavjud", 409)
    start_session(h, c, c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()[0])
    return {"ok": True}


@route("POST", "/api/login")
def r_login(h, c, u, d):
    email = text(d, "email", "Email", 150).lower()
    limit(("login", h.ip), 20, 600)
    limit(("login", email), 8, 600)
    pw = d.get("password") if isinstance(d.get("password"), str) else ""
    row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    ok = check_pw(pw[:128], row["pw"] if row else DUMMY_HASH)
    if not (row and ok):
        raise Err("Email yoki parol noto‘g‘ri", 401)
    start_session(h, c, row["id"])
    return {"ok": True}


@route("POST", "/api/logout")
def r_logout(h, c, u, d):
    c.execute("DELETE FROM sessions WHERE token=?", (h.token_hash(),))
    h.cookie = "sid=; Path=/; Max-Age=0"
    return {"ok": True}


@route("POST", "/api/account/delete", ("seeker", "employer"))
def r_delete_account(h, c, u, d):
    limit(("del", u["id"]), 5, 600)
    if not isinstance(d.get("password"), str) or not check_pw(d["password"][:128], u["pw"]):
        raise Err("Parol noto‘g‘ri", 403)
    c.execute("DELETE FROM users WHERE id=?", (u["id"],))
    h.cookie = "sid=; Path=/; Max-Age=0"
    return {"ok": True}


@route("PUT", "/api/cv", ("seeker",))
def r_cv(h, c, u, d):
    cv = text(d, "cv", "Rezyume", 8000, False)
    raw_data = d.get("cv_data")
    cv_data = clean_cv_data(load_cv_data(u) if raw_data is None else raw_data)
    cv_photo = clean_cv_photo(d.get("cv_photo", u["cv_photo"] or ""))
    c.execute("UPDATE users SET cv=?,cv_data=?,cv_photo=? WHERE id=?",
              (cv, json.dumps(cv_data, ensure_ascii=False), cv_photo, u["id"]))
    return {"ok": True}


@route("PUT", "/api/profile", ("seeker",))
def r_profile(h, c, u, d):
    if d.get("clear") is True:
        value = ""
    else:
        cat = d.get("cat", "")
        if cat is None:
            cat = ""
        if not isinstance(cat, str) or cat not in CATS and cat != "":
            raise Err("Moslashtirish ehtiyoji noto‘g‘ri")
        value = json.dumps({"cat": cat, "field": choice(d, "field", FIELDS, "Yo‘nalish"),
                            "fmt": choice(d, "fmt", FMTS, "Ish formati"), "skills": text(d, "skills", "Ko‘nikmalar", 800, False),
                            "access": access_list(d, "access")}, ensure_ascii=False)
    c.execute("UPDATE users SET profile=? WHERE id=?", (value, u["id"]))
    return {"ok": True}


@route("PUT", "/api/candidate-visibility", ("seeker",))
def r_candidate_visibility(h, c, u, d):
    visible = d.get("cv_visible") is True
    share_needs = visible and d.get("share_needs") is True
    share_photo = visible and d.get("share_photo") is True and bool(u["cv_photo"])
    if visible and not u["cv"].strip():
        raise Err("Avval rezyumeni saqlang, keyin ish beruvchilarga ko‘rsatishga rozilik bering")
    c.execute("UPDATE users SET cv_visible=?,share_needs=?,share_photo=? WHERE id=?",
              (int(visible), int(share_needs), int(share_photo), u["id"]))
    return {"cv_visible": visible, "share_needs": share_needs, "share_photo": share_photo}


@route("GET", "/api/news")
def r_news(h, c, u, d):
    refresh_news(c)
    where = "" if d.get("all") == "1" else "WHERE relevant=1"
    return {"items": [dict(r) for r in c.execute(f"SELECT * FROM news {where} ORDER BY published DESC LIMIT 40")], "error": NEWS_STATE["error"]}


def web_link(d):
    url = text(d, "url", "Manba havolasi", 400)
    if not url.startswith("https://"):
        raise Err("Havola https:// bilan boshlansin")
    return url


@route("POST", "/api/news", ("admin",))
def r_add_news(h, c, u, d):
    try:
        c.execute("INSERT INTO news(link,title,summary,source,relevant,published) VALUES(?,?,?,?,1,?)",
                  (web_link(d), text(d, "title", "Sarlavha", 300), text(d, "summary", "Matn", 2000), "Platforma", int(time.time())))
    except DUPLICATE:
        raise Err("Bu havola allaqachon bor", 409)
    return {"ok": True}


@route("DELETE", r"/api/news/(\d{1,12})", ("admin",))
def r_del_news(h, c, u, d, nid):
    c.execute("UPDATE news SET relevant=0, published=0 WHERE id=?", (nid,))
    return {"ok": True}


@route("GET", "/api/docs")
def r_docs(h, c, u, d):
    return {"items": [dict(r) for r in c.execute("SELECT id,url,title,summary,length(body) size FROM docs ORDER BY id")]}


@route("GET", r"/api/docs/(\d{1,12})")
def r_doc(h, c, u, d, did):
    r = c.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone()
    if not r:
        raise Err("Hujjat topilmadi", 404)
    return dict(r)


@route("POST", "/api/docs", ("admin",))
def r_add_doc(h, c, u, d):
    values = (web_link(d), text(d, "title", "Nomi", 300), text(d, "summary", "Qisqacha mazmun", 3000), text(d, "body", "Matn", 400_000, False))
    c.execute("""INSERT INTO docs(url,title,summary,body,created) VALUES(?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET
      title=excluded.title, summary=excluded.summary, body=CASE WHEN excluded.body='' THEN docs.body ELSE excluded.body END""", (*values, int(time.time())))
    return {"ok": True}


@route("POST", r"/api/docs/(\d{1,12})/fetch", ("admin",))
def r_fetch_doc(h, c, u, d, did):
    url = r_doc(h, c, u, d, did)["url"]
    c.execute("UPDATE docs SET body=? WHERE id=?", (lex_text(url), did))
    return {"ok": True}


@route("DELETE", r"/api/docs/(\d{1,12})", ("admin",))
def r_del_doc(h, c, u, d, did):
    c.execute("DELETE FROM docs WHERE id=?", (did,))
    return {"ok": True}


@route("GET", "/api/vacancies")
def r_vacancies(h, c, u, d):
    sql, args = """SELECT v.id,v.title,v.org,v.city,v.salary,v.field,v.fmts,v.cats,v.descr,v.access,v.demo,v.created,
        CASE WHEN eu.verified=1 THEN ea.score ELSE NULL END AS accessibility_score,
        CASE WHEN eu.verified=1 THEN ea.verified ELSE 0 END AS accessibility_verified
        FROM vacancies v JOIN users eu ON eu.id=v.owner
        LEFT JOIN employer_accessibility ea ON ea.employer=v.owner
        WHERE v.status='approved'""", []
    if d.get("field") in FIELDS:
        sql += " AND v.field=?"; args.append(d["field"])
    if d.get("cat") in CATS:
        sql += " AND instr(v.cats,?)>0"; args.append(d["cat"])
    if d.get("fmt") in FMTS:
        sql += " AND instr(v.fmts,?)>0"; args.append(d["fmt"])
    rows = [dict(r) for r in c.execute(sql + " ORDER BY id DESC", args)]
    norm = lambda s: re.sub(r"[‘’ʻʼ'`]", "", s.casefold())
    q = norm(str(d.get("q", ""))[:100].strip())
    if q:
        rows = [r for r in rows if q in norm(" ".join((r["title"], r["org"], r["city"], r["descr"])))]
    wanted = access_list(d, "access")
    rows = [r for r in rows if set(wanted) <= set(r["access"].split(","))]
    profile = load_profile(u)
    if profile:
        for r in rows:
            r["score"], r["why"] = match(profile, r)
        rows.sort(key=lambda r: r["score"], reverse=True)
    saved, applied = set(), set()
    if u:
        saved = {r[0] for r in c.execute("SELECT vacancy FROM saved WHERE user_id=?", (u["id"],))}
        applied = {r[0] for r in c.execute("SELECT vacancy FROM applications WHERE seeker=?", (u["id"],))}
    for r in rows:
        r["saved"], r["applied"] = r["id"] in saved, r["id"] in applied
    return {"items": rows[:200], "total": len(rows)}


def vacancy_values(u, d):
    cats = d.get("cats", "")
    if not isinstance(cats, str) or set(cats) - set(CATS):
        raise Err("Moslashtirish yo‘nalishlari noto‘g‘ri")
    cats = "".join(k for k in CATS if k in cats)
    return (text(d, "title", "Lavozim", 120), u["org"], text(d, "city", "Shahar", 80), text(d, "salary", "Maosh", 60),
            choice(d, "field", FIELDS, "Yo‘nalish"), flags(d, "fmts", FMTS, "Format"), cats,
            text(d, "descr", "Vazifalar", 2000), ",".join(access_list(d, "access")))


@route("POST", "/api/vacancies", ("employer",))
def r_new_vacancy(h, c, u, d):
    limit(("vac", u["id"]), 20, 3600)
    c.execute("INSERT INTO vacancies(title,org,city,salary,field,fmts,cats,descr,access,owner,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (*vacancy_values(u, d), u["id"], int(time.time())))
    return {"ok": True}


def owned(c, u, vid):
    v = c.execute("SELECT * FROM vacancies WHERE id=?", (vid,)).fetchone()
    if not v or v["owner"] != u["id"]:
        raise Err("Vakansiya topilmadi", 404)
    return v


@route("PUT", r"/api/vacancies/(\d{1,12})", ("employer",))
def r_edit_vacancy(h, c, u, d, vid):
    owned(c, u, vid)
    c.execute("UPDATE vacancies SET title=?,org=?,city=?,salary=?,field=?,fmts=?,cats=?,descr=?,access=?,status='pending' WHERE id=?", (*vacancy_values(u, d), vid))
    return {"ok": True}


@route("DELETE", r"/api/vacancies/(\d{1,12})", ("employer",))
def r_delete_vacancy(h, c, u, d, vid):
    owned(c, u, vid)
    c.execute("DELETE FROM vacancies WHERE id=?", (vid,))
    return {"ok": True}


@route("POST", r"/api/vacancies/(\d{1,12})/save", ("seeker",))
def r_save(h, c, u, d, vid):
    if c.execute("DELETE FROM saved WHERE user_id=? AND vacancy=?", (u["id"], vid)).rowcount:
        return {"saved": False}
    if not c.execute("SELECT 1 FROM vacancies WHERE id=? AND status='approved'", (vid,)).fetchone():
        raise Err("Vakansiya topilmadi", 404)
    c.execute("INSERT INTO saved VALUES(?,?)", (u["id"], vid))
    return {"saved": True}


@route("POST", r"/api/vacancies/(\d{1,12})/apply", ("seeker",))
def r_apply(h, c, u, d, vid):
    limit(("apply", u["id"]), 30, 3600)
    if not c.execute("SELECT 1 FROM vacancies WHERE id=? AND status='approved' AND demo=0", (vid,)).fetchone():
        raise Err("Bu vakansiyaga ariza yuborib bo‘lmaydi", 404)
    if not u["cv"].strip():
        raise Err("Avval kabinetda rezyumeni saqlang")
    try:
        c.execute("INSERT INTO applications(vacancy,seeker,note,cv,cv_data,cv_photo,created) VALUES(?,?,?,?,?,?,?)",
                  (vid, u["id"], text(d, "note", "Xat", 1000, False), u["cv"],
                   u["cv_data"] or "{}", u["cv_photo"] or "", int(time.time())))
    except DUPLICATE:
        raise Err("Siz allaqachon ariza yuborgansiz", 409)
    return {"ok": True}


@route("GET", "/api/cabinet", ("seeker", "employer", "admin"))
def r_cabinet(h, c, u, d):
    q = lambda sql, *a: [dict(r) for r in c.execute(sql, a)]
    if u["role"] == "seeker":
        return {"applications": q("""SELECT a.id,a.status,a.created,v.title,v.org FROM applications a JOIN vacancies v ON v.id=a.vacancy
                 WHERE a.seeker=? ORDER BY a.id DESC""", u["id"]),
                "saved": q("""SELECT v.id,v.title,v.org,v.salary FROM saved s JOIN vacancies v ON v.id=s.vacancy
                 WHERE s.user_id=? AND v.status='approved'""", u["id"]),
                "cv_data": load_cv_data(u), "cv_photo": u["cv_photo"] or "",
                "invitations": q("""SELECT i.id,i.status,i.message,i.created,v.title AS vacancy_title,
                 u.name AS employer_name,u.org AS employer_org FROM candidate_invites i
                 JOIN vacancies v ON v.id=i.vacancy JOIN users u ON u.id=i.employer
                 WHERE i.seeker=? ORDER BY i.id DESC LIMIT 100""", u["id"])}
    if u["role"] == "employer":
        index_row = c.execute("SELECT answers,notes,score,verified,updated FROM employer_accessibility WHERE employer=?", (u["id"],)).fetchone()
        accessibility = dict(index_row) if index_row else {"answers": "{}", "notes": "", "score": 0, "verified": 0, "updated": 0}
        try:
            accessibility["answers"] = json.loads(accessibility["answers"] or "{}")
        except ValueError:
            accessibility["answers"] = {}
        accessibility["verified"] = bool(accessibility["verified"])
        invitations = q("""SELECT i.id,i.status,i.message,i.created,v.title AS vacancy_title,
                 s.id AS seeker_id,s.name AS seeker_name,s.email AS seeker_email
                 FROM candidate_invites i JOIN vacancies v ON v.id=i.vacancy
                 JOIN users s ON s.id=i.seeker WHERE i.employer=? ORDER BY i.id DESC LIMIT 100""", u["id"])
        for invitation in invitations:
            invitation["email"] = invitation.pop("seeker_email") if invitation["status"] == "accepted" else ""
        applications = q("""SELECT a.id,a.status,a.created,a.note,a.cv,a.cv_data,a.cv_photo,
                 v.title,s.name,s.email FROM applications a
                 JOIN vacancies v ON v.id=a.vacancy JOIN users s ON s.id=a.seeker
                 WHERE v.owner=? ORDER BY a.id DESC""", u["id"])
        for application in applications:
            application["cv_data"] = decode_cv_data(application["cv_data"])
        return {"vacancies": q("SELECT * FROM vacancies WHERE owner=? ORDER BY id DESC", u["id"]),
                "applications": applications,
                "invitations": invitations, "verified": bool(u["verified"]), "accessibility": accessibility}
    accessibility_pending = q("""SELECT ea.employer,ea.answers,ea.notes,ea.score,ea.updated,u.name,u.email,u.org
                                 FROM employer_accessibility ea JOIN users u ON u.id=ea.employer
                                 WHERE ea.verified=0 ORDER BY ea.updated DESC LIMIT 100""")
    for item in accessibility_pending:
        try:
            item["answers"] = json.loads(item["answers"] or "{}")
        except ValueError:
            item["answers"] = {}
    return {"pending": q("""SELECT v.*,o.email FROM vacancies v JOIN users o ON o.id=v.owner WHERE v.status='pending' ORDER BY v.id"""),
            "published": q("SELECT id,title,org,demo FROM vacancies WHERE status='approved' ORDER BY id DESC LIMIT 200"),
            "employers_pending": q("SELECT id,name,email,org,created FROM users WHERE role='employer' AND verified=0 ORDER BY created DESC LIMIT 100"),
            "accessibility_pending": accessibility_pending}


@route("DELETE", r"/api/applications/(\d{1,12})", ("seeker",))
def r_withdraw(h, c, u, d, aid):
    if not c.execute("DELETE FROM applications WHERE id=? AND seeker=?", (aid, u["id"])).rowcount:
        raise Err("Ariza topilmadi", 404)
    return {"ok": True}


@route("PUT", r"/api/applications/(\d{1,12})", ("employer",))
def r_app_status(h, c, u, d, aid):
    s = choice(d, "status", APP_STATUS, "Holat")
    n = c.execute("UPDATE applications SET status=? WHERE id=? AND vacancy IN(SELECT id FROM vacancies WHERE owner=?)", (s, aid, u["id"])).rowcount
    if not n:
        raise Err("Ariza topilmadi", 404)
    return {"ok": True}


@route("GET", "/api/validation-records", ("admin",))
def r_validation_records(h, c, u, d):
    rows = c.execute("""SELECT id,label,role,cv_codes,outcome,reason,note,created
                        FROM validation_records ORDER BY id""").fetchall()
    items = [dict(r) for r in rows]
    summary = validation_summary(items)
    return {"items": items, "summary": summary,
            "outcome_labels": VALIDATION_OUTCOMES, "reason_labels": VALIDATION_REASONS}


@route("POST", "/api/validation-records", ("admin",))
def r_add_validation_record(h, c, u, d):
    label = text(d, "label", "Anonim kod", 12)
    if not re.fullmatch(r"(?:HR|IB)-\\d{2}", label):
        raise Err("Anonim kod HR-01 yoki IB-01 ko‘rinishida bo‘lsin")
    role = choice(d, "role", {"hr": "HR mutaxassisi", "employer": "Ish beruvchi"}, "Suhbatdosh turi")
    codes = d.get("cv_codes", [])
    if not isinstance(codes, list) or not codes or set(codes) - {"A", "B"}:
        raise Err("Kamida bitta CV (A yoki B) ko‘rsatilganini belgilang")
    codes = ",".join(code for code in ("A", "B") if code in set(codes))
    outcome = choice(d, "outcome", VALIDATION_OUTCOMES, "Natija")
    reason = d.get("reason", "")
    if reason not in VALIDATION_REASONS and reason != "":
        raise Err("Rad etish sababi noto‘g‘ri")
    if outcome == "declined" and not reason:
        raise Err("Rad etish sababini qayd eting")
    note = text(d, "note", "Izoh", 400, False)
    if has_contact_details(label + " " + note):
        raise Err("Maxfiylik uchun telefon raqami va email kiritmang; HR-01 kabi anonim koddan foydalaning")
    try:
        c.execute("""INSERT INTO validation_records(label,role,cv_codes,outcome,reason,note,created)
                     VALUES(?,?,?,?,?,?,?)""",
                  (label, role, codes, outcome, reason, note, int(time.time())))
    except DUPLICATE:
        raise Err("Bu anonim kod avval ishlatilgan. Keyingi kodni tanlang.", 409)
    return {"ok": True}


@route("DELETE", r"/api/validation-records/(\\d{1,12})", ("admin",))
def r_delete_validation_record(h, c, u, d, rid):
    if not c.execute("DELETE FROM validation_records WHERE id=?", (rid,)).rowcount:
        raise Err("Tekshiruv yozuvi topilmadi", 404)
    return {"ok": True}


@route("GET", "/api/workplace-indexes")
def r_workplace_indexes(h, c, u, d):
    rows = c.execute("""SELECT u.org,ea.score,ea.answers,ea.notes,ea.updated
                        FROM employer_accessibility ea JOIN users u ON u.id=ea.employer
                        WHERE ea.verified=1 AND u.verified=1 ORDER BY ea.score DESC,ea.updated DESC LIMIT 100""").fetchall()
    items = []
    for row in rows:
        try:
            answers = json.loads(row["answers"] or "{}")
        except ValueError:
            answers = {}
        items.append({"org": row["org"], "score": row["score"],
                      "answered": sum(answers.get(key) is True for key in INDEX_KEYS),
                      "total": len(INDEX_KEYS), "notes": row["notes"]})
    return {"items": items}


@route("GET", "/api/candidates", ("employer",))
def r_candidates(h, c, u, d):
    if not u["verified"]:
        raise Err("Tashkilot akkaunti moderator tomonidan tasdiqlanishi kerak. Tasdiqdan keyin nomzodlar katalogi ochiladi.", 403)
    limit(("candidates", u["id"]), 120, 600)
    rows = c.execute("""SELECT id,name,role,cv,profile,cv_data,cv_photo,share_needs,share_photo FROM users
                        WHERE role='seeker' AND cv_visible=1 AND trim(cv)<>'' ORDER BY id DESC LIMIT 200""").fetchall()
    query = re.sub(r"[‘’ʻʼ']", "", str(d.get("q", ""))[:100].casefold().strip())
    items = []
    for row in rows:
        profile = load_profile(row) or {}
        cv_data = decode_cv_data(row["cv_data"])
        public_data = {key: cv_data.get(key, "") for key in (
            "position", "city", "education_level", "edu", "specialty", "graduation_year",
            "diploma_status", "experience_years", "experience_role",
            "experience_company", "experience_details", "skills", "languages",
            "certificates", "portfolio")}
        item = {"id": row["id"], "name": row["name"],
                "field": FIELDS.get(profile.get("field"), "Yo‘nalish ko‘rsatilmagan"),
                "fmt": FMTS.get(profile.get("fmt"), "Ish formati ko‘rsatilmagan"),
                "skills": profile.get("skills", "") or cv_data.get("skills", ""),
                "cv_data": public_data,
                "cv_photo": row["cv_photo"] if row["share_photo"] else "",
                "cv": redact_candidate_cv(row["cv"], bool(row["share_needs"]))}
        if row["share_needs"]:
            item["category"] = CATS.get(profile.get("cat"), "")
            item["access"] = [ACCESS[k] for k in profile.get("access", []) if k in ACCESS]
        searchable = [item["name"], item["field"], item["fmt"], item["skills"]]
        searchable.extend(str(public_data.get(key, "")) for key in (
            "position", "city", "education_level", "edu", "specialty",
            "experience_role", "experience_company", "experience_details",
            "languages", "certificates"))
        haystack = re.sub(r"[‘’ʻʼ']", "", " ".join(searchable).casefold())
        if not query or query in haystack:
            items.append(item)
    return {"items": items[:100], "total": len(items)}


@route("POST", "/api/candidate-invitations", ("employer",))
def r_create_candidate_invite(h, c, u, d):
    if not u["verified"]:
        raise Err("Suhbat taklif qilish uchun tashkilot akkaunti moderator tomonidan tasdiqlanishi kerak.", 403)
    seeker_id, vacancy_id = int(d.get("seeker_id") or 0), int(d.get("vacancy_id") or 0)
    vacancy = c.execute("SELECT id FROM vacancies WHERE id=? AND owner=? AND status='approved' AND demo=0",
                        (vacancy_id, u["id"])).fetchone()
    if not vacancy:
        raise Err("Taklif uchun o‘zingizning tasdiqlangan vakansiyangizni tanlang", 400)
    seeker = c.execute("SELECT id FROM users WHERE id=? AND role='seeker' AND cv_visible=1 AND trim(cv)<>''",
                       (seeker_id,)).fetchone()
    if not seeker:
        raise Err("Nomzod CV katalogida mavjud emas yoki ko‘rsatishga roziligini bekor qilgan", 404)
    message = text(d, "message", "Taklif xati", 1000, False)
    now = int(time.time())
    try:
        c.execute("""INSERT INTO candidate_invites(employer,seeker,vacancy,message,status,created,updated)
                     VALUES(?,?,?,?,'pending',?,?)""",
                  (u["id"], seeker_id, vacancy_id, message, now, now))
    except DUPLICATE:
        raise Err("Bu nomzodga ushbu vakansiya bo‘yicha taklif allaqachon yuborilgan", 409)
    return {"ok": True}


@route("PUT", r"/api/candidate-invitations/(\d{1,12})", ("seeker",))
def r_respond_candidate_invite(h, c, u, d, iid):
    status = choice(d, "status", ("accepted", "declined"), "Javob")
    changed = c.execute("""UPDATE candidate_invites SET status=?,updated=?
                           WHERE id=? AND seeker=? AND status='pending'""",
                        (status, int(time.time()), iid, u["id"])).rowcount
    if not changed:
        raise Err("Taklif topilmadi yoki unga avval javob berilgan", 404)
    return {"ok": True, "status": status}


@route("PUT", "/api/employer-accessibility", ("employer",))
def r_save_employer_accessibility(h, c, u, d):
    raw = d.get("answers", {})
    if not isinstance(raw, dict) or set(raw) - INDEX_KEYS:
        raise Err("Indeks mezonlari noto‘g‘ri")
    answers = {key: raw.get(key) is True for key in INDEX_KEYS}
    notes = text(d, "notes", "Izoh", 1000, False)
    score = index_score(answers)
    now = int(time.time())
    c.execute("""INSERT INTO employer_accessibility(employer,answers,notes,score,verified,verified_by,updated)
                 VALUES(?,?,?,?,0,NULL,?)
                 ON CONFLICT(employer) DO UPDATE SET answers=excluded.answers,notes=excluded.notes,
                 score=excluded.score,verified=0,verified_by=NULL,updated=excluded.updated""",
              (u["id"], json.dumps(answers, ensure_ascii=False), notes, score, now))
    return {"ok": True, "score": score, "verified": False}


@route("POST", r"/api/employer-accessibility/(\d{1,12})/verify", ("admin",))
def r_verify_employer_accessibility(h, c, u, d, eid):
    verified = d.get("verified") is True
    changed = c.execute("""UPDATE employer_accessibility SET verified=?,verified_by=?,updated=?
                           WHERE employer=?""",
                        (int(verified), u["id"] if verified else None, int(time.time()), eid)).rowcount
    if not changed:
        raise Err("Indeks hisoboti topilmadi", 404)
    return {"ok": True, "verified": verified}


@route("POST", r"/api/employers/(\d{1,12})/verify", ("admin",))
def r_verify_employer(h, c, u, d, eid):
    verified = d.get("verified") is True
    changed = c.execute("UPDATE users SET verified=? WHERE id=? AND role='employer'",
                        (int(verified), eid)).rowcount
    if not changed:
        raise Err("Ish beruvchi akkaunti topilmadi", 404)
    return {"ok": True, "verified": verified}


@route("POST", r"/api/moderate/(\d{1,12})", ("admin",))
def r_moderate(h, c, u, d, vid):
    s = choice(d, "status", ("approved", "rejected"), "Qaror")
    if not c.execute("UPDATE vacancies SET status=? WHERE id=?", (s, vid)).rowcount:
        raise Err("Vakansiya topilmadi", 404)
    return {"ok": True}


def ai_route(path, fn):
    def handler(h, c, u, d):
        limit(("ai", h.ip), 30, 600)
        return fn(d)
    route("POST", path)(handler)


ai_route("/api/ai/career", career)
ai_route("/api/ai/employer", employer_advice)
ai_route("/api/ai/interview", interview)


@route("POST", "/api/tts")
def r_tts(h, c, u, d):
    limit(("tts", h.ip), 300, 600)
    return tts(text(d, "text", "Matn", 400))


STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"), "/app.js": ("app.js", "text/javascript"), "/candidates.js": ("candidates.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    server_version = "TengImkonAI"
    sys_version = ""

    def log_message(self, fmt, *args):
        print(time.strftime("%H:%M:%S"), self.command, urlparse(self.path).path, args[1] if len(args) > 1 else "")

    def token_hash(self):
        m = SimpleCookie()
        try:
            m.load(self.headers.get("Cookie", ""))
        except Exception:
            return ""
        return hashlib.sha256(m["sid"].value.encode()).hexdigest() if "sid" in m else ""

    def send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text", "application/json")) else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        if self.cookie:
            self.send_header("Set-Cookie", self.cookie)
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        self.cookie, self.ip = None, self.client_address[0]
        url = urlparse(self.path)
        try:
            if self.command == "GET" and url.path in STATIC:
                name, ctype = STATIC[url.path]
                return self.send(200, (ROOT / "static" / name).read_bytes(), ctype)
            data = {k: v[0] for k, v in parse_qs(url.query).items()}
            if self.command != "GET":
                # CSRF himoyasi: faqat JSON va faqat shu saytdan
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    raise Err("Ruxsat etilmagan manba", 403)
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    raise Err("JSON kutilgan", 415)
                n = int(self.headers.get("Content-Length") or 0)
                # katta so'rov faqat moderatorning hujjat qo'shishiga ruxsat etiladi
                max_body = 2_000_000 if url.path == "/api/docs" else 600_000 if url.path == "/api/cv" else 64_000
                if not 0 <= n <= max_body:
                    raise Err("So‘rov juda katta", 413)
                data = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(data, dict):
                    raise Err("Noto‘g‘ri so‘rov")
            for method, pattern, roles, fn in ROUTES:
                m = pattern.match(url.path)
                if m and method == self.command:
                    c = db()
                    try:
                        u = c.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                                      (self.token_hash(), int(time.time()))).fetchone()
                        if roles and not u:
                            raise Err("Avval tizimga kiring", 401)
                        if roles and u["role"] not in roles:
                            raise Err("Bu amal uchun ruxsat yo‘q", 403)
                        result = fn(self, c, u, data, *m.groups())
                        c.commit()
                    finally:
                        c.close()
                    return self.send(200, result, "audio/wav" if isinstance(result, bytes) else "application/json")
            raise Err("Topilmadi", 404)
        except Err as e:
            self.send(e.code, {"error": str(e)})
        except (ValueError, UnicodeError):
            self.send(400, {"error": "Noto‘g‘ri so‘rov"})
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception:
            import traceback
            traceback.print_exc()
            self.send(500, {"error": "Serverda xatolik"})

    do_GET = do_POST = do_PUT = do_DELETE = handle_any


def set_password(email, admin):
    c = db()
    email = email.strip().lower()
    row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not admin and not row:
        sys.exit("Bunday foydalanuvchi yo‘q")
    if admin and row and row["role"] != "admin":
        sys.exit("Bu email oddiy akkauntga band. Moderator uchun boshqa email tanlang.")
    pw = os.environ.get("NEW_PASSWORD") or getpass.getpass("Yangi parol (kamida 8 belgi, yozilganda ko‘rinmaydi): ")
    if len(pw) < 8:
        sys.exit("Parol qisqa")
    if row:
        c.execute("UPDATE users SET pw=? WHERE id=?", (hash_pw(pw), row["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
    else:
        c.execute("INSERT INTO users(email,pw,name,role,created) VALUES(?,?,?,?,?)", (email, hash_pw(pw), "Moderator", "admin", int(time.time())))
    c.commit()
    c.close()
    print("Tayyor:", email)


def ensure_admin():
    """Server yoqilganda moderatorni muhit o'zgaruvchilaridan yaratadi yoki parolini yangilaydi."""
    # NEW_PASSWORD faqat Render'da hisobga olinadi, kompyuterda tasodifan parol o'zgarib ketmasin
    pw = (env("ADMIN_PASSWORD") or (env("NEW_PASSWORD") if env("RENDER") else "") or "").strip()
    email = env("ADMIN_EMAIL", "admin@karyera.uz").strip().lower()
    if not pw:
        return
    if len(pw) < 8:
        print("Admin yaratilmadi: parol kamida 8 belgi bo‘lsin")
        return
    c = db()
    row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if row and row["role"] != "admin":
        print("Admin yaratilmadi: bu email oddiy akkauntga band:", email)
    elif not row:
        c.execute("INSERT INTO users(email,pw,name,role,created) VALUES(?,?,?,?,?)", (email, hash_pw(pw), "Moderator", "admin", int(time.time())))
        print("Admin yaratildi:", email)
    else:
        if not check_pw(pw, row["pw"]):
            c.execute("UPDATE users SET pw=? WHERE id=?", (hash_pw(pw), row["id"]))
            c.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
        print("Admin tayyor:", email)
    c.commit()
    c.close()


def seed_demo():
    c = db()
    if c.execute("SELECT 1 FROM vacancies WHERE demo=1").fetchone():
        sys.exit("Namunaviy vakansiyalar allaqachon bor")
    c.execute("INSERT OR IGNORE INTO users(email,pw,name,role,org,created) VALUES('demo@karyera.local',?,?,'employer','Namunaviy tashkilot',?)",
              (hash_pw(secrets.token_urlsafe(24)), "Namuna", int(time.time())))
    owner = c.execute("SELECT id FROM users WHERE email='demo@karyera.local'").fetchone()[0]
    for title, field, fmts, cats, descr in [
        ("Veb-saytlar testlovchisi", "it", "rof", "vhm", "Saytlarni ekran o‘quvchi va klaviatura bilan sinash."),
        ("Matn terish operatori", "phil", "rf", "vhm", "Hujjat va qo‘lyozmalarni terish."),
        ("Buxgalter yordamchisi", "econ", "rof", "vhm", "Birlamchi hujjatlar va hisobotlarni yuritish."),
        ("Subtitr muharriri", "phil", "rf", "hm", "Video subtitrlarini tayyorlash."),
        ("Huquqiy maslahat yordamchisi", "law", "rf", "vhm", "Murojaatlarga javob tayyorlash.")]:
        c.execute("INSERT INTO vacancies(owner,title,org,city,salary,field,fmts,cats,descr,status,demo,created) VALUES(?,?,?,?,?,?,?,?,?,'approved',1,?)",
                  (owner, title, "Namunaviy tashkilot", "Termiz", "Namuna", field, fmts, cats, descr, int(time.time())))
    c.commit()
    c.close()
    print("5 ta namunaviy vakansiya qo‘shildi (ularga ariza yuborib bo‘lmaydi).")


if __name__ == "__main__":
    init_db()
    cmd = sys.argv[1:]
    if cmd[:1] in (["admin"], ["reset"]) and len(cmd) == 2:
        set_password(cmd[1], cmd[0] == "admin")
    elif cmd == ["demo"]:
        seed_demo()
    elif cmd == ["huquq"]:
        c = db()
        for r in c.execute("SELECT id,url,title FROM docs").fetchall():
            if urlparse(r["url"]).hostname not in ("lex.uz", "www.lex.uz"):
                continue
            try:
                body = lex_text(r["url"])
                c.execute("UPDATE docs SET body=? WHERE id=?", (body, r["id"]))
                c.commit()
                print("Yuklandi:", r["title"], f"({len(body)} belgi)")
            except Err as e:
                print("Yuklanmadi:", r["title"], "-", e)
        c.close()
    elif cmd:
        sys.exit(__doc__)
    else:
        ensure_admin()
        print("Baza:", "PostgreSQL (DATABASE_URL)" if DB_URL else "SQLite (" + str(DB) + ")")
        print(f"TengImkonAI: http://localhost:{PORT}")
        print("Gemini:", "ulangan (" + GEMINI_MODEL + ")" if GEMINI_KEY else "kalit yo‘q (config.env)")
        print("Navoiy TTS:", "ishlayapti" if tts_alive() else "javob bermayapti: " + TTS_URL)
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
