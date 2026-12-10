import os
import re
import time
import asyncio
import random
import sqlite3
import logging
from datetime import datetime, timezone, timedelta

import aiohttp

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ChatPermissions, InputMediaPhoto, LabeledPrice,
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, PreCheckoutQueryHandler, ContextTypes, filters,
)

# ==========================================
# CONFIG
# ==========================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OWNER_ID = 7783222972

JELLEE_API_KEY = os.getenv("JELLEE_API_KEY")
JELLEE_URL = "https://api.jellee.chat/v1/chat/completions"
JELLEE_MODEL = "deepseek-flash"
AI_CONTEXT_LIMIT = 50

COOLDOWN = 2 * 60 * 60
COOLDOWN_VIP = 1 * 60 * 60
DATABASE = "gardenview.db"

REP_COOLDOWN = 5 * 60
REP_MAX = 100
REP_START = 10

MSK = timezone(timedelta(hours=3))

PLUS_PRICE_ICHOR = 50
PLUS_PRICE_STARS = 30
PLUS_DAYS = 30

HANDLER_PRICE_ICHOR = 25
HANDLER_PRICE_STARS = 15
HANDLER_DAYS = 30

ICHORLING_PRICE = 75
ICHORLING_INCOME_MIN = 15
ICHORLING_INCOME_MAX = 33
ICHORLING_INCOME_MIN_SEC = 6 * 3600
ICHORLING_INCOME_MAX_SEC = 11 * 3600
ICHORLING_ACTION_CD = 15 * 60
ICHORLING_XP_PER_ACTION = (5, 10)
ICHORLING_XP_PER_LEVEL = 500

GOSSIP_COOLDOWN = 5 * 60

STAR_PACKS = {7: 5, 30: 20, 75: 50, 120: 80}
STARS_CURRENCY = "XTR"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ==========================================
# DATABASE
# ==========================================

db = sqlite3.connect(DATABASE, check_same_thread=False)
db.row_factory = sqlite3.Row

db.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    tapes INTEGER DEFAULT 0,
    toys INTEGER DEFAULT 0,
    ichor INTEGER DEFAULT 0,
    role TEXT DEFAULT 'Участник',
    last_tapes INTEGER DEFAULT 0,
    reputation INTEGER DEFAULT 10,
    last_rep INTEGER DEFAULT 0,
    warns INTEGER DEFAULT 0,
    nickname TEXT,
    pronouns TEXT,
    bio TEXT,
    partner_id INTEGER DEFAULT 0,
    relationship_since INTEGER DEFAULT 0,
    photo1 TEXT, photo2 TEXT, photo3 TEXT, photo4 TEXT, photo5 TEXT,
    plus_until INTEGER DEFAULT 0,
    status TEXT, status_emoji TEXT,
    farm_boost_until INTEGER DEFAULT 0,
    farm_x3_until INTEGER DEFAULT 0,
    msg_counter INTEGER DEFAULT 0,
    toys_today INTEGER DEFAULT 0,
    toys_day TEXT,
    advent_last TEXT,
    total_msgs INTEGER DEFAULT 0,
    daily_msgs INTEGER DEFAULT 0,
    daily_day TEXT,
    last_gossip INTEGER DEFAULT 0,
    ichorling_last_action INTEGER DEFAULT 0,
    certificate_until INTEGER DEFAULT 0,
    last_ichorling_income INTEGER DEFAULT 0
)
""")

db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
db.execute("""
CREATE TABLE IF NOT EXISTS punishments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, admin_id INTEGER, type TEXT,
    duration INTEGER, reason TEXT, created_at INTEGER, expires_at INTEGER
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS user_statuses (
    user_id INTEGER, status_name TEXT, status_emoji TEXT,
    acquired_at INTEGER,
    PRIMARY KEY (user_id, status_name)
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id INTEGER, title TEXT, description TEXT, banner_file_id TEXT,
    button_text TEXT DEFAULT 'УЧАСТВУЮ', button_color TEXT DEFAULT '⚪',
    end_type TEXT, end_time INTEGER DEFAULT 0, end_count INTEGER DEFAULT 0,
    entry_type TEXT DEFAULT 'free', ticket_price INTEGER DEFAULT 0,
    ticket_max INTEGER DEFAULT 0, chat_id INTEGER DEFAULT 0,
    message_id INTEGER DEFAULT 0, status TEXT DEFAULT 'draft',
    created_at INTEGER, winner_id INTEGER DEFAULT 0,
    thread_id INTEGER DEFAULT 0
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS giveaway_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    giveaway_id INTEGER, user_id INTEGER, tickets INTEGER DEFAULT 1,
    created_at INTEGER
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS shop_stock (
    slot INTEGER PRIMARY KEY,
    status_name TEXT, status_emoji TEXT, price INTEGER,
    is_limited INTEGER DEFAULT 0, available_until INTEGER DEFAULT 0
)
""")
db.execute("CREATE TABLE IF NOT EXISTS shop_meta (key TEXT PRIMARY KEY, value TEXT)")
db.execute("""
CREATE TABLE IF NOT EXISTS giftshop_stock (
    slot INTEGER PRIMARY KEY,
    status_name TEXT, status_emoji TEXT, price INTEGER, is_status INTEGER DEFAULT 1
)
""")
db.execute("CREATE TABLE IF NOT EXISTS giftshop_meta (key TEXT PRIMARY KEY, value TEXT)")
db.execute("""
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT, deal_type TEXT, target TEXT, price INTEGER, currency TEXT,
    expires_at INTEGER DEFAULT 0, created_at INTEGER DEFAULT 0, active INTEGER DEFAULT 1
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS ichorlings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, name TEXT, level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0,
    equipped INTEGER DEFAULT 0, created_at INTEGER, last_income INTEGER DEFAULT 0
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS star_payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, payload TEXT, amount INTEGER, currency TEXT,
    telegram_payment_charge_id TEXT, provider_payment_charge_id TEXT,
    created_at INTEGER
)
""")
db.execute("""
CREATE TABLE IF NOT EXISTS chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER, user_id INTEGER, username TEXT, text TEXT, created_at INTEGER
)
""")
db.execute("CREATE INDEX IF NOT EXISTS idx_chat_history_chat ON chat_history(chat_id, id)")
db.commit()

existing_cols = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
migrations = {
    "toys": "INTEGER DEFAULT 0",
    "ichor": "INTEGER DEFAULT 0",
    "reputation": "INTEGER DEFAULT 10",
    "last_rep": "INTEGER DEFAULT 0",
    "warns": "INTEGER DEFAULT 0",
    "nickname": "TEXT", "pronouns": "TEXT", "bio": "TEXT",
    "partner_id": "INTEGER DEFAULT 0",
    "relationship_since": "INTEGER DEFAULT 0",
    "photo1": "TEXT", "photo2": "TEXT", "photo3": "TEXT",
    "photo4": "TEXT", "photo5": "TEXT",
    "plus_until": "INTEGER DEFAULT 0",
    "status": "TEXT", "status_emoji": "TEXT",
    "farm_boost_until": "INTEGER DEFAULT 0",
    "farm_x3_until": "INTEGER DEFAULT 0",
    "msg_counter": "INTEGER DEFAULT 0",
    "toys_today": "INTEGER DEFAULT 0",
    "toys_day": "TEXT", "advent_last": "TEXT",
    "total_msgs": "INTEGER DEFAULT 0",
    "daily_msgs": "INTEGER DEFAULT 0",
    "daily_day": "TEXT",
    "last_gossip": "INTEGER DEFAULT 0",
    "ichorling_last_action": "INTEGER DEFAULT 0",
    "certificate_until": "INTEGER DEFAULT 0",
    "last_ichorling_income": "INTEGER DEFAULT 0",
}
for col, decl in migrations.items():
    if col not in existing_cols:
        db.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
db.commit()

try:
    old_cols = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
    if "premium_until" in old_cols:
        db.execute("UPDATE users SET plus_until = premium_until WHERE premium_until > plus_until")
        db.commit()
except Exception as e:
    logger.warning(f"premium migration: {e}")


def register_user(user):
    db.execute("""
        INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            username = excluded.username, first_name = excluded.first_name
    """, (user.id, user.username, user.first_name))
    db.commit()


def get_user(user):
    register_user(user)
    return db.execute("SELECT * FROM users WHERE user_id = ?", (user.id,)).fetchone()


def get_user_by_id(uid):
    return db.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()


def display_name(r):
    if isinstance(r, sqlite3.Row):
        u, f = r["username"], r["first_name"]
    else:
        u, f = r.username, r.first_name
    return f"@{u}" if u else (f or "тун")


def is_admin(uid):
    return uid == OWNER_ID


def has_plus(row):
    return (row["plus_until"] or 0) > int(time.time())


def has_certificate(row):
    return (row["certificate_until"] or 0) > int(time.time())


# ==========================================
# HELPERS
# ==========================================

DURATION_RE = re.compile(r"^(\d+)([мчдmhd])$", re.IGNORECASE)
DURATION_MULT = {"м": 60, "m": 60, "ч": 3600, "h": 3600, "д": 86400, "d": 86400}


def parse_duration(text):
    m = DURATION_RE.match(text.strip())
    if not m: return None
    return int(m.group(1)) * DURATION_MULT[m.group(2).lower()]


def fmt_duration(seconds):
    if seconds <= 0: return "0м"
    d, h, mi = seconds // 86400, (seconds % 86400) // 3600, (seconds % 3600) // 60
    parts = []
    if d: parts.append(f"{d}д")
    if h: parts.append(f"{h}ч")
    if mi and not d: parts.append(f"{mi}м")
    return " ".join(parts) or "0м"


def fmt_duration_hm(seconds):
    if seconds < 0: seconds = 0
    h = seconds // 3600
    m = (seconds % 3600) // 60
    return f"{h} ч. {m:02d} мин."


def fmt_relationship(seconds):
    if seconds <= 0: return "0ч"
    MONTH, DAY, HOUR = 30*86400, 86400, 3600
    months = seconds // MONTH
    rem = seconds % MONTH
    days = rem // DAY
    rem %= DAY
    hours = rem // HOUR
    if months:
        tail = []
        if days: tail.append(f"{days}дн")
        if hours: tail.append(f"{hours}ч")
        return f"{months} мес, " + " ".join(tail) if tail else f"{months} мес"
    parts = []
    if days: parts.append(f"{days}дн")
    if hours: parts.append(f"{hours}ч")
    return " ".join(parts) or "0ч"


def now_msk():
    return datetime.now(MSK)


# ==========================================
# AI
# ==========================================

def save_message(chat_id, user, text):
    if not text or len(text) > 2000:
        return
    db.execute(
        "INSERT INTO chat_history (chat_id, user_id, username, text, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (chat_id, user.id, user.username or user.first_name, text, int(time.time())),
    )
    db.commit()


def get_context(chat_id, limit=AI_CONTEXT_LIMIT):
    rows = db.execute(
        "SELECT username, text FROM chat_history WHERE chat_id=? ORDER BY id DESC LIMIT ?",
        (chat_id, limit),
    ).fetchall()
    rows = list(reversed(rows))
    return [{"role": "user", "content": f"{r['username']}: {r['text']}"} for r in rows]


async def ask_ai(chat_id, user_query: str) -> str:
    if not JELLEE_API_KEY:
        return "❌ API-ключ не настроен. Добавь JELLEE_API_KEY в переменные."
    messages = get_context(chat_id)
    messages.append({"role": "user", "content": user_query})
    payload = {"model": JELLEE_MODEL, "messages": messages}
    headers = {
        "Authorization": f"Bearer {JELLEE_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(JELLEE_URL, json=payload, headers=headers, timeout=60) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.warning(f"AI error {resp.status}: {body[:300]}")
                    return f"❌ Ошибка ИИ ({resp.status})."
                data = await resp.json()
                return data["choices"][0]["message"]["content"]
    except Exception as e:
        logger.warning(f"AI request error: {e}")
        return "❌ Не удалось связаться с ИИ."


async def ai_cmd(update, context):
    user = update.effective_user
    msg = update.effective_message
    register_user(user)
    query = (msg.text or "").strip()
    parts = query.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await msg.reply_text("🤖 Использование: /ai Твой вопрос")
        return
    question = parts[1].strip()
    await context.bot.send_chat_action(chat_id=msg.chat_id, action="typing")
    answer = await ask_ai(msg.chat_id, question)
    await msg.reply_text(answer[:4000])


async def aiconversator_cmd(update, context):
    user = update.effective_user
    if not is_admin(user.id): return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text("❌ Только в ЛС.")
        return
    total = db.execute("SELECT COUNT(*) c FROM chat_history").fetchone()["c"]
    chats = db.execute(
        "SELECT chat_id, COUNT(*) c, MAX(created_at) last FROM chat_history GROUP BY chat_id ORDER BY c DESC LIMIT 10"
    ).fetchall()
    lines = [f"🧠 Контекст ИИ\n\n📊 Всего сообщений в памяти: {total}\n"]
    if not chats:
        lines.append("Пока пусто.")
    else:
        lines.append("Чаты:")
        for c in chats:
            dt = datetime.fromtimestamp(c["last"], MSK).strftime("%d.%m %H:%M")
            lines.append(f"• chat_id={c['chat_id']} — {c['c']} сообщ. (последнее {dt})")
        lines.append("\nПоследние сообщения:")
        for c in chats[:3]:
            recent = db.execute(
                "SELECT username, text FROM chat_history WHERE chat_id=? ORDER BY id DESC LIMIT 5",
                (c["chat_id"],),
            ).fetchall()
            lines.append(f"\n— chat_id={c['chat_id']}:")
            for r in reversed(recent):
                t = (r["text"] or "")[:80]
                lines.append(f"  {r['username']}: {t}")
    await update.effective_message.reply_text("\n".join(lines)[:4000])


# ==========================================
# GOSSIP / RP / STATUS
# ==========================================

GOSSIP_DIALOGS = [
    "Между Карасем и Страусом что-то есть… Или это просто флирт? Никто не знает.",
    "Меня пугает через чур разумное поведение Чертополоха… Он слишком много размышляет!",
    "Между Женой Дайла и Табуреткой был очень сильный конфликт. Мы предпочитаем молчать об этом..",
    "Вергилий называет всех солнцем. Интересно, он правда всех так ценит, или это его стиль общения?",
    "Перл так много шутил, что само верховное правительство попросило его быть… Ну, тише..?",
    "Фобия занимается созданием стикеров. Весь гарденвью ценит ее творчество!",
    "Табуретка имеет свой чат по забегам в это место… Она бесстрашная?",
    "Карась любит рисовать. Страус следует его примеру, однако у него не так хорошо получается. По крайней мере, он так думает… И я тоже..",
    "Меня задорит тот факт, что Страус и Карась — оба виды животных. Хоть мы и не поддерживаем зоофилию, однако…",
    "Художничек существует… Где-то… Там.",
    "Шиншиллочник любит большие компании в Гарденвью! Ну, как мне кажется..",
    "Диода и Ламент имеют искринку в ролиплее между друг другом. Они очень верные друзья!",
    "Ламент слишком удачлив. Фортуна на его стороне",
]


async def gossip_cmd(update, context):
    user = update.effective_user
    register_user(user)
    row = get_user(user)
    now = int(time.time())
    remaining = GOSSIP_COOLDOWN - (now - (row["last_gossip"] or 0))
    if remaining > 0:
        await update.effective_message.reply_text(
            f"🗣️ Следующая сплетня через {fmt_duration(remaining)}."
        )
        return
    db.execute("UPDATE users SET last_gossip=? WHERE user_id=?", (now, user.id))
    db.commit()
    await update.effective_message.reply_text(f"🗣️ {random.choice(GOSSIP_DIALOGS)}")


RP_ACTIONS = {
    "поцеловать": "поцеловал(а)", "обнять": "обнял(а)",
    "чмокнуть": "чмокнул(а)", "ударить": "ударил(а)",
    "убить": "убил(а)", "заняться сексом": "занялся(ась) сексом с",
    "погладить": "погладил(а)", "лизнуть": "лизнул(а)",
    "укусить": "укусил(а)", "шлёпнуть": "шлёпнул(а)",
    "приобнять": "приобнял(а)", "пнуть": "пнул(а)",
    "пощекотать": "пощекотал(а)", "помахать": "помахал(а) рукой",
}


async def rp_handler(update, context, action):
    msg = update.effective_message
    user = update.effective_user
    register_user(user)
    target_row = None
    if msg.reply_to_message and msg.reply_to_message.from_user:
        tu = msg.reply_to_message.from_user
        if not tu.is_bot and tu.id != user.id:
            target_row = get_user(tu)
    else:
        text = (msg.text or "").strip()
        parts = text.split(maxsplit=1)
        if len(parts) >= 2 and parts[1].strip().startswith("@"):
            uname = parts[1].strip().lstrip("@").split()[0].lower()
            row = db.execute("SELECT * FROM users WHERE LOWER(username)=?", (uname,)).fetchone()
            if row and row["user_id"] != user.id:
                target_row = row
    if not target_row:
        await msg.reply_text(
            "❌ Ответь на сообщение участника или укажи @username.\n"
            f"Пример: {action} @username"
        )
        return
    await msg.reply_text(f"{display_name(user)} {RP_ACTIONS[action]} {display_name(target_row)}")


STATUS_CATALOG = [
    ("ЗВЕЗДНАЯ КОМАНДА", "💫", 0, False),
    ("ТЕЛЕШОУ!", "📺", 125, False),
    ("РАДУГА-ТАЙМ", "🌈", 600, True),
    ("ЗАЖИГАТЕЛЬ", "🔥", 125, False),
    ("ДЕНДИ-ЛЕПЕСТОК", "🌸", 125, False),
    ("ФЛАТТЕР-ШАЙ", "🦋", 125, False),
    ("ТРЕВОЖНЫЙ ЗНАК", "🚨", 125, False),
    ("ПОКОРИТЕЛЬ БЛЭКАУТОВ", "🕯️", 125, False),
    ("САМА НЕЖНОСТЬ", "🎀", 125, False),
    ("ОБНИМАТЕЛЬ", "🫂", 125, False),
    ("ИССЛЕДОВАТЕЛЬ", "🔎", 125, False),
    ("БУНТУЮЩИЙ", "🫯", 125, False),
    ("МЕНЯЮ МАСКИ", "🎭", 125, False),
    ("ГОТОВЫЙ К ОБЩЕНИЮ", "💬", 125, False),
    ("НЕНАВИЖУ ВЕСЕЛЬЕ!", "❌", 125, False),
    ("ГРОМООТВОД", "⚡️", 125, False),
    ("БЕЗДЕЛУШКА", "🪆", 0, False),
    ("ИСПОРЧЕННЫЙ ПОДАРОК", "💣", 0, False),
    ("ИДЕАЛЬНОЕ РОЖДЕСТВО", "🎄", 0, False),
    ("НОВЫЙ 2027", "❄️", 0, False),
    ("ПРЕДСКАЗАТЕЛЬ", "🥠", 25, False),
    ("ИМБИРНАЯ ПЕЧЕНЬКА", "🍪", 50, False),
    ("ЛЕДОВИТЫЙ", "🧊", 50, False),
    ("ТУСОВЩИК", "🎊", 50, False),
    ("ИХОРЛИНГЕР", "👁️‍🗨️", 0, False),
]
STATUS_BY_NAME = {s[0]: s for s in STATUS_CATALOG}
RAINBOW_DEADLINE = int(datetime(2026, 12, 10, 9, 0, tzinfo=MSK).timestamp())


def user_owns_status(uid, name):
    return db.execute(
        "SELECT 1 FROM user_statuses WHERE user_id=? AND status_name=?", (uid, name)
    ).fetchone() is not None


def grant_status(uid, name):
    s = STATUS_BY_NAME.get(name)
    if not s: return False
    db.execute(
        "INSERT OR IGNORE INTO user_statuses (user_id, status_name, status_emoji, acquired_at) "
        "VALUES (?, ?, ?, ?)",
        (uid, name, s[1], int(time.time())),
    )
    db.commit()
    return True


def set_active_status(uid, name):
    s = STATUS_BY_NAME.get(name)
    if not s: return False
    db.execute("UPDATE users SET status=?, status_emoji=? WHERE user_id=?", (name, s[1], uid))
    db.commit()
    return True


def clear_active_status(uid):
    db.execute("UPDATE users SET status=NULL, status_emoji=NULL WHERE user_id=?", (uid,))
    db.commit()


# ==========================================
# START / WELCOME / RULES / TAPES
# ==========================================

async def start(update, context):
    user = update.effective_user
    register_user(user)
    args = context.args or []
    if args and args[0].lower() in ("edit", "edit_profile", "профиль"):
        await update.effective_message.reply_text(
            "✏️ Редактирование профиля\n\nВыбери, что хочешь изменить.",
            reply_markup=edit_menu_kb(),
        )
        return
    if args and args[0].lower() in ("statuses", "статусы"):
        await statuses_cmd(update, context); return
    if args and args[0].lower() in ("ichorlings", "ихорлинги"):
        await ichorlings_cmd(update, context); return
    await update.effective_message.reply_text(
        f"🌼 Привет, {user.first_name}!\n\n"
        "Я Дэнди, рад видеть тебя в Gardenview Roleplay!\n\n"
        "📜 правила\n"
        "🎞️ ферма / фарм — кассеты\n"
        "👤 мой профиль — свой профиль\n"
        "👤 профиль @username — чужой профиль\n"
        "✏️ редактировать профиль — ЛС\n"
        "🌟 мои статусы — статусы (ЛС)\n"
        "🖤 мои ихорлинги — питомцы\n"
        "🗣️ сплетня — случайная сплетня\n"
        "🤖 /ai — задать вопрос ИИ\n"
        "💐 отношения / 💔 развод\n"
        "⭐ +реп (ответом)\n"
        "🛒 магазин / shop\n"
        "🎁 ивент / giftshop\n"
        "📅 адвент / advent\n"
        "🏆 топ вся / топ день\n\n"
        "Удачного пребывания в Gardenview!"
    )


async def welcome(update, context):
    for m in update.message.new_chat_members:
        if m.is_bot: continue
        register_user(m)
        await update.message.reply_text(
            f"🌼 Новый посетитель Gardenview!\n\nПривет, {m.first_name}!\n"
            "Я Дэнди, добро пожаловать в мой сад!\n\n📜 правила"
        )


async def rules(update, context):
    r = db.execute("SELECT value FROM settings WHERE name='rules'").fetchone()
    if not r:
        await update.effective_message.reply_text("📜 Правила пока не установлены.")
        return
    await update.effective_message.reply_text(f"🌼 GARDENVIEW ROLEPLAY\n📜 Правила\n\n{r['value']}")


async def setrules(update, context):
    if update.effective_user.id != OWNER_ID: return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text("❌ Только в ЛС.")
        return
    parts = (update.effective_message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await update.effective_message.reply_text("Использование:\nsetrules Текст")
        return
    db.execute(
        "INSERT INTO settings (name,value) VALUES ('rules',?) "
        "ON CONFLICT(name) DO UPDATE SET value=excluded.value",
        (parts[1].strip(),),
    )
    db.commit()
    await update.effective_message.reply_text("🌼 Правила обновлены!")


async def tapes(update, context):
    user = update.effective_user
    data = get_user(user)
    now = int(time.time())
    plus = has_plus(data)
    base_cd = COOLDOWN_VIP if plus else COOLDOWN
    if (data["farm_boost_until"] or 0) > now:
        base_cd = 1800 if plus else 3600
    remaining = base_cd - (now - (data["last_tapes"] or 0))
    if remaining > 0:
        await update.effective_message.reply_text(
            f"🎞️ Ты уже собирал ферму!\n\n⏳ Следующий сбор через {fmt_duration_hm(remaining)}."
        )
        return
    base = random.randint(20, 32)
    if (data["farm_x3_until"] or 0) > now:
        base *= 3
    plus_bonus = int(base * 0.5) if plus else 0
    total = base + plus_bonus
    rep_gain = random.randint(1, 3)
    new_rep = min(REP_MAX, (data["reputation"] or 0) + rep_gain)
    toys_gain = random.randint(1, 4)
    db.execute(
        "UPDATE users SET tapes=tapes+?, last_tapes=?, reputation=?, toys=toys+? WHERE user_id=?",
        (total, now, new_rep, toys_gain, user.id),
    )
    db.commit()
    if plus:
        text = (
            f"📺 УСПЕШНО! Получено {base} 🎞️ кассет + 🎞️🌟 {plus_bonus} кассет (DANDY’S PLUS ×1.5)\n"
            f"🌟 Заработано {rep_gain} репутации за ферму!\n\n"
            f"ИТОГО: {total} 🎞️\n"
            f"🔴 +{toys_gain} игрушек\n\n"
            f"⏳ Следующий сбор будет доступен через {fmt_duration_hm(base_cd)}."
        )
    else:
        text = (
            f"📺 УСПЕШНО! Получено {total} 🎞️ кассет\n"
            f"🌟 Заработано {rep_gain} репутации за ферму!\n"
            f"🔴 +{toys_gain} игрушек\n\n"
            f"⏳ Следующий сбор будет доступен через {fmt_duration_hm(base_cd)}."
        )
    await update.effective_message.reply_text(text)


# ==========================================
# PROFILE / STATUSES / ICHORLINGS
# ==========================================

def get_profile_photos(row):
    photos = []
    for col in ("photo1", "photo2", "photo3", "photo4", "photo5"):
        v = row[col] if col in row.keys() else None
        if v: photos.append(v)
    return photos


def get_equipped_ichorlings(uid):
    return db.execute(
        "SELECT * FROM ichorlings WHERE user_id=? AND equipped=1 ORDER BY id", (uid,)
    ).fetchall()


def build_profile_text(row):
    uname = display_name(row)
    nick = row["nickname"]
    pron = row["pronouns"]
    bio = row["bio"]
    lines = ["🌼 GARDENVIEW | Личный кабинет", ""]
    if nick: lines.append(f"👤 {nick} ({uname})")
    else: lines.append(f"👤 {uname}")
    if row["status"] and row["status_emoji"]:
        lines.append(f"{row['status_emoji']} {row['status']}")
    if has_plus(row): lines.append("💎 ПЛЮСАНУТЫЙ ТУН")
    if pron: lines.append(f"🏳️ Местоимения: {pron}")
    if bio: lines.append(f"📝 {bio}")
    for ic in get_equipped_ichorlings(row["user_id"]):
        lines.append(f"👁️‍🗨️ {ic['name']} | ур. {ic['level']}")
    lines.append("")
    lines.append(f"🎞️ Кассеты: {row['tapes']}")
    lines.append(f"🔴 Игрушки: {row['toys'] or 0}")
    lines.append(f"🖤 ИХОР: {row['ichor'] or 0}")
    lines.append(f"⭐ Репутация: {row['reputation']}/{REP_MAX}")
    lines.append(f"⚠️ Варны: {row['warns']}/3")
    lines.append(f"📺 Роль: {row['role']}")
    lines.append(f"💬 Сообщений: {row['total_msgs'] or 0}")
    if has_plus(row):
        left = (row["plus_until"] or 0) - int(time.time())
        lines.append(f"💎 PLUS до: {datetime.fromtimestamp(row['plus_until'], MSK).strftime('%d.%m.%Y %H:%M')} (осталось {fmt_duration(left)})")
    if has_certificate(row):
        left = (row["certificate_until"] or 0) - int(time.time())
        lines.append(f"🎟️ Сертификат Хэндлера: {fmt_duration(left)}")
    if row["partner_id"]:
        p = get_user_by_id(row["partner_id"])
        if p:
            since = row["relationship_since"] or 0
            delta = max(0, int(time.time()) - since) if since else 0
            lines.append(f"💐 в отношениях с {display_name(p)} уже {fmt_relationship(delta)}")
    return "\n".join(lines)


def profile_keyboard(row, requester_id, in_group):
    if row["user_id"] != requester_id: return None
    if in_group:
        bu = get_bot_username()
        if bu:
            return InlineKeyboardMarkup([[InlineKeyboardButton(
                "✏️ Редактировать профиль", url=f"https://t.me/{bu}?start=edit")]])
        return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "✏️ Редактировать профиль", callback_data="edit_menu")]])


async def send_profile(update, target_row):
    text = build_profile_text(target_row)
    in_group = update.effective_chat.type != "private"
    kb = profile_keyboard(target_row, update.effective_user.id, in_group)
    photos = get_profile_photos(target_row)
    if photos:
        try:
            if len(photos) == 1:
                await update.effective_message.reply_photo(photo=photos[0], caption=text, reply_markup=kb)
            else:
                media = [InputMediaPhoto(media=photos[0], caption=text)]
                for p in photos[1:]:
                    media.append(InputMediaPhoto(media=p))
                await update.effective_message.reply_media_group(media=media)
                if kb:
                    await update.effective_message.reply_text("✏️", reply_markup=kb)
            return
        except Exception as e:
            logger.warning(f"profile photo error: {e}")
    await update.effective_message.reply_text(text, reply_markup=kb)


async def my_profile(update, context):
    user = update.effective_user
    data = get_user(user)
    await send_profile(update, data)


async def profile_cmd(update, context):
    msg = update.effective_message
    user = update.effective_user
    register_user(user)
    text = (msg.text or "").strip()
    parts = text.split(maxsplit=1)
    if len(parts) >= 2 and parts[1].strip().startswith("@"):
        uname = parts[1].strip().lstrip("@").lower()
        target = db.execute("SELECT * FROM users WHERE LOWER(username)=?", (uname,)).fetchone()
        if not target:
            await msg.reply_text("❌ Пользователь не найден.")
            return
        await send_profile(update, target)
        return
    if msg.reply_to_message and msg.reply_to_message.from_user:
        tu = msg.reply_to_message.from_user
        if tu.is_bot:
            await msg.reply_text("❌ Нельзя смотреть профиль бота.")
            return
        if tu.id == user.id:
            await send_profile(update, get_user(user))
            return
        await send_profile(update, get_user(tu))
        return
    await msg.reply_text("❌ Укажи @username или отправь это сообщение ответом!")


async def statuses_cmd(update, context):
    user = update.effective_user
    register_user(user)
    msg = update.effective_message
    if update.effective_chat.type != "private":
        bu = get_bot_username()
        if bu:
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("🌟 Перейти в ЛС", url=f"https://t.me/{bu}?start=statuses")
            ]])
            await msg.reply_text("🌟 Статусы можно менять только в личных сообщениях с ботом!", reply_markup=kb)
        else:
            await msg.reply_text("🌟 Статусы можно менять только в личных сообщениях с ботом!")
        return
    owned = db.execute(
        "SELECT status_name, status_emoji FROM user_statuses WHERE user_id=? ORDER BY acquired_at DESC",
        (user.id,),
    ).fetchall()
    row = get_user_by_id(user.id)
    active = row["status"] if row else None
    if not owned:
        await msg.reply_text("🌟 У тебя пока нет статусов.\n\nКупи их в магазине: /shop")
        return
    rows = []
    for s in owned:
        mark = "✅ " if s["status_name"] == active else ""
        rows.append([InlineKeyboardButton(
            f"{mark}{s['status_emoji']} {s['status_name']}",
            callback_data=f"edit:setstatus:{s['status_name']}")])
    if active:
        rows.append([InlineKeyboardButton("🚫 Снять статус", callback_data="edit:setstatus:__none__")])
    await msg.reply_text(
        f"🌟 Твои статусы (активный: {active or '—'}):\n\nНажми, чтобы установить.",
        reply_markup=InlineKeyboardMarkup(rows))


ICHORLING_VERBS = {
    "обнять": "обнял(а)", "погладить": "погладил(а)",
    "поцеловать": "поцеловал(а)", "покормить": "покормил(а)",
    "поиграть": "поиграл(а) с", "погулять": "погулял(а) с",
    "помыть": "помыл(а)", "чмокнуть": "чмокнул(а)",
    "пощекотать": "пощекотал(а)", "пнуть": "пнул(а)",
}


async def ichorlings_cmd(update, context):
    user = update.effective_user
    register_user(user)
    msg = update.effective_message
    if update.effective_chat.type != "private":
        bu = get_bot_username()
        if bu:
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("👁️‍🗨️ Перейти в ЛС", url=f"https://t.me/{bu}?start=ichorlings")
            ]])
            await msg.reply_text("👁️‍🗨️ Ихорлинги доступны только в личных сообщениях с ботом!", reply_markup=kb)
        else:
            await msg.reply_text("👁️‍🗨️ Ихорлинги доступны только в личных сообщениях с ботом!")
        return
    pets = db.execute("SELECT * FROM ichorlings WHERE user_id=? ORDER BY id", (user.id,)).fetchall()
    if not pets:
        await msg.reply_text("👁️‍🗨️ У тебя пока нет ихорлингов.\n\nКупи в магазине: /shop (страница 1)")
        return
    limit = 2 if has_certificate(get_user(user)) else 1
    equipped_count = sum(1 for p in pets if p["equipped"])
    lines = [f"👁️‍🗨️ ТВОИ ИХОРЛИНГИ ({equipped_count}/{limit} надеты)", ""]
    rows = []
    for p in pets:
        status = "✅ " if p["equipped"] else ""
        lines.append(f"{status}{p['name']} | ур. {p['level']} | XP: {p['xp']}/{ICHORLING_XP_PER_LEVEL}")
        label = f"{'✅ ' if p['equipped'] else ''}{p['name']} (ур.{p['level']})"
        rows.append([InlineKeyboardButton(label, callback_data=f"ich:toggle:{p['id']}")])
    await msg.reply_text(
        "\n".join(lines) + "\n\nНажми на питомца, чтобы надеть/снять.",
        reply_markup=InlineKeyboardMarkup(rows))


async def ichorlings_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if not data.startswith("ich:"): return await q.answer()
    if q.message.chat.type != "private": return await q.answer("Только в ЛС!", show_alert=True)
    parts = data.split(":")
    if len(parts) < 3: return await q.answer("Ошибка.", show_alert=True)
    action = parts[1]
    if action == "toggle":
        try: pet_id = int(parts[2])
        except: return await q.answer("Ошибка.", show_alert=True)
        pet = db.execute("SELECT * FROM ichorlings WHERE id=? AND user_id=?", (pet_id, q.from_user.id)).fetchone()
        if not pet: return await q.answer("Питомец не найден.", show_alert=True)
        if pet["equipped"]:
            db.execute("UPDATE ichorlings SET equipped=0 WHERE id=?", (pet_id,))
            db.commit()
            return await q.answer("Снят!")
        row = get_user_by_id(q.from_user.id)
        limit = 2 if has_certificate(row) else 1
        equipped = db.execute(
            "SELECT COUNT(*) c FROM ichorlings WHERE user_id=? AND equipped=1", (q.from_user.id,)
        ).fetchone()["c"]
        if equipped >= limit:
            return await q.answer(f"❌ Максимум {limit} питомцев. Купи сертификат!", show_alert=True)
        db.execute("UPDATE ichorlings SET equipped=1 WHERE id=?", (pet_id,))
        db.commit()
        return await q.answer("Надет!")
    if action == "name":
        try: pet_id = int(parts[2])
        except: return await q.answer("Ошибка.", show_alert=True)
        pet = db.execute("SELECT * FROM ichorlings WHERE id=? AND user_id=?", (pet_id, q.from_user.id)).fetchone()
        if not pet: return await q.answer("Питомец не найден.", show_alert=True)
        context.user_data["ich_naming"] = pet_id
        await q.answer()
        await q.message.reply_text("✏️ Отправь имя для питомца (до 20 символов):")
        return
    await q.answer()


async def ichorlings_text_input(update, context):
    pet_id = context.user_data.get("ich_naming")
    if not pet_id: return False
    if update.effective_chat.type != "private": return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    if not text: return False
    if len(text) > 20: text = text[:20]
    db.execute("UPDATE ichorlings SET name=? WHERE id=? AND user_id=?", (text, pet_id, update.effective_user.id))
    db.commit()
    context.user_data.pop("ich_naming", None)
    await msg.reply_text(f"✅ Питомец назван «{text}»!")
    return True


async def ichorling_action(update, context, verb):
    msg = update.effective_message
    user = update.effective_user
    register_user(user)
    row = get_user(user)
    pets = db.execute("SELECT * FROM ichorlings WHERE user_id=? AND equipped=1 ORDER BY id", (user.id,)).fetchall()
    if not pets:
        await msg.reply_text("👁️‍🗨️ У тебя нет надетого ихорлинга.")
        return
    now = int(time.time())
    remaining = ICHORLING_ACTION_CD - (now - (row["ichorling_last_action"] or 0))
    if remaining > 0:
        await msg.reply_text(f"⏳ Следующее действие через {fmt_duration(remaining)}.")
        return
    pet = pets[0]
    xp = random.randint(*ICHORLING_XP_PER_ACTION)
    new_xp = pet["xp"] + xp
    new_level = pet["level"]
    reward_text = ""
    if new_xp >= ICHORLING_XP_PER_LEVEL:
        new_xp -= ICHORLING_XP_PER_LEVEL
        new_level += 1
        if user_owns_status(user.id, "ИХОРЛИНГЕР"):
            reward = random.choice([("tapes", random.randint(25, 80))])
        else:
            reward = random.choice([("tapes", random.randint(25, 80)), ("status", "ИХОРЛИНГЕР")])
        if reward[0] == "tapes":
            db.execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (reward[1], user.id))
            reward_text = f"\n\n🎁 Уровень {new_level}! +{reward[1]} 🎞️ кассет!"
        else:
            grant_status(user.id, "ИХОРЛИНГЕР")
            reward_text = f"\n\n🎁 Уровень {new_level}! Получен статус 👁️‍🗨️ ИХОРЛИНГЕР!"
    db.execute("UPDATE ichorlings SET xp=?, level=? WHERE id=?", (new_xp, new_level, pet["id"]))
    db.execute("UPDATE users SET ichorling_last_action=? WHERE user_id=?", (now, user.id))
    db.commit()
    action_text = ICHORLING_VERBS.get(verb, f"{verb}л(а)")
    await msg.reply_text(
        f"{action_text[0].upper()}{action_text[1:]} 👁️‍🗨️ {pet['name']}!\n"
        f"+{xp} XP{reward_text}")


async def ichorling_action_wrapper(update, context):
    args = context.args or []
    if not args:
        await update.effective_message.reply_text(
            "❌ Использование: /ich обнять\nДоступно: " + ", ".join(ICHORLING_VERBS.keys()))
        return
    verb = args[0].strip().lower()
    if verb not in ICHORLING_VERBS:
        await update.effective_message.reply_text(
            "❌ Неизвестное действие. Доступно: " + ", ".join(ICHORLING_VERBS.keys()))
        return
    await ichorling_action(update, context, verb)


async def check_ichorling_income(context):
    now = int(time.time())
    rows = db.execute("SELECT * FROM ichorlings WHERE equipped=1").fetchall()
    for pet in rows:
        last = pet["last_income"] or pet["created_at"] or now
        if (now - last) >= ICHORLING_INCOME_MIN_SEC:
            interval = random.randint(ICHORLING_INCOME_MIN_SEC, ICHORLING_INCOME_MAX_SEC)
            if (now - last) >= interval:
                income = random.randint(ICHORLING_INCOME_MIN, ICHORLING_INCOME_MAX)
                db.execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (income, pet["user_id"]))
                db.execute("UPDATE ichorlings SET last_income=? WHERE id=?", (now, pet["id"]))
                db.commit()
                try:
                    await context.bot.send_message(
                        pet["user_id"],
                        f"👁️‍🗨️ {pet['name']} принес тебе {income} 🎞️ кассет!")
                except Exception: pass


# ==========================================
# SHOP
# ==========================================

SHOP_SLOTS = 3


def shop_meta_get(key):
    r = db.execute("SELECT value FROM shop_meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


def shop_meta_set(key, value):
    db.execute("INSERT INTO shop_meta (key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    db.commit()


def shop_rotate_if_needed():
    now = int(time.time())
    next_rot = int(shop_meta_get("next_rotation") or 0)
    if now < next_rot and db.execute("SELECT COUNT(*) c FROM shop_stock").fetchone()["c"] > 0:
        return
    common = [s for s in STATUS_CATALOG if s[2] == 125]
    random.shuffle(common)
    picks = common[:5]
    db.execute("DELETE FROM shop_stock")
    for i, (name, emoji, price, _) in enumerate(picks):
        db.execute(
            "INSERT INTO shop_stock (slot, status_name, status_emoji, price, is_limited, available_until) VALUES (?,?,?,?,0,0)",
            (i, name, emoji, price))
    now_dt = now_msk()
    target = now_dt.replace(hour=19, minute=0, second=0, microsecond=0)
    if now_dt >= target:
        target += timedelta(days=1)
    shop_meta_set("next_rotation", int(target.timestamp()))
    db.commit()


def limited_rainbow_active():
    return int(time.time()) < RAINBOW_DEADLINE


def active_deals():
    now = int(time.time())
    return db.execute(
        "SELECT * FROM deals WHERE active=1 AND (expires_at=0 OR expires_at>?) ORDER BY id DESC",
        (now,)).fetchall()


def currency_emoji(cur):
    return {"ichor": "🖤", "tapes": "🎞️", "ornaments": "🔴", "stars": "⭐"}.get(cur, "?")


def build_shop_page(page, row):
    now = int(time.time())
    if page == 1:
        lines = ["📺 ВИ-МАГАЗИН: Страница 1", ""]
        rows = []
        lines.append("👁️‍🗨️ ICHORLING BUDDY")
        lines.append(f"🖤 {ICHORLING_PRICE} ICHOR")
        lines.append("- Дает питомца Ихорлинга, подробнее ниже. Питомец навсегда")
        rows.append([InlineKeyboardButton(
            f"👁️‍🗨️ ICHORLING BUDDY ({ICHORLING_PRICE}🖤)",
            callback_data="shop:buy_ichorling")])
        lines.append("")
        deals = active_deals()
        if deals:
            lines.append("🔥 СПЕЦИАЛЬНЫЕ ПРЕДЛОЖЕНИЯ:")
            for d in deals:
                lines.append(f"{d['title']} — {d['price']} {currency_emoji(d['currency'])}")
                rows.append([InlineKeyboardButton(
                    f"{d['title']} ({d['price']} {currency_emoji(d['currency'])})",
                    callback_data=f"shop:buy_deal:{d['id']}")])
            lines.append("")
        else:
            lines.append("Пока нет специальных предложений.")
            lines.append("")
    elif page == 2:
        lines = ["📺 ВИ-МАГАЗИН: Страница 2", "", "🖤 ПРЕДЛОЖЕНИЯ", ""]
        rows = []
        for amount, stars in STAR_PACKS.items():
            lines.append(f"🖤 {amount} ICHOR — {stars} ⭐ телеграм")
            rows.append([InlineKeyboardButton(
                f"🖤 {amount} ICHOR — {stars}⭐",
                callback_data=f"shop:buy_ichor:{amount}")])
        lines.append("")
        lines.append("⭐ Оплата через Telegram Stars")
    elif page == 3:
        lines = ["📺 ВИ-МАГАЗИН: Страница 3", "", "🎨 СТАТУСЫ (ротация каждые 24ч):"]
        rows = []
        stock = db.execute("SELECT * FROM shop_stock ORDER BY slot").fetchall()
        for s in stock:
            lines.append(f"{s['status_emoji']} {s['status_name']} — {s['price']} 🎞️")
            rows.append([InlineKeyboardButton(
                f"{s['status_emoji']} {s['status_name']} ({s['price']}🎞️)",
                callback_data=f"shop:buy_status:{s['status_name']}")])
        nxt = int(shop_meta_get("next_rotation") or 0)
        if nxt:
            dt = datetime.fromtimestamp(nxt, MSK)
            lines.append(f"\n⏰ Ротация: {dt.strftime('%d.%m %H:%M')} МСК")
    elif page == 4:
        lines = ["📺 ВИ-МАГАЗИН: Страница 4", "", "💎 ПОДПИСКИ", ""]
        rows = []
        lines.append("💎 DANDY’S PLUS")
        lines.append(f"🖤 {PLUS_PRICE_ICHOR} ICHOR / {PLUS_PRICE_STARS} ⭐")
        lines.append("")
        lines.append("Действует 30 дней. Включает:")
        lines.append("- До пяти фотографий в профиле")
        lines.append("- VIP-Статус «💎 ПЛЮСАНУТЫЙ ТУН»")
        lines.append("- Ускоренный таймер фермы (1ч)")
        lines.append("- ×1.5 множитель кассет")
        lines.append("- Таймер +реп уменьшен вдвое")
        rows.append([InlineKeyboardButton(
            f"💎 DANDY’S PLUS ({PLUS_PRICE_ICHOR}🖤 / {PLUS_PRICE_STARS}⭐)",
            callback_data="shop:buy_plus")])
        lines.append("")
        lines.append("🎟️ GREAT HANDLER CERTIFICATE")
        lines.append(f"🖤 {HANDLER_PRICE_ICHOR} ICHOR / {HANDLER_PRICE_STARS} ⭐")
        lines.append("")
        lines.append("- Носить до 2 ихорлингов")
        lines.append("- Действует 30 дней")
        rows.append([InlineKeyboardButton(
            f"🎟️ СЕРТИФИКАТ ({HANDLER_PRICE_ICHOR}🖤 / {HANDLER_PRICE_STARS}⭐)",
            callback_data="shop:buy_handler")])
    else:
        return "Ошибка страницы.", None
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"shop:page:{page-1}"))
    if page < 4:
        nav.append(InlineKeyboardButton("➡️", callback_data=f"shop:page:{page+1}"))
    if nav:
        rows.append(nav)
    lines.append("")
    lines.append(f"🎞️ У тебя: {row['tapes']} | 🔴 {row['toys'] or 0} | 🖤 {row['ichor'] or 0}")
    return "\n".join(lines), InlineKeyboardMarkup(rows) if rows else None


async def shop_cmd(update, context):
    user = update.effective_user
    register_user(user)
    row = get_user(user)
    shop_rotate_if_needed()
    text, kb = build_shop_page(1, row)
    await update.effective_message.reply_text(text, reply_markup=kb)


async def shop_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if not data.startswith("shop:"): return await q.answer()
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    if action == "page":
        try: page = int(parts[2])
        except: return await q.answer("Ошибка.", show_alert=True)
        row = get_user(q.from_user)
        text, kb = build_shop_page(page, row)
        try: await q.edit_message_text(text, reply_markup=kb)
        except Exception: pass
        return await q.answer()
    if action == "buy_ichorling":
        row = get_user(q.from_user)
        if (row["ichor"] or 0) < ICHORLING_PRICE:
            return await q.answer(f"❌ Нужно {ICHORLING_PRICE} 🖤.", show_alert=True)
        db.execute("UPDATE users SET ichor=ichor-? WHERE user_id=?", (ICHORLING_PRICE, q.from_user.id))
        db.commit()
        db.execute(
            "INSERT INTO ichorlings (user_id, name, level, xp, equipped, created_at, last_income) "
            "VALUES (?, 'Безымянный', 1, 0, 0, ?, ?)",
            (q.from_user.id, int(time.time()), int(time.time())))
        db.commit()
        new_id = db.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        context.user_data["ich_naming"] = new_id
        await q.answer("Куплено!")
        try: await q.message.reply_text("👁️‍🗨️ Ихорлинг куплен! Отправь ему ИМЯ (до 20 символов):")
        except Exception: pass
        return
    if action == "buy_ichor":
        try: amount = int(parts[2])
        except: return await q.answer("Ошибка.", show_alert=True)
        stars = STAR_PACKS.get(amount)
        if not stars:
            return await q.answer("Такого пака нет.", show_alert=True)
        try:
            await context.bot.send_invoice(
                chat_id=q.from_user.id,
                title=f"🖤 {amount} ICHOR",
                description=f"Пак {amount} ИХОР для Gardenview Roleplay",
                payload=f"ichor:{amount}", provider_token="",
                currency=STARS_CURRENCY,
                prices=[LabeledPrice(label=f"{amount} ICHOR", amount=stars)])
            await q.answer("Счёт отправлен в ЛС!")
        except Exception as e:
            logger.warning(f"send_invoice error: {e}")
            await q.answer(f"❌ Не удалось выставить счёт: {e}", show_alert=True)
        return
    if action == "buy_status":
        name = parts[2] if len(parts) > 2 else ""
        s = STATUS_BY_NAME.get(name)
        if not s: return await q.answer("Статус не найден.", show_alert=True)
        row = get_user(q.from_user)
        if user_owns_status(q.from_user.id, name):
            set_active_status(q.from_user.id, name)
            return await q.answer("Активирован!", show_alert=True)
        if (row["tapes"] or 0) < s[2]:
            return await q.answer(f"❌ Нужно {s[2]} 🎞️.", show_alert=True)
        db.execute("UPDATE users SET tapes=tapes-? WHERE user_id=?", (s[2], q.from_user.id))
        db.commit()
        grant_status(q.from_user.id, name)
        set_active_status(q.from_user.id, name)
        await q.answer(f"✅ Куплен «{name}»!", show_alert=True)
        return
    if action == "buy_plus":
        row = get_user(q.from_user)
        if has_plus(row): return await q.answer("✅ У тебя уже есть PLUS!", show_alert=True)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🖤 {PLUS_PRICE_ICHOR} ICHOR", callback_data="shop:pay_plus:ichor")],
            [InlineKeyboardButton(f"⭐ {PLUS_PRICE_STARS} Stars", callback_data="shop:pay_plus:stars")]])
        await q.answer()
        try: await q.message.reply_text("💎 DANDY’S PLUS — выбери способ оплаты:", reply_markup=kb)
        except Exception: pass
        return
    if action == "pay_plus":
        method = parts[2] if len(parts) > 2 else ""
        row = get_user(q.from_user)
        if has_plus(row): return await q.answer("Уже есть PLUS.", show_alert=True)
        if method == "ichor":
            if (row["ichor"] or 0) < PLUS_PRICE_ICHOR:
                return await q.answer(f"❌ Нужно {PLUS_PRICE_ICHOR} 🖤.", show_alert=True)
            until = int(time.time()) + PLUS_DAYS * 86400
            db.execute("UPDATE users SET ichor=ichor-?, plus_until=? WHERE user_id=?",
                       (PLUS_PRICE_ICHOR, until, q.from_user.id))
            db.commit()
            return await q.answer("✅ PLUS активирован!", show_alert=True)
        if method == "stars":
            try:
                await context.bot.send_invoice(
                    chat_id=q.from_user.id,
                    title="💎 DANDY’S PLUS",
                    description=f"Подписка на {PLUS_DAYS} дней",
                    payload="plus", provider_token="",
                    currency=STARS_CURRENCY,
                    prices=[LabeledPrice(label="DANDY’S PLUS", amount=PLUS_PRICE_STARS)])
                await q.answer("Счёт отправлен в ЛС!")
            except Exception as e:
                await q.answer(f"❌ {e}", show_alert=True)
            return
        return
    if action == "buy_handler":
        row = get_user(q.from_user)
        if has_certificate(row): return await q.answer("✅ У тебя уже есть сертификат!", show_alert=True)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"🖤 {HANDLER_PRICE_ICHOR} ICHOR", callback_data="shop:pay_handler:ichor")],
            [InlineKeyboardButton(f"⭐ {HANDLER_PRICE_STARS} Stars", callback_data="shop:pay_handler:stars")]])
        await q.answer()
        try: await q.message.reply_text("🎟️ GREAT HANDLER CERTIFICATE — выбери способ оплаты:", reply_markup=kb)
        except Exception: pass
        return
    if action == "pay_handler":
        method = parts[2] if len(parts) > 2 else ""
        row = get_user(q.from_user)
        if has_certificate(row): return await q.answer("Уже есть.", show_alert=True)
        if method == "ichor":
            if (row["ichor"] or 0) < HANDLER_PRICE_ICHOR:
                return await q.answer(f"❌ Нужно {HANDLER_PRICE_ICHOR} 🖤.", show_alert=True)
            until = int(time.time()) + HANDLER_DAYS * 86400
            db.execute("UPDATE users SET ichor=ichor-?, certificate_until=? WHERE user_id=?",
                       (HANDLER_PRICE_ICHOR, until, q.from_user.id))
            db.commit()
            return await q.answer("✅ Сертификат активирован!", show_alert=True)
        if method == "stars":
            try:
                await context.bot.send_invoice(
                    chat_id=q.from_user.id,
                    title="🎟️ GREAT HANDLER CERTIFICATE",
                    description=f"Сертификат на {HANDLER_DAYS} дней",
                    payload="handler", provider_token="",
                    currency=STARS_CURRENCY,
                    prices=[LabeledPrice(label="Сертификат", amount=HANDLER_PRICE_STARS)])
                await q.answer("Счёт отправлен в ЛС!")
            except Exception as e:
                await q.answer(f"❌ {e}", show_alert=True)
            return
        return
    if action == "buy_deal":
        try: deal_id = int(parts[2])
        except: return await q.answer("Ошибка.", show_alert=True)
        deal = db.execute("SELECT * FROM deals WHERE id=? AND active=1", (deal_id,)).fetchone()
        if not deal: return await q.answer("Предложение неактивно.", show_alert=True)
        if deal["expires_at"] and deal["expires_at"] < int(time.time()):
            return await q.answer("Предложение истекло.", show_alert=True)
        row = get_user(q.from_user)
        cur, price = deal["currency"], deal["price"]
        if cur == "ichor" and (row["ichor"] or 0) < price:
            return await q.answer(f"❌ Нужно {price} 🖤.", show_alert=True)
        if cur == "tapes" and (row["tapes"] or 0) < price:
            return await q.answer(f"❌ Нужно {price} 🎞️.", show_alert=True)
        if cur == "ornaments" and (row["toys"] or 0) < price:
            return await q.answer(f"❌ Нужно {price} 🔴.", show_alert=True)
        if cur == "stars":
            try:
                await context.bot.send_invoice(
                    chat_id=q.from_user.id, title=f"🎁 {deal['title']}",
                    description="Специальное предложение",
                    payload=f"deal:{deal_id}", provider_token="",
                    currency=STARS_CURRENCY,
                    prices=[LabeledPrice(label=deal["title"], amount=price)])
                await q.answer("Счёт отправлен в ЛС!")
            except Exception as e:
                await q.answer(f"❌ {e}", show_alert=True)
            return
        if cur == "ichor":
            db.execute("UPDATE users SET ichor=ichor-? WHERE user_id=?", (price, q.from_user.id))
        elif cur == "tapes":
            db.execute("UPDATE users SET tapes=tapes-? WHERE user_id=?", (price, q.from_user.id))
        elif cur == "ornaments":
            db.execute("UPDATE users SET toys=toys-? WHERE user_id=?", (price, q.from_user.id))
        db.commit()
        target = deal["target"]
        if deal["deal_type"] == "status":
            grant_status(q.from_user.id, target)
            set_active_status(q.from_user.id, target)
        elif deal["deal_type"] == "ichor":
            try:
                amount = int(target)
                db.execute("UPDATE users SET ichor=ichor+? WHERE user_id=?", (amount, q.from_user.id))
                db.commit()
            except: pass
        elif deal["deal_type"] == "tapes":
            try:
                amount = int(target)
                db.execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (amount, q.from_user.id))
                db.commit()
            except: pass
        await q.answer("✅ Куплено!", show_alert=True)
        return
    await q.answer()


# ==========================================
# TELEGRAM STARS
# ==========================================

async def pre_checkout_handler(update, context):
    q = update.pre_checkout_query
    payload = q.invoice_payload
    valid = False
    if payload.startswith("ichor:"):
        try:
            amount = int(payload.split(":")[1])
            if amount in STAR_PACKS: valid = True
        except: pass
    elif payload in ("plus", "handler"):
        valid = True
    elif payload.startswith("deal:"):
        try:
            deal_id = int(payload.split(":")[1])
            deal = db.execute("SELECT * FROM deals WHERE id=? AND active=1", (deal_id,)).fetchone()
            if deal and deal["currency"] == "stars": valid = True
        except: pass
    if not valid:
        await q.answer(ok=False, error_message="Неизвестный товар.")
        return
    await q.answer(ok=True)


async def successful_payment_handler(update, context):
    msg = update.effective_message
    if not msg or not msg.successful_payment: return
    payment = msg.successful_payment
    user = update.effective_user
    register_user(user)
    payload = payment.invoice_payload
    charge_id = payment.telegram_payment_charge_id
    provider_id = payment.provider_payment_charge_id or ""
    amount_stars = payment.total_amount
    currency = payment.currency
    dup = db.execute(
        "SELECT 1 FROM star_payments WHERE telegram_payment_charge_id=?", (charge_id,)).fetchone()
    if dup: return
    db.execute("""
        INSERT INTO star_payments
        (user_id, payload, amount, currency, telegram_payment_charge_id, provider_payment_charge_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (user.id, payload, amount_stars, currency, charge_id, provider_id, int(time.time())))
    db.commit()
    if payload.startswith("ichor:"):
        try: amount = int(payload.split(":")[1])
        except: return
        db.execute("UPDATE users SET ichor=ichor+? WHERE user_id=?", (amount, user.id))
        db.commit()
        await msg.reply_text(f"✅ Оплата получена!\n\n🖤 +{amount} ИХОР зачислено.")
    elif payload == "plus":
        row = get_user(user)
        base = max(int(time.time()), row["plus_until"] or 0)
        until = base + PLUS_DAYS * 86400
        db.execute("UPDATE users SET plus_until=? WHERE user_id=?", (until, user.id))
        db.commit()
        await msg.reply_text(f"✅ DANDY’S PLUS активирован!\n\n💎 До: {datetime.fromtimestamp(until, MSK).strftime('%d.%m.%Y %H:%M')} МСК")
    elif payload == "handler":
        row = get_user(user)
        base = max(int(time.time()), row["certificate_until"] or 0)
        until = base + HANDLER_DAYS * 86400
        db.execute("UPDATE users SET certificate_until=? WHERE user_id=?", (until, user.id))
        db.commit()
        await msg.reply_text(f"✅ GREAT HANDLER CERTIFICATE активирован!\n\n🎟️ До: {datetime.fromtimestamp(until, MSK).strftime('%d.%m.%Y %H:%M')} МСК")
    elif payload.startswith("deal:"):
        try: deal_id = int(payload.split(":")[1])
        except: return
        deal = db.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()
        if not deal: return
        target = deal["target"]
        if deal["deal_type"] == "status":
            grant_status(user.id, target)
            set_active_status(user.id, target)
            await msg.reply_text(f"✅ Оплата получена! Статус «{target}» активирован.")
        elif deal["deal_type"] == "ichor":
            try:
                amount = int(target)
                db.execute("UPDATE users SET ichor=ichor+? WHERE user_id=?", (amount, user.id))
                db.commit()
                await msg.reply_text(f"✅ Оплата получена! +{amount} 🖤")
            except: pass
        elif deal["deal_type"] == "tapes":
            try:
                amount = int(target)
                db.execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (amount, user.id))
                db.commit()
                await msg.reply_text(f"✅ Оплата получена! +{amount} 🎞️")
            except: pass


# ==========================================
# SETDEAL / DELDEAL
# ==========================================

async def setdeal_cmd(update, context):
    user = update.effective_user
    if not is_admin(user.id): return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text("❌ Только в ЛС.")
        return
    context.user_data["deal_draft"] = {"creator": user.id}
    context.user_data["deal_state"] = "title"
    await update.effective_message.reply_text(
        "🎁 Создание предложения\n\nШаг 1/6 — НАЗВАНИЕ.\n\n/cancel — отменить.")


async def deal_text_input(update, context):
    state = context.user_data.get("deal_state")
    if not state: return False
    if update.effective_chat.type != "private": return False
    if not is_admin(update.effective_user.id): return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    if not text: return False
    draft = context.user_data.get("deal_draft")
    if not draft:
        context.user_data.pop("deal_state", None)
        return False
    if state == "title":
        draft["title"] = text[:80]
        context.user_data["deal_state"] = "deal_type"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🎨 Статус", callback_data="deal:type:status")],
            [InlineKeyboardButton("🖤 ИХОР", callback_data="deal:type:ichor")],
            [InlineKeyboardButton("🎞️ Кассеты", callback_data="deal:type:tapes")]])
        await msg.reply_text("✅ Название.\n\nШаг 2/6 — ТИП:", reply_markup=kb)
        return True
    if state == "target_status":
        if text not in STATUS_BY_NAME:
            await msg.reply_text("❌ Нет такого статуса.")
            return True
        draft["target"] = text
        context.user_data["deal_state"] = "price"
        await msg.reply_text("✅ Статус.\n\nШаг 4/6 — ЦЕНА (число):")
        return True
    if state == "target_ichor":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ Число > 0."); return True
        draft["target"] = str(int(text))
        context.user_data["deal_state"] = "price"
        await msg.reply_text("✅ Количество ИХОР.\n\nШаг 4/6 — ЦЕНА (число):")
        return True
    if state == "target_tapes":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ Число > 0."); return True
        draft["target"] = str(int(text))
        context.user_data["deal_state"] = "price"
        await msg.reply_text("✅ Количество кассет.\n\nШаг 4/6 — ЦЕНА (число):")
        return True
    if state == "price":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ Цена > 0."); return True
        draft["price"] = int(text)
        context.user_data["deal_state"] = "currency"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🖤 ICHOR", callback_data="deal:cur:ichor")],
            [InlineKeyboardButton("🎞️ TAPES", callback_data="deal:cur:tapes")],
            [InlineKeyboardButton("🔴 ORNAMENTS", callback_data="deal:cur:ornaments")],
            [InlineKeyboardButton("⭐ STARS", callback_data="deal:cur:stars")]])
        await msg.reply_text("✅ Цена.\n\nШаг 5/6 — ВАЛЮТА:", reply_markup=kb)
        return True
    if state == "duration":
        sec = parse_duration(text)
        if sec is None:
            await msg.reply_text("❌ Формат: 30м, 2ч, 1д, 7д."); return True
        draft["duration"] = sec
        expires = int(time.time()) + sec
        db.execute("""
            INSERT INTO deals (title, deal_type, target, price, currency, expires_at, created_at, active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        """, (draft["title"], draft["deal_type"], draft["target"], draft["price"],
              draft["currency"], expires, int(time.time())))
        db.commit()
        context.user_data.pop("deal_state", None)
        context.user_data.pop("deal_draft", None)
        await msg.reply_text(
            f"✅ Предложение создано!\n\n"
            f"📌 {draft['title']}\n"
            f"💰 {draft['price']} {currency_emoji(draft['currency'])}\n"
            f"⏳ До: {datetime.fromtimestamp(expires, MSK).strftime('%d.%m.%Y %H:%M')} МСК")
        return True
    return False


async def deal_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if not data.startswith("deal:"): return
    if not is_admin(q.from_user.id): return await q.answer("Только админ.", show_alert=True)
    if q.message.chat.type != "private": return await q.answer("Только в ЛС.", show_alert=True)
    draft = context.user_data.get("deal_draft")
    if not draft: return await q.answer("Черновик потерян.", show_alert=True)
    parts = data.split(":")
    action = parts[1]
    if action == "type":
        draft["deal_type"] = parts[2]
        if parts[2] == "status":
            rows = []
            for s in STATUS_CATALOG:
                if s[2] == 0 and s[0] != "ЗВЕЗДНАЯ КОМАНДА": continue
                rows.append([InlineKeyboardButton(f"{s[1]} {s[0]}", callback_data=f"deal:pickstatus:{s[0]}")])
            context.user_data["deal_state"] = "target_status"
            await q.answer()
            await q.message.reply_text("Выбери статус:", reply_markup=InlineKeyboardMarkup(rows) if rows else None)
        elif parts[2] == "ichor":
            context.user_data["deal_state"] = "target_ichor"
            await q.answer()
            await q.message.reply_text("Сколько ИХОР выдавать?")
        elif parts[2] == "tapes":
            context.user_data["deal_state"] = "target_tapes"
            await q.answer()
            await q.message.reply_text("Сколько кассет выдавать?")
        return
    if action == "pickstatus":
        name = parts[2]
        if name not in STATUS_BY_NAME: return await q.answer("Нет такого.", show_alert=True)
        draft["target"] = name
        context.user_data["deal_state"] = "price"
        await q.answer()
        await q.message.reply_text(f"✅ Статус: {name}\n\nШаг 4/6 — ЦЕНА:")
        return
    if action == "cur":
        draft["currency"] = parts[2]
        context.user_data["deal_state"] = "duration"
        await q.answer()
        await q.message.reply_text("✅ Валюта.\n\nШаг 6/6 — ВРЕМЯ (30м/2ч/1д/7д):")
        return
    await q.answer()


async def deldeal_cmd(update, context):
    user = update.effective_user
    if not is_admin(user.id): return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text("❌ Только в ЛС.")
        return
    deals = active_deals()
    if not deals:
        await update.effective_message.reply_text("Нет активных предложений.")
        return
    rows = [[InlineKeyboardButton(f"❌ {d['title']} ({d['price']} {currency_emoji(d['currency'])})",
             callback_data=f"deldeal:{d['id']}")] for d in deals]
    await update.effective_message.reply_text("Выбери для удаления:", reply_markup=InlineKeyboardMarkup(rows))


async def deldeal_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if not data.startswith("deldeal:"): return
    if not is_admin(q.from_user.id): return await q.answer()
    try: deal_id = int(data.split(":")[1])
    except: return await q.answer("Ошибка.", show_alert=True)
    db.execute("UPDATE deals SET active=0 WHERE id=?", (deal_id,))
    db.commit()
    await q.answer("Удалено!")
    try: await q.message.edit_text("✅ Предложение удалено.")
    except: pass


# ==========================================
# ROLE / ADM STATUS / REP / REL / TOP
# ==========================================

async def setrole(update, context):
    if not is_admin(update.effective_user.id): return
    msg = update.effective_message
    text = (msg.text or msg.caption or "").strip()
    lower = text.lower()
    if msg.reply_to_message and msg.reply_to_message.from_user:
        tu = msg.reply_to_message.from_user
        if tu.is_bot: return
        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await msg.reply_text("Использование (ответом):\nРоль РОЛЬ"); return
        role = parts[1].strip()
        register_user(tu)
        db.execute("UPDATE users SET role=? WHERE user_id=?", (role, tu.id))
        db.commit()
        await msg.reply_text(f"📺 Роль {display_name(tu)}: {role}")
        return
    if lower.startswith("/setrole"):
        args = text.split()[1:]
        if len(args) >= 2:
            uname = args[0].lstrip("@").lower()
            role = " ".join(args[1:])
            t = db.execute("SELECT user_id FROM users WHERE LOWER(username)=?", (uname,)).fetchone()
            if not t:
                await msg.reply_text("❌ Пользователь не найден."); return
            db.execute("UPDATE users SET role=? WHERE user_id=?", (role, t["user_id"]))
            db.commit()
            await msg.reply_text(f"📺 Роль @{uname}: {role}")
            return
    await msg.reply_text("Использование:\n• Ответом: Роль РОЛЬ\n• /setrole @username РОЛЬ")


async def give_adm_status(update, context):
    if not is_admin(update.effective_user.id): return
    msg = update.effective_message
    target_id = None
    if msg.reply_to_message and msg.reply_to_message.from_user:
        target_id = msg.reply_to_message.from_user.id
    else:
        args = (msg.text or "").split()[1:]
        if args and args[0].startswith("@"):
            uname = args[0].lstrip("@").lower()
            row = db.execute("SELECT user_id FROM users WHERE LOWER(username)=?", (uname,)).fetchone()
            if row: target_id = row["user_id"]
    if not target_id:
        await msg.reply_text("Использование: /GiveAdmStatus @username"); return
    grant_status(target_id, "ЗВЕЗДНАЯ КОМАНДА")
    set_active_status(target_id, "ЗВЕЗДНАЯ КОМАНДА")
    tr = get_user_by_id(target_id)
    await msg.reply_text(f"💫 Статус ЗВЕЗДНАЯ КОМАНДА выдан {display_name(tr) if tr else target_id}!")


async def reputation(update, context):
    msg = update.effective_message
    sender = update.effective_user
    register_user(sender)
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("⭐ Ответь «+реп» на сообщение другого участника."); return
    tu = msg.reply_to_message.from_user
    if tu.is_bot: return
    if tu.id == sender.id:
        await msg.reply_text("❌ Нельзя себе."); return
    tr = get_user(tu)
    sr = get_user(sender)
    now = int(time.time())
    cd = REP_COOLDOWN
    if has_plus(sr): cd = cd // 2
    rem = cd - (now - (sr["last_rep"] or 0))
    if rem > 0:
        await msg.reply_text(f"⏳ Следующий +реп через {fmt_duration(rem)}."); return
    new_rep = min(REP_MAX, (tr["reputation"] or 0) + 1)
    db.execute("UPDATE users SET reputation=? WHERE user_id=?", (new_rep, tu.id))
    db.execute("UPDATE users SET last_rep=? WHERE user_id=?", (now, sender.id))
    db.commit()
    await msg.reply_text(f"⭐ {display_name(tu)}: +1 реп ({new_rep}/{REP_MAX})")


async def relationships(update, context):
    msg = update.effective_message
    sender = update.effective_user
    sr = get_user(sender)
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("💐 Ответь «отношения» на сообщение участника."); return
    tu = msg.reply_to_message.from_user
    if tu.is_bot or tu.id == sender.id:
        await msg.reply_text("❌ Нельзя."); return
    tr = get_user(tu)
    if sr["partner_id"]:
        await msg.reply_text("❌ Ты уже в отношениях."); return
    if tr["partner_id"]:
        await msg.reply_text(f"❌ {display_name(tu)} уже в отношениях."); return
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Да", callback_data=f"rel_yes:{sender.id}:{tu.id}"),
        InlineKeyboardButton("❌ Нет", callback_data=f"rel_no:{sender.id}:{tu.id}")]])
    await msg.reply_text(
        f"💐 {display_name(sender)} предлагает отношения {display_name(tu)}!\n\n"
        f"{display_name(tu)}, согласен(на)?", reply_markup=kb)


async def relationship_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    try:
        parts = data.split(":")
        if len(parts) != 3: return await q.answer()
        kind, pid, tid = parts[0], int(parts[1]), int(parts[2])
    except (ValueError, IndexError):
        return await q.answer("Ошибка.", show_alert=True)
    if q.from_user.id != tid:
        return await q.answer("Не для тебя.", show_alert=True)
    proposer = get_user_by_id(pid)
    target = get_user_by_id(tid)
    if not proposer or not target:
        return await q.answer("Не найдено.", show_alert=True)
    if kind == "rel_yes":
        if proposer["partner_id"] or target["partner_id"]:
            await q.edit_message_text("❌ Кто-то уже в отношениях.")
            return await q.answer()
        now = int(time.time())
        db.execute("UPDATE users SET partner_id=?, relationship_since=? WHERE user_id=?", (tid, now, pid))
        db.execute("UPDATE users SET partner_id=?, relationship_since=? WHERE user_id=?", (pid, now, tid))
        db.commit()
        await q.edit_message_text(f"💐 {display_name(proposer)} и {display_name(target)} вместе! 🎉")
        await q.answer("Принято!")
    else:
        await q.edit_message_text("💔 Отклонено.")
        await q.answer("Ок")


async def breakup(update, context):
    msg = update.effective_message
    user = update.effective_user
    ur = get_user(user)
    if not ur["partner_id"]:
        await msg.reply_text("💔 Ты не в отношениях."); return
    partner = get_user_by_id(ur["partner_id"])
    since = ur["relationship_since"] or 0
    delta = max(0, int(time.time()) - since) if since else 0
    timer = fmt_relationship(delta) if since else "0ч"
    db.execute("UPDATE users SET partner_id=0, relationship_since=0 WHERE user_id=?", (user.id,))
    if partner:
        db.execute("UPDATE users SET partner_id=0, relationship_since=0 WHERE user_id=?", (partner["user_id"],))
    db.commit()
    if partner:
        await msg.reply_text(f"💔 {display_name(user)} и {display_name(partner)} расстались.\n💐 Длилось: {timer}")
    else:
        await msg.reply_text("💔 Отношения завершены.")


async def top_all(update, context):
    rows = db.execute("SELECT * FROM users WHERE total_msgs > 0 ORDER BY total_msgs DESC LIMIT 50").fetchall()
    if not rows:
        await update.effective_message.reply_text("🏆 Пока нет данных."); return
    lines = ["🏆 ТОП ВСЯ (за всё время)", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {display_name(r)} — {r['total_msgs']} соо")
    await update.effective_message.reply_text("\n".join(lines))


async def top_daily(update, context):
    today = now_msk().strftime("%Y-%m-%d")
    db.execute("UPDATE users SET daily_msgs=0, daily_day=? WHERE daily_day != ? OR daily_day IS NULL", (today, today))
    db.commit()
    rows = db.execute("SELECT * FROM users WHERE daily_msgs > 0 ORDER BY daily_msgs DESC LIMIT 50").fetchall()
    if not rows:
        await update.effective_message.reply_text("🏆 Сегодня пока нет сообщений."); return
    lines = ["🏆 ТОП ДЕНЬ (за сегодня)", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {display_name(r)} — {r['daily_msgs']} соо")
    await update.effective_message.reply_text("\n".join(lines))


# ==========================================
# EDIT PROFILE
# ==========================================

EDIT_FIELDS = {"nickname": "прозвище", "pronouns": "местоимения", "bio": "описание"}
BOT_USERNAME_CACHE = {"username": None}


def get_bot_username():
    return BOT_USERNAME_CACHE["username"]


async def cache_bot_username(app):
    me = await app.bot.get_me()
    BOT_USERNAME_CACHE["username"] = me.username


def edit_menu_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏷️ Прозвище", callback_data="edit:nickname")],
        [InlineKeyboardButton("🏳️ Местоимения", callback_data="edit:pronouns")],
        [InlineKeyboardButton("📝 Описание", callback_data="edit:bio")],
        [InlineKeyboardButton("🖼️ Добавить фото", callback_data="edit:photo")],
        [InlineKeyboardButton("🗑️ Удалить фото", callback_data="edit:delfoto")],
        [InlineKeyboardButton("🌟 Статусы", callback_data="edit:statuses")],
        [InlineKeyboardButton("❌ Закрыть", callback_data="edit:close")]])


async def edit_profile_command(update, context):
    user = update.effective_user
    register_user(user)
    msg = update.effective_message
    if update.effective_chat.type != "private":
        bu = get_bot_username()
        if bu:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(
                "✏️ Перейти в ЛС", url=f"https://t.me/{bu}?start=edit")]])
            await msg.reply_text("✏️ Начни редактировать профиль в личных сообщениях!", reply_markup=kb)
        else:
            await msg.reply_text("✏️ Начни редактировать профиль в личных сообщениях с ботом!")
        return
    await msg.reply_text("✏️ Редактирование профиля\n\nВыбери действие:", reply_markup=edit_menu_kb())


async def edit_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if data == "edit_menu":
        await q.message.reply_text("✏️ Редактирование профиля", reply_markup=edit_menu_kb())
        return await q.answer()
    if not data.startswith("edit:"):
        return await q.answer()
    if q.message.chat.type != "private":
        bu = get_bot_username()
        await q.answer("Только в ЛС!", show_alert=True)
        if bu:
            try:
                kb = InlineKeyboardMarkup([[InlineKeyboardButton(
                    "✏️ Перейти в ЛС", url=f"https://t.me/{bu}?start=edit")]])
                await q.message.reply_text("✏️ В ЛС!", reply_markup=kb)
            except Exception: pass
        return
    action = data.split(":", 1)[1]
    if action == "delfoto":
        row = get_user_by_id(q.from_user.id)
        if not row: return await q.answer("Ошибка.", show_alert=True)
        slots = [(i, f"photo{i}") for i in range(1, 6) if row[f"photo{i}"]]
        if not slots: return await q.answer("Нет фото.", show_alert=True)
        btns = [[InlineKeyboardButton(f"Удалить фото {i}", callback_data=f"edit:delfoto:{i}")] for i, _ in slots]
        btns.append([InlineKeyboardButton("↩️ Назад", callback_data="edit_menu")])
        await q.message.reply_text("🗑️ Какое фото удалить?", reply_markup=InlineKeyboardMarkup(btns))
        return await q.answer()
    if action.startswith("delfoto:"):
        try: slot = int(action.split(":", 1)[1])
        except: return await q.answer("Ошибка.", show_alert=True)
        if slot not in range(1, 6): return await q.answer("Ошибка.", show_alert=True)
        db.execute(f"UPDATE users SET photo{slot}=NULL WHERE user_id=?", (q.from_user.id,))
        db.commit()
        await q.answer(f"Фото {slot} удалено!")
        return
    if action == "statuses":
        owned = db.execute(
            "SELECT status_name, status_emoji FROM user_statuses WHERE user_id=? ORDER BY acquired_at DESC",
            (q.from_user.id,)).fetchall()
        row = get_user_by_id(q.from_user.id)
        active = row["status"] if row else None
        if not owned:
            await q.answer("Нет статусов.", show_alert=True); return
        rows = []
        for s in owned:
            mark = "✅ " if s["status_name"] == active else ""
            rows.append([InlineKeyboardButton(
                f"{mark}{s['status_emoji']} {s['status_name']}",
                callback_data=f"edit:setstatus:{s['status_name']}")])
        if active:
            rows.append([InlineKeyboardButton("🚫 Снять статус", callback_data="edit:setstatus:__none__")])
        rows.append([InlineKeyboardButton("↩️ Назад", callback_data="edit_menu")])
        await q.message.reply_text(f"🌟 Твои статусы (активный: {active or '—'}):", reply_markup=InlineKeyboardMarkup(rows))
        return await q.answer()
    if action.startswith("setstatus:"):
        name = action.split(":", 1)[1]
        if name == "__none__":
            clear_active_status(q.from_user.id); await q.answer("Снят!"); return
        if not user_owns_status(q.from_user.id, name):
            return await q.answer("Нет такого.", show_alert=True)
        set_active_status(q.from_user.id, name); await q.answer("Активирован!"); return
    if action == "close":
        try: await q.message.delete()
        except: pass
        return await q.answer()
    if action == "photo":
        context.user_data["awaiting_photo"] = True
        context.user_data["editing_field"] = None
        await q.answer()
        row = get_user_by_id(q.from_user.id)
        limit = 5 if has_plus(row) else 3
        await q.message.reply_text(f"🖼️ Отправь изображение (до {limit}).")
        return
    if action in EDIT_FIELDS:
        context.user_data["editing_field"] = action
        context.user_data["awaiting_photo"] = False
        await q.answer()
        await q.message.reply_text(f"✏️ Новое значение «{EDIT_FIELDS[action]}».\nДля очистки: «-».")
        return
    await q.answer()


async def edit_text_input(update, context):
    field = context.user_data.get("editing_field")
    if not field: return False
    if update.effective_chat.type != "private":
        context.user_data["editing_field"] = None; return False
    text = (update.effective_message.text or "").strip()
    if not text: return False
    value = None if text == "-" else text[:200]
    db.execute(f"UPDATE users SET {field}=? WHERE user_id=?", (value, update.effective_user.id))
    db.commit()
    context.user_data["editing_field"] = None
    await update.effective_message.reply_text(f"✅ «{EDIT_FIELDS[field]}» обновлено!")
    return True


async def edit_photo_input(update, context):
    if not context.user_data.get("awaiting_photo"): return
    if update.effective_chat.type != "private":
        context.user_data["awaiting_photo"] = False; return
    msg = update.effective_message
    if not msg.photo: return
    file_id = msg.photo[-1].file_id
    row = get_user_by_id(update.effective_user.id)
    if not row:
        register_user(update.effective_user)
        row = get_user_by_id(update.effective_user.id)
    limit = 5 if has_plus(row) else 3
    photos = [row[f"photo{i}"] for i in range(1, 6) if row[f"photo{i}"]]
    photos.append(file_id)
    if len(photos) > limit: photos = photos[-limit:]
    while len(photos) < 5: photos.append(None)
    db.execute(
        "UPDATE users SET photo1=?, photo2=?, photo3=?, photo4=?, photo5=? WHERE user_id=?",
        (photos[0], photos[1], photos[2], photos[3], photos[4], update.effective_user.id))
    db.commit()
    context.user_data["awaiting_photo"] = False
    await msg.reply_text(f"✅ Фото добавлено! ({sum(1 for p in photos if p)}/{limit})")


# ==========================================
# PUNISHMENTS
# ==========================================

PUNISHMENT_KEYWORDS = {"бан", "мут", "кик", "варн"}
PUNISHMENT_MAP = {"бан": "ban", "мут": "mute", "кик": "kick", "варн": "warn"}


async def punishment_handler(update, context):
    msg = update.effective_message
    sender = update.effective_user
    if not is_admin(sender.id): return
    text = (msg.text or msg.caption or "").strip()
    if not text: return
    first = text.split()[0].lower()
    if first not in PUNISHMENT_KEYWORDS: return
    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text("❌ Ответом на сообщение.\nФормат: бан/мут/кик/варн 3м [причина]"); return
    tu = msg.reply_to_message.from_user
    if tu.is_bot: return
    register_user(tu)
    tr = get_user(tu)
    parts = text.split(maxsplit=2)
    action = PUNISHMENT_MAP[parts[0].lower()]
    duration, reason = 0, None
    if action != "kick":
        if len(parts) < 2:
            await msg.reply_text(f"❌ {parts[0]} 3м/ч/д [причина]"); return
        duration = parse_duration(parts[1])
        if duration is None:
            await msg.reply_text("❌ Формат: 3м, 2ч, 1д"); return
        if len(parts) >= 3 and parts[2].strip(): reason = parts[2].strip()
    else:
        if len(parts) >= 2: reason = " ".join(parts[1:]).strip()
    now = int(time.time())
    expires_at = now + duration if duration else 0
    if action == "warn":
        nw = (tr["warns"] or 0) + 1
        if nw >= 3:
            nw = 0
            nr = max(0, (tr["reputation"] or 0) - 25)
            db.execute("UPDATE users SET warns=?, reputation=? WHERE user_id=?", (nw, nr, tu.id))
            db.commit()
            await msg.reply_text(f"⚠️ 3-й варн! {display_name(tu)}: реп -25 (теперь {nr}/{REP_MAX}).")
        else:
            db.execute("UPDATE users SET warns=? WHERE user_id=?", (nw, tu.id))
            db.commit()
            await msg.reply_text(f"⚠️ Варн {display_name(tu)} ({nw}/3).")
        db.execute("INSERT INTO punishments (user_id,admin_id,type,duration,reason,created_at,expires_at) VALUES (?,?,?,?,?,?,?)",
                   (tu.id, sender.id, action, duration, reason, now, expires_at))
        db.commit()
        return
    db.execute("INSERT INTO punishments (user_id,admin_id,type,duration,reason,created_at,expires_at) VALUES (?,?,?,?,?,?,?)",
               (tu.id, sender.id, action, duration, reason, now, expires_at))
    db.commit()
    label = {"ban": "🔨 Бан", "mute": "🔇 Мут", "kick": "👢 Кик"}[action]
    reason_text = f"\n📝 {reason}" if reason else ""
    duration_text = f"\n⏳ {fmt_duration(duration)}" if duration else ""
    try:
        if action == "kick":
            await update.effective_chat.ban_member(tu.id)
            await update.effective_chat.unban_member(tu.id)
        elif action == "ban":
            await update.effective_chat.ban_member(tu.id)
        elif action == "mute":
            await update.effective_chat.restrict_member(
                tu.id, permissions=ChatPermissions(can_send_messages=False), until_date=expires_at)
    except Exception as e:
        logger.warning(f"punish error: {e}")
        await msg.reply_text("⚠️ Не удалось применить."); return
    await msg.reply_text(f"{label} для {display_name(tu)}{duration_text}{reason_text}")


# ==========================================
# GIFTSHOP / ADVENT / NG
# ==========================================

GIFT_STATUSES = [("ПРЕДСКАЗАТЕЛЬ", "🥠", 25), ("ИМБИРНАЯ ПЕЧЕНЬКА", "🍪", 50),
                 ("ЛЕДОВИТЫЙ", "🧊", 50), ("ТУСОВЩИК", "🎊", 50)]


def giftshop_meta_get(key):
    r = db.execute("SELECT value FROM giftshop_meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


def giftshop_meta_set(key, value):
    db.execute("INSERT INTO giftshop_meta (key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    db.commit()


def giftshop_rotate_if_needed():
    now = int(time.time())
    next_rot = int(giftshop_meta_get("next_rotation") or 0)
    if now < next_rot and db.execute("SELECT COUNT(*) c FROM giftshop_stock").fetchone()["c"] > 0:
        return
    picks = random.sample(GIFT_STATUSES, 2)
    db.execute("DELETE FROM giftshop_stock")
    for i, (name, emoji, price) in enumerate(picks):
        db.execute("INSERT INTO giftshop_stock (slot, status_name, status_emoji, price, is_status) VALUES (?,?,?,?,1)",
                   (i, name, emoji, price))
    now_dt = now_msk()
    h = now_dt.hour
    if h < 7: target = now_dt.replace(hour=7, minute=0, second=0, microsecond=0)
    elif h < 19: target = now_dt.replace(hour=19, minute=0, second=0, microsecond=0)
    else: target = (now_dt + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
    giftshop_meta_set("next_rotation", int(target.timestamp()))
    db.commit()


async def giftshop_cmd(update, context):
    user = update.effective_user
    register_user(user)
    row = get_user(user)
    giftshop_rotate_if_needed()
    lines = ["🎁 МАГАЗИН ПОДАРКОВ", ""]
    kb_rows = []
    lines.append("🌟 Уникальные статусы (ротация 12ч):")
    stock = db.execute("SELECT * FROM giftshop_stock WHERE is_status=1 ORDER BY slot").fetchall()
    for s in stock:
        lines.append(f"{s['status_emoji']} {s['status_name']} — {s['price']} 🔴")
        kb_rows.append([InlineKeyboardButton(f"{s['status_emoji']} {s['status_name']} ({s['price']}🔴)",
                                             callback_data=f"gift_buy_status:{s['status_name']}")])
    lines.append("")
    lines.append("🎁 ПОДАРКИ")
    lines.append("🎁 1250 КАССЕТ — 500 🔴")
    kb_rows.append([InlineKeyboardButton("🎁 1250 КАССЕТ (500🔴)", callback_data="gift_buy_tapes")])
    lines.append("")
    lines.append(f"🔴 У тебя: {row['toys'] or 0}")
    await update.effective_message.reply_text("\n".join(lines),
        reply_markup=InlineKeyboardMarkup(kb_rows) if kb_rows else None)


async def giftshop_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if data.startswith("gift_buy_status:"):
        name = data.split(":", 1)[1]
        s = next((g for g in GIFT_STATUSES if g[0] == name), None)
        if not s: return await q.answer("Не найдено.", show_alert=True)
        row = get_user(q.from_user)
        if user_owns_status(q.from_user.id, name):
            set_active_status(q.from_user.id, name)
            return await q.answer("Активирован!", show_alert=True)
        if (row["toys"] or 0) < s[2]:
            return await q.answer(f"❌ {s[2]} 🔴.", show_alert=True)
        db.execute("UPDATE users SET toys=toys-? WHERE user_id=?", (s[2], q.from_user.id))
        db.commit()
        grant_status(q.from_user.id, name)
        set_active_status(q.from_user.id, name)
        await q.answer("✅ Куплено!", show_alert=True)
        return
    if data == "gift_buy_tapes":
        row = get_user(q.from_user)
        if (row["toys"] or 0) < 500:
            return await q.answer("❌ 500 🔴.", show_alert=True)
        context.user_data["gift_awaiting_target"] = True
        await q.answer()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⏭️ Себе", callback_data="gift_skip")]])
        await q.message.reply_text("🎁 Отправь @username получателя или нажми «Себе».", reply_markup=kb)
        return
    if data == "gift_skip":
        row = get_user(q.from_user)
        if (row["toys"] or 0) < 500:
            return await q.answer("❌ 500 🔴.", show_alert=True)
        db.execute("UPDATE users SET toys=toys-500, tapes=tapes+1250 WHERE user_id=?", (q.from_user.id,))
        db.commit()
        context.user_data["gift_awaiting_target"] = False
        return await q.answer("Получено!")
    await q.answer()


async def gift_target_input(update, context):
    if not context.user_data.get("gift_awaiting_target"): return False
    if update.effective_chat.type != "private": return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    if not text.startswith("@"): return False
    uname = text.lstrip("@").lower()
    target = db.execute("SELECT * FROM users WHERE LOWER(username)=?", (uname,)).fetchone()
    if not target:
        await msg.reply_text("❌ Не найден."); return True
    sender = get_user(update.effective_user)
    if (sender["toys"] or 0) < 500:
        await msg.reply_text("❌ 500 🔴.")
        context.user_data["gift_awaiting_target"] = False; return True
    db.execute("UPDATE users SET toys=toys-500 WHERE user_id=?", (update.effective_user.id,))
    db.execute("UPDATE users SET tapes=tapes+1250 WHERE user_id=?", (target["user_id"],))
    db.commit()
    context.user_data["gift_awaiting_target"] = False
    await msg.reply_text(f"🎁 Отправлено {display_name(target)}: 1250 🎞️!")
    try:
        await context.bot.send_message(target["user_id"],
            f"🎁 ВАМ ПОДАРОК! {display_name(sender)} отправил 1250 🎞️!")
    except Exception: pass
    return True


ADVENT = {
    3: ("toys", 50), 4: ("toys", 25), 5: ("status", "БЕЗДЕЛУШКА"),
    6: ("toys", 25), 7: ("boost", 24), 8: ("tapes", 100),
    9: ("toys", 25), 10: ("status", "ИСПОРЧЕННЫЙ ПОДАРОК"),
    11: ("boost", 24), 12: ("toys", 50), 13: ("rep", 5),
    14: ("toys", 50), 15: ("toys", 125), 16: ("tapes", 100),
    17: ("toys", 50), 18: ("boost", 24), 19: ("rep", 10),
    20: ("x3", 24), 21: ("toys", 50), 22: ("tapes", 200),
    23: ("toys", 75), 24: ("status", "ИДЕАЛЬНОЕ РОЖДЕСТВО"),
    25: ("boost", 24), 26: ("toys", 50), 27: ("tapes", 100),
    28: ("x3", 24), 29: ("toys", 25), 30: ("tapes_plus_toys", (500, 100)),
    31: ("status", "НОВЫЙ 2027"),
}


async def advent_cmd(update, context):
    user = update.effective_user
    register_user(user)
    today = now_msk()
    if today.month != 12 or not (3 <= today.day <= 31):
        await update.effective_message.reply_text("📅 Адвент доступен с 3 по 31 декабря!"); return
    row = get_user(user)
    day_key = f"2026-12-{today.day:02d}"
    if row["advent_last"] == day_key:
        await update.effective_message.reply_text("📅 Уже забрал сегодня!"); return
    reward = ADVENT.get(today.day)
    if not reward:
        await update.effective_message.reply_text("📅 Сегодня награды нет."); return
    kind, val = reward[0], reward[1]
    lines = [f"📅 Адвент — {today.day} декабря!", ""]
    if kind == "toys":
        db.execute("UPDATE users SET toys=toys+? WHERE user_id=?", (val, user.id))
        lines.append(f"🎁 +{val} 🔴!")
    elif kind == "tapes":
        db.execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (val, user.id))
        lines.append(f"🎁 +{val} 🎞️!")
    elif kind == "rep":
        nr = min(REP_MAX, (row["reputation"] or 0) + val)
        db.execute("UPDATE users SET reputation=? WHERE user_id=?", (nr, user.id))
        lines.append(f"🎁 +{val} 🌟!")
    elif kind == "status":
        grant_status(user.id, val); set_active_status(user.id, val)
        lines.append(f"🎁 Статус {val}!")
    elif kind == "boost":
        until = int(time.time()) + val * 3600
        db.execute("UPDATE users SET farm_boost_until=? WHERE user_id=?", (until, user.id))
        lines.append(f"🎁 Бонус фермы {val}ч!")
    elif kind == "x3":
        until = int(time.time()) + val * 3600
        db.execute("UPDATE users SET farm_x3_until=? WHERE user_id=?", (until, user.id))
        lines.append(f"🎁 Х3 {val}ч!")
    elif kind == "tapes_plus_toys":
        t, toy = val
        db.execute("UPDATE users SET tapes=tapes+?, toys=toys+? WHERE user_id=?", (t, toy, user.id))
        lines.append(f"🎁 +{t} 🎞️ и +{toy} 🔴!")
    db.execute("UPDATE users SET advent_last=? WHERE user_id=?", (day_key, user.id))
    db.commit()
    await update.effective_message.reply_text("\n".join(lines))


async def ng_event_counter(update, context):
    msg = update.effective_message
    user = update.effective_user
    if not user or user.is_bot: return
    if msg.chat.type not in ("group", "supergroup"): return
    row = get_user(user)
    today = now_msk().strftime("%Y-%m-%d")
    if row["toys_day"] != today:
        db.execute("UPDATE users SET toys_day=?, toys_today=0 WHERE user_id=?", (today, user.id))
        db.commit()
        row = get_user(user)
    counter = (row["msg_counter"] or 0) + 1
    if counter >= 25:
        counter = 0
        if (row["toys_today"] or 0) < 50:
            db.execute("UPDATE users SET toys=toys+2, toys_today=toys_today+2 WHERE user_id=?", (user.id,))
    db.execute("UPDATE users SET msg_counter=? WHERE user_id=?", (counter, user.id))
    db.commit()


# ==========================================
# GIVEAWAY
# ==========================================

BUTTON_COLORS = ["⚪", "🟢", "🔴", "🔵", "🟡", "🟣", "🟠"]


def gw_get(gw_id):
    return db.execute("SELECT * FROM giveaways WHERE id=?", (gw_id,)).fetchone()


async def gw_start(update, context):
    if not is_admin(update.effective_user.id): return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text("❌ Только в ЛС."); return
    context.user_data["gw_draft"] = {"creator_id": update.effective_user.id, "button_text": "УЧАСТВУЮ", "button_color": "⚪"}
    context.user_data["gw_state"] = "title"
    await update.effective_message.reply_text("🎉 Создание розыгрыша\n\nШаг 1/6 — НАЗВАНИЕ.\n\n/cancel — отменить.")


async def gw_cancel(update, context):
    if not is_admin(update.effective_user.id): return
    if context.user_data.get("gw_state") or context.user_data.get("gw_draft"):
        context.user_data.pop("gw_state", None)
        context.user_data.pop("gw_draft", None)
        await update.effective_message.reply_text("❌ Отменено.")
    else:
        await update.effective_message.reply_text("Нечего отменять.")


async def gw_ask_entry_type(msg):
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🆓 Кнопка", callback_data="gw:entry_free")],
        [InlineKeyboardButton("🎟️ Билеты", callback_data="gw:entry_ticket")]])
    await msg.reply_text("🎟️ Условия:", reply_markup=kb)


async def gw_ask_button_color(msg):
    rows, row = [], []
    for c in BUTTON_COLORS:
        row.append(InlineKeyboardButton(c, callback_data=f"gw:btncolor:{c}"))
        if len(row) == 4: rows.append(row); row = []
    if row: rows.append(row)
    await msg.reply_text("🎨 Цвет:", reply_markup=InlineKeyboardMarkup(rows))


async def gw_ask_end_type(msg):
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⏰ Время", callback_data="gw:end_time")],
        [InlineKeyboardButton("👥 Кол-во", callback_data="gw:end_count")]])
    await msg.reply_text("⏰ Условия итогов:", reply_markup=kb)


async def gw_finish_setup(msg, context):
    context.user_data["gw_state"] = "publish"
    await msg.reply_text("📤 Отправь @чат или ID для публикации.")


async def gw_text_input(update, context):
    state = context.user_data.get("gw_state")
    if not state: return False
    if update.effective_chat.type != "private": return False
    if not is_admin(update.effective_user.id): return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    if not text: return False
    draft = context.user_data.get("gw_draft")
    if not draft:
        context.user_data.pop("gw_state", None); return False
    if state == "title":
        draft["title"] = text[:100]
        context.user_data["gw_state"] = "description"
        await msg.reply_text("✅\n\nШаг 2/6 — ОПИСАНИЕ."); return True
    if state == "description":
        draft["description"] = text[:1500]
        context.user_data["gw_state"] = "banner"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("⏭️ Пропустить", callback_data="gw:skip_banner")]])
        await msg.reply_text("✅\n\nШаг 3/6 — БАННЕР или пропусти.", reply_markup=kb); return True
    if state == "end_time":
        sec = parse_duration(text)
        if sec is None:
            await msg.reply_text("❌ 30м/2ч/1д."); return True
        draft["end_type"] = "time"; draft["end_time"] = sec
        context.user_data["gw_state"] = "entry_type"
        await gw_ask_entry_type(msg); return True
    if state == "end_count":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ > 0."); return True
        draft["end_type"] = "count"; draft["end_count"] = int(text)
        context.user_data["gw_state"] = "entry_type"
        await gw_ask_entry_type(msg); return True
    if state == "ticket_price":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ > 0."); return True
        draft["entry_type"] = "ticket"; draft["ticket_price"] = int(text)
        context.user_data["gw_state"] = "ticket_max"
        await msg.reply_text("🎟️ Макс. билетов (0 = ∞):"); return True
    if state == "ticket_max":
        if not text.isdigit():
            await msg.reply_text("❌ Число."); return True
        draft["ticket_max"] = int(text)
        context.user_data["gw_state"] = "button_text"
        await msg.reply_text("🔘 НАДПИСЬ кнопки:"); return True
    if state == "button_text":
        draft["button_text"] = text[:32]
        context.user_data["gw_state"] = "button_color"
        await gw_ask_button_color(msg); return True
    if state == "publish":
        target = text.lstrip("@")
        thread_id = 0
        if "/" in target:
            p = target.split("/", 1); target = p[0]
            try: thread_id = int(p[1])
            except: thread_id = 0
        try:
            if target.lstrip("-").isdigit():
                chat = await context.bot.get_chat(int(target))
            else:
                chat = await context.bot.get_chat(f"@{target}")
        except Exception as e:
            await msg.reply_text(f"❌ {e}"); return True
        await gw_publish(context, msg, chat.id, thread_id); return True
    return False


async def gw_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if not is_admin(q.from_user.id): return await q.answer()
    if q.message.chat.type != "private": return await q.answer("В ЛС.", show_alert=True)
    draft = context.user_data.get("gw_draft")
    if data == "gw:skip_banner":
        if not draft: return await q.answer()
        draft["banner_file_id"] = None
        context.user_data["gw_state"] = "end_type"
        await q.answer()
        await gw_ask_end_type(q.message); return
    if data == "gw:end_time":
        context.user_data["gw_state"] = "end_time"
        await q.answer()
        await q.message.reply_text("⏰ Через сколько? (30м/2ч/1д)"); return
    if data == "gw:end_count":
        context.user_data["gw_state"] = "end_count"
        await q.answer()
        await q.message.reply_text("👥 Сколько участников?"); return
    if data == "gw:entry_free":
        draft["entry_type"] = "free"
        context.user_data["gw_state"] = "button_text"
        await q.answer()
        await q.message.reply_text("🔘 НАДПИСЬ кнопки:"); return
    if data == "gw:entry_ticket":
        context.user_data["gw_state"] = "ticket_price"
        await q.answer()
        await q.message.reply_text("🎟️ Цена билета:"); return
    if data.startswith("gw:btncolor:"):
        color = data.split(":", 2)[2]
        if color in BUTTON_COLORS and draft: draft["button_color"] = color
        await q.answer(color)
        await gw_finish_setup(q.message, context); return
    await q.answer()


async def gw_photo_input(update, context):
    if context.user_data.get("gw_state") != "banner": return
    if update.effective_chat.type != "private": return
    if not is_admin(update.effective_user.id): return
    msg = update.effective_message
    if not msg.photo: return
    draft = context.user_data.get("gw_draft")
    if not draft: return
    draft["banner_file_id"] = msg.photo[-1].file_id
    context.user_data["gw_state"] = "end_type"
    await msg.reply_text("✅ Баннер.")
    await gw_ask_end_type(msg)


async def gw_publish(context, msg, chat_id, thread_id=0):
    draft = context.user_data.get("gw_draft")
    if not draft: return
    now = int(time.time())
    end_ts = now + draft.get("end_time", 0) if draft.get("end_type") == "time" else 0
    db.execute("""
        INSERT INTO giveaways
        (creator_id,title,description,banner_file_id,button_text,button_color,
         end_type,end_time,end_count,entry_type,ticket_price,ticket_max,
         status,created_at,thread_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'active',?,?)
    """, (draft.get("creator_id"), draft.get("title"), draft.get("description"),
          draft.get("banner_file_id"), draft.get("button_text"), draft.get("button_color"),
          draft.get("end_type"), end_ts, draft.get("end_count", 0),
          draft.get("entry_type", "free"), draft.get("ticket_price", 0),
          draft.get("ticket_max", 0), now, thread_id))
    db.commit()
    gw_id = db.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    text = f"🎉 <b>{draft.get('title')}</b>\n\n{draft.get('description')}"
    btn = f"{draft.get('button_color')} {draft.get('button_text')}"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(btn, callback_data=f"gw_join:{gw_id}")]])
    kwargs = {"chat_id": chat_id, "reply_markup": kb}
    if thread_id: kwargs["message_thread_id"] = thread_id
    try:
        if draft.get("banner_file_id"):
            sent = await context.bot.send_photo(photo=draft["banner_file_id"], caption=text, parse_mode="HTML", **kwargs)
        else:
            sent = await context.bot.send_message(text=text, parse_mode="HTML", **kwargs)
    except Exception as e:
        await msg.reply_text(f"❌ {e}"); return
    db.execute("UPDATE giveaways SET chat_id=?, message_id=? WHERE id=?", (sent.chat_id, sent.message_id, gw_id))
    db.commit()
    context.user_data.pop("gw_state", None)
    context.user_data.pop("gw_draft", None)
    await msg.reply_text(f"✅ Розыгрыш #{gw_id} в {sent.chat_id}.")
    if draft.get("end_type") == "time" and end_ts > now:
        asyncio.create_task(delayed_finish(context.bot, gw_id, end_ts - now))


async def gw_join_callback(update, context):
    q = update.callback_query
    data = q.data or ""
    if not data.startswith("gw_join:"): return
    try: gw_id = int(data.split(":", 1)[1])
    except: return await q.answer("Ошибка.", show_alert=True)
    gw = gw_get(gw_id)
    if not gw or gw["status"] != "active": return await q.answer("Завершён.", show_alert=True)
    user = q.from_user
    register_user(user)
    existing = db.execute("SELECT * FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (gw_id, user.id)).fetchone()
    if gw["entry_type"] == "free":
        if existing: return await q.answer("Уже участвуешь!", show_alert=True)
        db.execute("INSERT INTO giveaway_entries (giveaway_id,user_id,tickets,created_at) VALUES (?,?,1,?)",
                   (gw_id, user.id, int(time.time())))
        db.commit()
        await q.answer("✅ Участвуешь!", show_alert=True)
        await maybe_finish_by_count(context.bot, gw_id); return
    price = gw["ticket_price"] or 0
    max_t = gw["ticket_max"] or 0
    cur = existing["tickets"] if existing else 0
    if max_t and cur >= max_t: return await q.answer(f"❌ Максимум {max_t}.", show_alert=True)
    row = get_user(user)
    if (row["tapes"] or 0) < price: return await q.answer(f"❌ {price} 🎞️.", show_alert=True)
    db.execute("UPDATE users SET tapes=tapes-? WHERE user_id=?", (price, user.id))
    if existing:
        db.execute("UPDATE giveaway_entries SET tickets=tickets+1 WHERE id=?", (existing["id"],))
    else:
        db.execute("INSERT INTO giveaway_entries (giveaway_id,user_id,tickets,created_at) VALUES (?,?,1,?)",
                   (gw_id, user.id, int(time.time())))
    db.commit()
    await q.answer(f"🎟️ Билет #{cur+1}!", show_alert=True)
    await maybe_finish_by_count(context.bot, gw_id)


async def maybe_finish_by_count(bot, gw_id):
    gw = gw_get(gw_id)
    if not gw or gw["status"] != "active" or gw["end_type"] != "count": return
    entries = db.execute("SELECT * FROM giveaway_entries WHERE giveaway_id=?", (gw_id,)).fetchall()
    if len(entries) >= (gw["end_count"] or 0):
        await finish_giveaway(bot, gw_id)


async def delayed_finish(bot, gw_id, delay):
    try:
        await asyncio.sleep(delay)
        await finish_giveaway(bot, gw_id)
    except Exception as e:
        logger.warning(f"delayed_finish: {e}")


async def finish_giveaway(bot, gw_id):
    gw = gw_get(gw_id)
    if not gw or gw["status"] != "active": return
    entries = db.execute("SELECT * FROM giveaway_entries WHERE giveaway_id=?", (gw_id,)).fetchall()
    if not entries:
        db.execute("UPDATE giveaways SET status='finished', winner_id=0 WHERE id=?", (gw_id,))
        db.commit()
        try:
            await bot.send_message(gw["chat_id"], f"🎉 «{gw['title']}» завершён! Участников не было.")
        except: pass
        return
    total = sum(e["tickets"] for e in entries)
    r = random.randint(1, total)
    cum = 0
    winner = entries[0]
    for e in entries:
        cum += e["tickets"]
        if r <= cum: winner = e; break
    db.execute("UPDATE giveaways SET status='finished', winner_id=? WHERE id=?", (winner["user_id"], gw_id))
    db.commit()
    wr = get_user_by_id(winner["user_id"])
    wname = display_name(wr) if wr else f"ID {winner['user_id']}"
    try:
        if gw["message_id"]:
            await bot.edit_message_reply_markup(chat_id=gw["chat_id"], message_id=gw["message_id"], reply_markup=None)
    except: pass
    try:
        await bot.send_message(gw["chat_id"],
            f"🎉 «{gw['title']}» завершён!\n🏆 {wname}\n🎟️ {winner['tickets']} билетов")
    except Exception as e:
        logger.warning(f"finish gw: {e}")


# ==========================================
# TEXT ROUTER
# ==========================================

TEXT_COMMANDS = {
    "ферма": "tapes", "фарм": "tapes", "кассеты": "tapes",
    "мой профиль": "my_profile", "профиль": "profile",
    "правила": "rules", "старт": "start", "начать": "start",
    "редактировать профиль": "edit_profile", "изменить профиль": "edit_profile",
    "мои статусы": "statuses", "статусы": "statuses",
    "мои ихорлинги": "ichorlings",
    "отношения": "relationships",
    "развод": "breakup", "расстаться": "breakup",
    "+реп": "reputation", "реп": "reputation",
    "розыгрыш": "giveaway",
    "магазин": "shop", "shop": "shop",
    "ивент": "giftshop", "giftshop": "giftshop",
    "адвент": "advent", "advent": "advent", "календарь": "advent",
    "топ вся": "top_all", "топ все": "top_all", "top all": "top_all",
    "топ день": "top_daily", "топ сутки": "top_daily", "top daily": "top_daily",
    "сплетня": "gossip", "сплетни": "gossip",
}

HANDLERS = {
    "tapes": tapes, "my_profile": my_profile, "profile": profile_cmd,
    "rules": rules, "start": start, "edit_profile": edit_profile_command,
    "statuses": statuses_cmd, "ichorlings": ichorlings_cmd,
    "relationships": relationships, "breakup": breakup,
    "reputation": reputation, "giveaway": gw_start,
    "shop": shop_cmd, "giftshop": giftshop_cmd, "advent": advent_cmd,
    "top_all": top_all, "top_daily": top_daily, "gossip": gossip_cmd,
}


async def text_router(update, context):
    msg = update.effective_message
    if not msg or not msg.text: return
    user = update.effective_user
    if user: register_user(user)

    # Сохраняем ЛЮБОЕ сообщение в группе в историю (для /ai)
    if msg.chat.type in ("group", "supergroup") and user and not user.is_bot:
        save_message(msg.chat_id, user, msg.text)

    await ng_event_counter(update, context)

    if msg.chat.type in ("group", "supergroup") and user and not user.is_bot:
        today = now_msk().strftime("%Y-%m-%d")
        row = get_user(user)
        if row["daily_day"] != today:
            db.execute("UPDATE users SET daily_msgs=1, daily_day=?, total_msgs=total_msgs+1 WHERE user_id=?",
                       (today, user.id))
        else:
            db.execute("UPDATE users SET daily_msgs=daily_msgs+1, total_msgs=total_msgs+1 WHERE user_id=?",
                       (user.id,))
        db.commit()

    if context.user_data.get("gift_awaiting_target"):
        if await gift_target_input(update, context): return
    if context.user_data.get("deal_state"):
        if await deal_text_input(update, context): return
    if context.user_data.get("gw_state"):
        if await gw_text_input(update, context): return
    if context.user_data.get("ich_naming"):
        if await ichorlings_text_input(update, context): return
    if context.user_data.get("editing_field"):
        if await edit_text_input(update, context): return

    raw = msg.text.strip()
    lower = raw.lower()
    first_word = lower.split()[0] if lower.split() else ""

    if is_admin(user.id) and first_word in PUNISHMENT_KEYWORDS:
        await punishment_handler(update, context); return
    if is_admin(user.id) and (lower.startswith("роль") or lower.startswith("/setrole")):
        await setrole(update, context); return

    if lower.startswith("ихорлинг ") or lower.startswith("/ich "):
        parts = raw.split(maxsplit=1)
        if len(parts) >= 2:
            verb = parts[1].strip().lower()
            if verb in ICHORLING_VERBS:
                await ichorling_action(update, context, verb); return
            await msg.reply_text("❌ Доступные действия: " + ", ".join(ICHORLING_VERBS.keys())); return

    for action in RP_ACTIONS:
        if lower == action or lower.startswith(action + " "):
            await rp_handler(update, context, action); return

    if lower.startswith("профиль ") and len(raw.split()) >= 2:
        if raw.split(maxsplit=1)[1].strip().startswith("@"):
            await profile_cmd(update, context); return

    handler_name = TEXT_COMMANDS.get(lower)
    if handler_name:
        await HANDLERS[handler_name](update, context)


async def cancel_cmd(update, context):
    await gw_cancel(update, context)


async def photo_router(update, context):
    if context.user_data.get("gw_state") == "banner":
        await gw_photo_input(update, context); return
    if context.user_data.get("awaiting_photo"):
        await edit_photo_input(update, context); return


async def error_handler(update, context):
    logger.error("Handler error:", exc_info=context.error)


# ==========================================
# POST INIT
# ==========================================

async def post_init(app):
    await cache_bot_username(app)
    now = int(time.time())
    for row in db.execute("SELECT * FROM giveaways WHERE status='active' AND end_type='time'").fetchall():
        if row["end_time"] <= now:
            try: await finish_giveaway(app.bot, row["id"])
            except: pass
        else:
            asyncio.create_task(delayed_finish(app.bot, row["id"], row["end_time"] - now))
    if app.job_queue:
        app.job_queue.run_repeating(check_ichorling_income, interval=60, first=10)
    else:
        logger.warning("JobQueue недоступен — доход ихорлингов через asyncio")
        asyncio.create_task(_ichorling_loop(app))


async def _ichorling_loop(app):
    while True:
        try:
            await check_ichorling_income(type("C", (), {"bot": app.bot})())
        except Exception as e:
            logger.warning(f"ichorling loop: {e}")
        await asyncio.sleep(60)


# ==========================================
# MAIN
# ==========================================

def main():
    if not TOKEN:
        raise RuntimeError("TOKEN environment variable is missing!")
    app = Application.builder().token(TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("tapes", tapes))
    app.add_handler(CommandHandler("me", my_profile))
    app.add_handler(CommandHandler("profile", profile_cmd))
    app.add_handler(CommandHandler("setrules", setrules))
    app.add_handler(CommandHandler("setrole", setrole))
    app.add_handler(CommandHandler("cancel", cancel_cmd))
    app.add_handler(CommandHandler("GiveAdmStatus", give_adm_status))
    app.add_handler(CommandHandler("shop", shop_cmd))
    app.add_handler(CommandHandler("giftshop", giftshop_cmd))
    app.add_handler(CommandHandler("Advent", advent_cmd))
    app.add_handler(CommandHandler("advent", advent_cmd))
    app.add_handler(CommandHandler("Statuses", statuses_cmd))
    app.add_handler(CommandHandler("statuses", statuses_cmd))
    app.add_handler(CommandHandler("ichorlings", ichorlings_cmd))
    app.add_handler(CommandHandler("TopAll", top_all))
    app.add_handler(CommandHandler("topall", top_all))
    app.add_handler(CommandHandler("TopDaily", top_daily))
    app.add_handler(CommandHandler("topdaily", top_daily))
    app.add_handler(CommandHandler("gossip", gossip_cmd))
    app.add_handler(CommandHandler("SetDeal", setdeal_cmd))
    app.add_handler(CommandHandler("setdeal", setdeal_cmd))
    app.add_handler(CommandHandler("Deldeal", deldeal_cmd))
    app.add_handler(CommandHandler("deldeal", deldeal_cmd))
    app.add_handler(CommandHandler("ich", ichorling_action_wrapper))
    app.add_handler(CommandHandler("ai", ai_cmd))
    app.add_handler(CommandHandler("AIconversator", aiconversator_cmd))
    app.add_handler(CommandHandler("aiconversator", aiconversator_cmd))

    app.add_handler(CallbackQueryHandler(edit_callback, pattern=r"^edit"))
    app.add_handler(CallbackQueryHandler(relationship_callback, pattern=r"^rel_"))
    app.add_handler(CallbackQueryHandler(gw_callback, pattern=r"^gw:"))
    app.add_handler(CallbackQueryHandler(gw_join_callback, pattern=r"^gw_join:"))
    app.add_handler(CallbackQueryHandler(giftshop_callback, pattern=r"^gift_"))
    app.add_handler(CallbackQueryHandler(shop_callback, pattern=r"^shop:"))
    app.add_handler(CallbackQueryHandler(deal_callback, pattern=r"^deal:"))
    app.add_handler(CallbackQueryHandler(deldeal_callback, pattern=r"^deldeal:"))
    app.add_handler(CallbackQueryHandler(ichorlings_callback, pattern=r"^ich:"))

    app.add_handler(PreCheckoutQueryHandler(pre_checkout_handler))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))

    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome))
    app.add_handler(MessageHandler(filters.PHOTO, photo_router))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    app.add_error_handler(error_handler)
    logger.info("Gardenview Roleplay Bot is starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
