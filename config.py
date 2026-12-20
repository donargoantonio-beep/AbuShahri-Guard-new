import osimport os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
BACKUPS_DIR = BASE_DIR / "backups"
ICONS_DIR = BACKUPS_DIR / "icons"
BANNERS_DIR = BACKUPS_DIR / "banners"
LOGS_DIR = BASE_DIR / "logs"
CARDS_DIR = BASE_DIR / "cards"

for d in [DATA_DIR, BACKUPS_DIR, ICONS_DIR, BANNERS_DIR, LOGS_DIR, CARDS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

TOKEN = os.getenv("DISCORD_TOKEN", "")
OWNER_ID = 813236200142929950
BOT_OWNER_ID = OWNER_ID
GUILD_ID = 1475975508700303370

STATE_FILE = str(DATA_DIR / "state.json")
WARNINGS_FILE = str(DATA_DIR / "warnings.json")
ANTINUKE_FILE = str(DATA_DIR / "antinuke.json")
BACKUP_FILE = str(DATA_DIR / "backup_meta.json")
GUILD_CACHE_FILE = str(DATA_DIR / "guild_cache.json")
REMINDERS_FILE = str(DATA_DIR / "reminders.json")
TEMP_ACTIONS_FILE = str(DATA_DIR / "temp_actions.json")
BOT_LOG_FILE = str(LOGS_DIR / "bot.log")

MONGO_ENABLED = False
MONGO_URI = ""
MONGO_DB_NAME = "kingdom"

def cfg(names, id=0):
    return {"id": id, "names": names}

# الرتب
ROLE_JAIL = cfg(["متوقف", "توقيف", "التوقيف", "السجن", "موقوف", "jail"])
CITIZEN_ROLE = cfg(["مواطن سعودي", "مواطن", "citizen"])
ROLE_ADMIN = cfg(["أدمن", "Admin", "ادمن"])
ROLE_TICKET_STAFF = cfg(["مسؤول-التذاكر", "مسؤول التذاكر", "مسؤول-البرقيات", "الدعم"])

# الرومات
CH_JAIL = cfg(["توقيف", "التوقيف", "السجن", "jail"])
CH_ADMIN_REVIEW = cfg(["الدولة-سجلات", "سجلات", "admin-review"])
CH_LOG_MANUAL = cfg(["الدولة-سجلات", "سجلات"])
CH_LOG_AUTO = cfg(["سجلات", "الدولة-سجلات"])
CH_LOG_CHANGES = cfg(["سجل-التعديلات"])
CH_LOG_NUKE = cfg(["الدولة-سجلات", "سجلات"])
CH_LOG_LEAVE = cfg(["تأشيرة-خروج"])
CH_LOG_GUILD = cfg(["الدولة-سجلات", "سجلات"])
CH_WELCOME = cfg(["بوابة-الترحيب"])
CH_ANNOUNCE = cfg(["برقية-ملكية"])
CH_TELEGRAPH_PANEL = cfg(["إرسال-برقية"])
CH_CITIZENSHIP_PANEL = cfg(["استخراج-الهوية"])
CH_TICKET_CATEGORY = cfg(["أرشيف البرقيات", "البرقيات"])
CH_STATS = {"id": 0, "names": ["الإحصائيات"]}

RULES_TEXT = (
    "1. احترام الجميع وعدم الإساءة.\n"
    "2. ممنوع نشر الروابط المشبوهة أو التصيد.\n"
    "3. ممنوع السبام أو الإعلانات بدون إذن.\n"
    "4. اتباع تعليمات الإدارة."
)

AUTOMOD_ENABLED = True
AUTOMOD_SETTINGS = {
    "max_mentions": 5, "mentions_action": "warn",
    "max_zalgo": 15, "zalgo_action": "warn",
    "max_symbols_percent": 0.6, "symbols_action": "delete_only",
    "bad_words_action": "warn",
}
BAD_WORDS = ["كلمةمحظورة", "سبام"]

ANTI_PHISHING_ENABLED = True
PHISHING_DOMAINS = ["discord-nitro.gift", "free-nitro.xyz", "steamcommunlty.com"]
PHISHING_KEYWORDS = ["nitro free", "free gift", "steam gift", "airdrop"]

# Anti-Nuke (معطّل الإصلاح التلقائي حسب طلبك)
ANTI_NUKE_ENABLED = True
ANTINUKE_AUTO_RESTORE = False   # ❌ إلغاء ميزة الإصلاح/الاسترجاع التلقائي
GRADUATED_NUKE_PUNISHMENT = True
ANTI_NUKE_PUNISHMENT = "jail"
ANTI_NUKE_THRESHOLDS = {
    "channel_delete": {"count": 2, "seconds": 10},
    "channel_create": {"count": 3, "seconds": 10},
    "channel_update": {"count": 4, "seconds": 10},
    "role_delete":    {"count": 2, "seconds": 10},
    "role_create":    {"count": 3, "seconds": 10},
    "role_update":    {"count": 4, "seconds": 10},
    "ban":            {"count": 2, "seconds": 15},
    "kick":           {"count": 3, "seconds": 15},
    "bot_add":        {"count": 2, "seconds": 30},
    "webhook_create": {"count": 2, "seconds": 30},
}

BACKUP_ENABLED = True
BACKUP_MAX_ICONS = 10
BACKUP_MAX_BANNERS = 10
PERIODIC_BACKUP_ENABLED = True
PERIODIC_BACKUP_HOURS = 6

STATS_ENABLED = False
STATS_UPDATE_MINUTES = 10

WELCOME_CARD_ENABLED = False
WELCOME_CARD_SIZE = (900, 300)
WELCOME_CARD_BG_COLOR = (18, 18, 18)
WELCOME_CARD_ACCENT = (0, 122, 61)
WELCOME_CARD_TITLE = "WELCOME TO THE KINGDOM"
WELCOME_CARD_SUBTITLE = "Member #{count}"

ROLE_NOTIFY_ENABLED = True
ROLE_NOTIFY_IGNORE = ["متوقف", "jail", "التوقيف", "quarantine"]

RATE_LIMITS = {"تذكير": {"max": 3, "window": 60}}
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
BACKUPS_DIR = BASE_DIR / "backups"
ICONS_DIR = BACKUPS_DIR / "icons"
BANNERS_DIR = BACKUPS_DIR / "banners"
LOGS_DIR = BASE_DIR / "logs"
CARDS_DIR = BASE_DIR / "cards"

for d in [DATA_DIR, BACKUPS_DIR, ICONS_DIR, BANNERS_DIR, LOGS_DIR, CARDS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

TOKEN = os.getenv("DISCORD_TOKEN", "")
OWNER_ID = 813236200142929950
BOT_OWNER_ID = OWNER_ID
GUILD_ID = 1475975508700303370

STATE_FILE = str(DATA_DIR / "state.json")
WARNINGS_FILE = str(DATA_DIR / "warnings.json")
ANTINUKE_FILE = str(DATA_DIR / "antinuke.json")
BACKUP_FILE = str(DATA_DIR / "backup_meta.json")
GUILD_CACHE_FILE = str(DATA_DIR / "guild_cache.json")
REMINDERS_FILE = str(DATA_DIR / "reminders.json")
TEMP_ACTIONS_FILE = str(DATA_DIR / "temp_actions.json")
BOT_LOG_FILE = str(LOGS_DIR / "bot.log")

MONGO_ENABLED = False
MONGO_URI = ""
MONGO_DB_NAME = "kingdom"

def cfg(names, id=0):
    return {"id": id, "names": names}

# الرتب
ROLE_JAIL = cfg(["متوقف", "توقيف", "التوقيف", "السجن", "موقوف", "jail"])
CITIZEN_ROLE = cfg(["مواطن سعودي", "مواطن", "citizen"])
ROLE_ADMIN = cfg(["أدمن", "Admin", "ادمن"])
ROLE_TICKET_STAFF = cfg(["مسؤول-التذاكر", "مسؤول التذاكر", "مسؤول-البرقيات", "الدعم"])

# الرومات
CH_JAIL = cfg(["توقيف", "التوقيف", "السجن", "jail"])
CH_ADMIN_REVIEW = cfg(["الدولة-سجلات", "سجلات", "admin-review"])
CH_LOG_MANUAL = cfg(["الدولة-سجلات", "سجلات"])
CH_LOG_AUTO = cfg(["سجلات", "الدولة-سجلات"])
CH_LOG_CHANGES = cfg(["سجل-التعديلات"])
CH_LOG_NUKE = cfg(["الدولة-سجلات", "سجلات"])
CH_LOG_LEAVE = cfg(["تأشيرة-خروج"])
CH_LOG_GUILD = cfg(["الدولة-سجلات", "سجلات"])
CH_WELCOME = cfg(["بوابة-الترحيب"])
CH_ANNOUNCE = cfg(["برقية-ملكية"])
CH_TELEGRAPH_PANEL = cfg(["إرسال-برقية"])
CH_CITIZENSHIP_PANEL = cfg(["استخراج-الهوية"])
CH_TICKET_CATEGORY = cfg(["أرشيف البرقيات", "البرقيات"])
CH_STATS = {"id": 0, "names": ["الإحصائيات"]}

RULES_TEXT = (
    "1. احترام الجميع وعدم الإساءة.\n"
    "2. ممنوع نشر الروابط المشبوهة أو التصيد.\n"
    "3. ممنوع السبام أو الإعلانات بدون إذن.\n"
    "4. اتباع تعليمات الإدارة."
)

AUTOMOD_ENABLED = True
AUTOMOD_SETTINGS = {
    "max_mentions": 5, "mentions_action": "warn",
    "max_zalgo": 15, "zalgo_action": "warn",
    "max_symbols_percent": 0.6, "symbols_action": "delete_only",
    "bad_words_action": "warn",
}
BAD_WORDS = ["كلمةمحظورة", "سبام"]

ANTI_PHISHING_ENABLED = True
PHISHING_DOMAINS = ["discord-nitro.gift", "free-nitro.xyz", "steamcommunlty.com"]
PHISHING_KEYWORDS = ["nitro free", "free gift", "steam gift", "airdrop"]

# Anti-Nuke (معطّل الإصلاح التلقائي حسب طلبك)
ANTI_NUKE_ENABLED = True
ANTINUKE_AUTO_RESTORE = False   # ❌ إلغاء ميزة الإصلاح/الاسترجاع التلقائي
GRADUATED_NUKE_PUNISHMENT = True
ANTI_NUKE_PUNISHMENT = "jail"
ANTI_NUKE_THRESHOLDS = {
    "channel_delete": {"count": 2, "seconds": 10},
    "channel_create": {"count": 3, "seconds": 10},
    "channel_update": {"count": 4, "seconds": 10},
    "role_delete":    {"count": 2, "seconds": 10},
    "role_create":    {"count": 3, "seconds": 10},
    "role_update":    {"count": 4, "seconds": 10},
    "ban":            {"count": 2, "seconds": 15},
    "kick":           {"count": 3, "seconds": 15},
    "bot_add":        {"count": 2, "seconds": 30},
    "webhook_create": {"count": 2, "seconds": 30},
}

BACKUP_ENABLED = True
BACKUP_MAX_ICONS = 10
BACKUP_MAX_BANNERS = 10
PERIODIC_BACKUP_ENABLED = True
PERIODIC_BACKUP_HOURS = 6

STATS_ENABLED = False
STATS_UPDATE_MINUTES = 10

WELCOME_CARD_ENABLED = False
WELCOME_CARD_SIZE = (900, 300)
WELCOME_CARD_BG_COLOR = (18, 18, 18)
WELCOME_CARD_ACCENT = (0, 122, 61)
WELCOME_CARD_TITLE = "WELCOME TO THE KINGDOM"
WELCOME_CARD_SUBTITLE = "Member #{count}"

ROLE_NOTIFY_ENABLED = True
ROLE_NOTIFY_IGNORE = ["متوقف", "jail", "التوقيف", "quarantine"]

RATE_LIMITS = {"تذكير": {"max": 3, "window": 60}}