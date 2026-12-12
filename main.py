# -*- coding: utf-8 -*-
"""
Gardenview Roleplay (Dandy AI) — Telegram Bot
python-telegram-bot v20+, Python 3.11+, SQLite3
"""

import os
import re
import json
import random
import sqlite3
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple, List

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, ChatPermissions,
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, PreCheckoutQueryHandler, ContextTypes, filters,
)
from telegram.constants import ParseMode

# ============================================================
# 1. КОНФИГ
# ============================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("gardenview")

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
OWNER_ID = 7783222972
MSK = timezone(timedelta(hours=3))

DB_PATH = "gardenview.db"

COOLDOWN = 7200
COOLDOWN_VIP = 3600
REP_MAX = 100
PLUS_PRICE_ICHOR = 50
PLUS_PRICE_STARS = 30
PLUS_DAYS = 30
HANDLER_PRICE_ICHOR = 25
HANDLER_PRICE_STARS = 15
HANDLER_DAYS = 30
ICHORLING_PRICE = 75
ICHORLING_INCOME_MIN = 15
ICHORLING_INCOME_MAX = 33
ICHORLING_INCOME_MIN_SEC = 21600
ICHORLING_INCOME_MAX_SEC = 39600
ICHORLING_ACTION_CD = 900
ICHORLING_XP_PER_ACTION = (5, 10)
ICHORLING_XP_PER_LEVEL = 500
GOSSIP_COOLDOWN = 300
STAR_PACKS = {7: 5, 30: 20, 75: 50, 120: 80}
STARS_CURRENCY = "XTR"
DAILY_TOP_REWARDS = {1: 10, 2: 5, 3: 3}
MARRIAGE_POINTS = 600
PARTNER_POINTS_PER_REPLY = 2
TRANSFER_ICHOR_COMMISSION = 0.10
TRANSFER_TAPES_COMMISSION = 0.03
TRANSFER_ICHOR_MIN = 1
TRANSFER_TAPES_MIN = 10


# ============================================================
# 2. БАЗА ДАННЫХ
# ============================================================

conn: Optional[sqlite3.Connection] = None
db_lock = asyncio.Lock()


def db_init() -> sqlite3.Connection:
    global conn
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("""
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
            partner_points INTEGER DEFAULT 0,
            married INTEGER DEFAULT 0,
            joined_at INTEGER DEFAULT 0,
            likes INTEGER DEFAULT 0,
            photo1 TEXT, photo2 TEXT, photo3 TEXT,
            photo4 TEXT, photo5 TEXT,
            plus_until INTEGER DEFAULT 0,
            status TEXT,
            status_emoji TEXT,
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
            certificate_until INTEGER DEFAULT 0
        )
    """)

    c.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
    c.execute("""
        CREATE TABLE IF NOT EXISTS punishments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, admin_id INTEGER, type TEXT,
            duration INTEGER, reason TEXT,
            created_at INTEGER, expires_at INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS user_statuses (
            user_id INTEGER, status_name TEXT, status_emoji TEXT,
            acquired_at INTEGER, PRIMARY KEY (user_id, status_name)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS shop_stock (
            slot INTEGER PRIMARY KEY, status_name TEXT, status_emoji TEXT,
            price INTEGER, is_limited INTEGER, available_until INTEGER
        )
    """)
    c.execute("CREATE TABLE IF NOT EXISTS shop_meta (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("""
        CREATE TABLE IF NOT EXISTS giftshop_stock (
            slot INTEGER PRIMARY KEY, status_name TEXT, status_emoji TEXT,
            price INTEGER, is_status INTEGER
        )
    """)
    c.execute("CREATE TABLE IF NOT EXISTS giftshop_meta (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("""
        CREATE TABLE IF NOT EXISTS deals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, deal_type TEXT,
            target TEXT, price INTEGER, currency TEXT,
            expires_at INTEGER, created_at INTEGER, active INTEGER DEFAULT 1
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS ichorlings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT,
            level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0,
            equipped INTEGER DEFAULT 0, created_at INTEGER, last_income INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS star_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, payload TEXT,
            amount INTEGER, currency TEXT, telegram_payment_charge_id TEXT,
            provider_payment_charge_id TEXT, created_at INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS profile_likes (
            from_user INTEGER, to_user INTEGER, created_at INTEGER,
            PRIMARY KEY (from_user, to_user)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT, from_user INTEGER,
            target_user INTEGER, chat_id INTEGER, message_id INTEGER,
            reason TEXT, created_at INTEGER
        )
    """)
    c.execute("CREATE TABLE IF NOT EXISTS daily_top_meta (key TEXT PRIMARY KEY, value TEXT)")

    # --- Миграции ---
    migrations = [
        ("username", "TEXT"), ("first_name", "TEXT"), ("tapes", "INTEGER DEFAULT 0"),
        ("toys", "INTEGER DEFAULT 0"), ("ichor", "INTEGER DEFAULT 0"),
        ("role", "TEXT DEFAULT 'Участник'"), ("last_tapes", "INTEGER DEFAULT 0"),
        ("reputation", "INTEGER DEFAULT 10"), ("last_rep", "INTEGER DEFAULT 0"),
        ("warns", "INTEGER DEFAULT 0"), ("nickname", "TEXT"), ("pronouns", "TEXT"),
        ("bio", "TEXT"), ("partner_id", "INTEGER DEFAULT 0"),
        ("relationship_since", "INTEGER DEFAULT 0"),
        ("partner_points", "INTEGER DEFAULT 0"), ("married", "INTEGER DEFAULT 0"),
        ("joined_at", "INTEGER DEFAULT 0"), ("likes", "INTEGER DEFAULT 0"),
        ("photo1", "TEXT"), ("photo2", "TEXT"), ("photo3", "TEXT"),
        ("photo4", "TEXT"), ("photo5", "TEXT"),
        ("plus_until", "INTEGER DEFAULT 0"), ("status", "TEXT"),
        ("status_emoji", "TEXT"), ("farm_boost_until", "INTEGER DEFAULT 0"),
        ("farm_x3_until", "INTEGER DEFAULT 0"), ("msg_counter", "INTEGER DEFAULT 0"),
        ("toys_today", "INTEGER DEFAULT 0"), ("toys_day", "TEXT"),
        ("advent_last", "TEXT"), ("total_msgs", "INTEGER DEFAULT 0"),
        ("daily_msgs", "INTEGER DEFAULT 0"), ("daily_day", "TEXT"),
        ("last_gossip", "INTEGER DEFAULT 0"),
        ("ichorling_last_action", "INTEGER DEFAULT 0"),
        ("certificate_until", "INTEGER DEFAULT 0"),
    ]
    existing = {row["name"] for row in c.execute("PRAGMA table_info(users)").fetchall()}
    for col, typ in migrations:
        if col not in existing:
            try:
                c.execute(f"ALTER TABLE users ADD COLUMN {col} {typ}")
            except sqlite3.OperationalError as e:
                logger.warning(f"migration {col}: {e}")

    # premium_until → plus_until
    if "premium_until" in existing and "plus_until" not in existing:
        try:
            c.execute("ALTER TABLE users RENAME COLUMN premium_until TO plus_until")
        except sqlite3.OperationalError as e:
            logger.warning(f"premium rename: {e}")

    conn.commit()
    return conn


def _exec(query: str, params: tuple = ()) -> sqlite3.Cursor:
    cur = conn.cursor()
    cur.execute(query, params)
    return cur


def _fetchone(query: str, params: tuple = ()) -> Optional[sqlite3.Row]:
    cur = _exec(query, params)
    return cur.fetchone()


def _fetchall(query: str, params: tuple = ()) -> List[sqlite3.Row]:
    cur = _exec(query, params)
    return cur.fetchall()


def _commit():
    conn.commit()


# ============================================================
# 3. ХЕЛПЕРЫ
# ============================================================

def now_msk() -> datetime:
    return datetime.now(MSK)


def now_ts() -> int:
    return int(datetime.now(timezone.utc).timestamp())


def register_user(tg_user) -> sqlite3.Row:
    uid = tg_user.id
    row = _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
    if row is None:
        _exec(
            "INSERT INTO users (user_id, username, first_name, joined_at) VALUES (?,?,?,?)",
            (uid, tg_user.username, tg_user.first_name, now_ts()),
        )
        _commit()
        row = _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
    else:
        # обновляем username/first_name
        if row["username"] != tg_user.username or row["first_name"] != tg_user.first_name:
            _exec("UPDATE users SET username=?, first_name=? WHERE user_id=?",
                  (tg_user.username, tg_user.first_name, uid))
            _commit()
            row = _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
    return row


def get_user(user_id: int) -> Optional[sqlite3.Row]:
    return _fetchone("SELECT * FROM users WHERE user_id=?", (user_id,))


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    return get_user(user_id)


def display_name(row) -> str:
    if row is None:
        return "Неизвестный"
    nick = row["nickname"] if "nickname" in row.keys() and row["nickname"] else None
    uname = row["username"] if "username" in row.keys() else None
    fname = row["first_name"] if "first_name" in row.keys() else None
    if nick:
        return nick
    if uname:
        return f"@{uname}"
    return fname or "Неизвестный"


def is_admin(row) -> bool:
    if row is None:
        return False
    return row["role"] in ("Админ", "Модератор") or row["user_id"] == OWNER_ID


def has_plus(row) -> bool:
    if row is None:
        return False
    return (row["plus_until"] or 0) > now_ts()


def has_certificate(row) -> bool:
    if row is None:
        return False
    return (row["certificate_until"] or 0) > now_ts()


_DUR_RE = re.compile(r"(\d+)\s*([дчмdhm])", re.IGNORECASE)


def parse_duration(text: str) -> int:
    """Возвращает секунды. Поддерживает: 3м, 2ч, 1д, 30m, 2h, 1d."""
    if not text:
        return 0
    total = 0
    for val, unit in _DUR_RE.findall(text):
        v = int(val)
        u = unit.lower()
        if u in ("д", "d"):
            total += v * 86400
        elif u in ("ч", "h"):
            total += v * 3600
        elif u in ("м", "m"):
            total += v * 60
    return total


def fmt_duration(seconds: int) -> str:
    seconds = int(max(0, seconds))
    d = seconds // 86400
    h = (seconds % 86400) // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    parts = []
    if d:
        parts.append(f"{d}д")
    if h:
        parts.append(f"{h}ч")
    if m:
        parts.append(f"{m}мин")
    if s and not parts:
        parts.append(f"{s}сек")
    return " ".join(parts) if parts else "0сек"


def fmt_duration_hm(seconds: int) -> str:
    seconds = int(max(0, seconds))
    h = seconds // 3600
    m = (seconds % 3600) // 60
    if h:
        return f"{h}ч. {m}мин."
    return f"{m}мин."


def fmt_relationship(row) -> str:
    """Возвращает строку про отношения для профиля."""
    pid = row["partner_id"] if "partner_id" in row.keys() else 0
    since = row["relationship_since"] if "relationship_since" in row.keys() else 0
    if not pid:
        return ""
    p = get_user(pid)
    if not p:
        return ""
    delta = now_ts() - (since or now_ts())
    return f"💐 в отношениях с {display_name(p)} уже {fmt_duration_hm(delta)}"


async def safe_send(bot, chat_id, text, **kwargs):
    try:
        return await bot.send_message(chat_id=chat_id, text=text, **kwargs)
    except Exception as e:
        logger.warning(f"safe_send error chat={chat_id}: {e}")
        return None


async def safe_edit(query, text, **kwargs):
    try:
        return await query.edit_message_text(text=text, **kwargs)
    except Exception as e:
        logger.warning(f"safe_edit error: {e}")
        return None


# ============================================================
# 4. СТАТУСЫ
# ============================================================

STATUS_CATALOG = {
    "ЗВЕЗДНАЯ КОМАНДА": ("💫", 0, False),
    "ТЕЛЕШОУ!": ("📺", 125, False),
    "РАДУГА-ТАЙМ": ("🌈", 600, True),
    "ЗАЖИГАТЕЛЬ": ("🔥", 125, False),
    "ДЕНДИ-ЛЕПЕСТОК": ("🌸", 125, False),
    "ФЛАТТЕР-ШАЙ": ("🦋", 125, False),
    "ТРЕВОЖНЫЙ ЗНАК": ("🚨", 125, False),
    "ПОКОРИТЕЛЬ БЛЭКАУТОВ": ("🕯️", 125, False),
    "САМА НЕЖНОСТЬ": ("🎀", 125, False),
    "ОБНИМАТЕЛЬ": ("🫂", 125, False),
    "ИССЛЕДОВАТЕЛЬ": ("🔎", 125, False),
    "БУНТУЮЩИЙ": ("🫯", 125, False),
    "МЕНЯЮ МАСКИ": ("🎭", 125, False),
    "ГОТОВЫЙ К ОБЩЕНИЮ": ("💬", 125, False),
    "НЕНАВИЖУ ВЕСЕЛЬЕ!": ("❌", 125, False),
    "ГРОМООТВОД": ("⚡️", 125, False),
    "БЕЗДЕЛУШКА": ("🪆", 0, False),
    "ИСПОРЧЕННЫЙ ПОДАРОК": ("💣", 0, False),
    "ИДЕАЛЬНОЕ РОЖДЕСТВО": ("🎄", 0, False),
    "НОВЫЙ 2027": ("❄️", 0, False),
    "2 0 2 7": ("🎆", 0, False),
    "ПРЕДСКАЗАТЕЛЬ": ("🥠", 25, False),
    "ИМБИРНАЯ ПЕЧЕНЬКА": ("🍪", 50, False),
    "ЛЕДОВИТЫЙ": ("🧊", 50, False),
    "ТУСОВЩИК": ("🎊", 50, False),
    "ИХОРЛИНГЕР": ("👁️‍🗨️", 0, False),
    "💎 ФОРТУНА": ("💎", 0, False),
    "🎰 ЛЮБИТЕЛЬ РИСКА": ("🎰", 0, False),
}

RAINBOW_DEADLINE = datetime(2026, 12, 10, 9, 0, tzinfo=MSK)


# ============================================================
# 5. ФЕРМА
# ============================================================

async def farm_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    tg_user = update.effective_user
    if not tg_user or not msg:
        return
    user = register_user(tg_user)

    base_cd = COOLDOWN_VIP if has_plus(user) else COOLDOWN
    last = user["last_tapes"] or 0
    elapsed = now_ts() - last

    if elapsed < base_cd:
        remaining = base_cd - elapsed
        await safe_send(context.bot, msg.chat_id,
                        f"🎞️ Ты уже собирал ферму!\n\n⏳ Следующий сбор через {fmt_duration_hm(remaining)}.")
        return

    base = random.randint(15, 30) if not has_plus(user) else random.randint(20, 35)
    # репутация за ферму
    rep_gain = 1
    new_rep = min(REP_MAX, (user["reputation"] or 0) + rep_gain)
    toys_gain = random.randint(1, 3)

    plus = has_plus(user)
    total = base
    if plus:
        plus_bonus = int(base * 0.5)
        total = base + plus_bonus
    # x3 / boost — на игрушки/кассеты
    x3_active = (user["farm_x3_until"] or 0) > now_ts()
    if x3_active:
        total *= 3

    _exec(
        "UPDATE users SET tapes=tapes+?, toys=toys+?, reputation=?, last_tapes=? WHERE user_id=?",
        (total, toys_gain, new_rep, now_ts(), tg_user.id),
    )
    _commit()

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
    await safe_send(context.bot, msg.chat_id, text)


# ============================================================
# 6. ПРОФИЛЬ
# ============================================================

def build_profile_text(row) -> str:
    nick_display = display_name(row)
    plus_mark = "💎" if has_plus(row) else "👤"
    role = row["role"] or "Участник"
    status = row["status"] or "—"
    bio = row["bio"] or "—"
    pronouns = row["pronouns"] or "—"

    rel = fmt_relationship(row)
    joined = ""
    if row["joined_at"]:
        try:
            joined = datetime.fromtimestamp(row["joined_at"], MSK).strftime("%d.%m.%Y")
        except Exception:
            joined = "—"
    else:
        joined = "—"

    # остаток x3/boost
    farm_suffix = ""
    now = now_ts()
    if (row["farm_x3_until"] or 0) > now:
        farm_suffix = f" ({fmt_duration_hm(row['farm_x3_until'] - now)})"
    elif (row["farm_boost_until"] or 0) > now:
        farm_suffix = f" ({fmt_duration_hm(row['farm_boost_until'] - now)})"

    uname = f"@{row['username']}" if row["username"] else (row["first_name"] or "—")
    lines = [
        f"🌼 GARDENVIEW | Профиль {uname}",
        "",
        f"{plus_mark} {nick_display}",
        f"📺 {role}",
        f"💣 {status}",
        f"📝 ОПИСАНИЕ:",
        f"{bio}",
        f"🫂 МЕСТОИМЕНИЯ:",
        f"{pronouns}",
    ]
    if rel:
        lines.append(rel)
    lines += [
        f"📅 С нами с: {joined}",
        "",
        "💰 БАЛАНС:",
        f"🎞️ {row['tapes'] or 0} 🖤 {row['ichor'] or 0} 🔴 {row['toys'] or 0}{farm_suffix}",
        "⚡️ РЕПУТАЦИЯ ПРОФИЛЯ:",
        f"{row['reputation'] or 0} 👍",
        f"💬 Сообщений всего: {row['total_msgs'] or 0}",
        f"     💭 За сутки: {row['daily_msgs'] or 0}",
    ]
    return "\n".join(lines)


def profile_edit_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Прозвище", callback_data="edit_nickname"),
         InlineKeyboardButton("Местоимения", callback_data="edit_pronouns")],
        [InlineKeyboardButton("Описание", callback_data="edit_bio"),
         InlineKeyboardButton("Добавить фото", callback_data="edit_add_photo")],
        [InlineKeyboardButton("Удалить фото", callback_data="edit_del_photo"),
         InlineKeyboardButton("Статусы", callback_data="edit_statuses")],
        [InlineKeyboardButton("Закрыть", callback_data="edit_close")],
    ])


async def send_profile(update: Update, context: ContextTypes.DEFAULT_TYPE,
                       target_row, is_self: bool = False):
    msg = update.effective_message
    bot = context.bot
    text = build_profile_text(target_row)

    photos = [target_row[f"photo{i}"] for i in range(1, 6)]
    photos = [p for p in photos if p]
    plus = has_plus(target_row)
    max_photos = 5 if plus else 3
    photos = photos[:max_photos]

    kb = None
    if is_self:
        chat_type = msg.chat.type if msg else "private"
        if chat_type == "private":
            kb = profile_edit_kb()
        else:
            me = await bot.get_me()
            link = f"https://t.me/{me.username}?start=edit"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(
                "✏️ Редактировать профиль", url=link)]])

    if len(photos) == 0:
        await safe_send(bot, msg.chat_id, text, reply_markup=kb)
    elif len(photos) == 1:
        try:
            await bot.send_photo(chat_id=msg.chat_id, photo=photos[0],
                                 caption=text, reply_markup=kb)
        except Exception as e:
            logger.warning(f"send_photo: {e}")
            await safe_send(bot, msg.chat_id, text, reply_markup=kb)
    else:
        try:
            from telegram import InputMediaPhoto
            media = [InputMediaPhoto(p, caption=text if i == 0 else None)
                     for i, p in enumerate(photos)]
            await bot.send_media_group(chat_id=msg.chat_id, media=media)
            if kb:
                await safe_send(bot, msg.chat_id, "✏️ Управление профилем:", reply_markup=kb)
        except Exception as e:
            logger.warning(f"send_media_group: {e}")
            await safe_send(bot, msg.chat_id, text, reply_markup=kb)


async def my_profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    if not tg_user:
        return
    row = register_user(tg_user)
    await send_profile(update, context, row, is_self=True)


async def profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """профиль @username"""
    msg = update.effective_message
    args = context.args
    if not args:
        tg_user = update.effective_user
        if tg_user:
            row = register_user(tg_user)
            await send_profile(update, context, row, is_self=True)
        return
    target_uname = args[0].lstrip("@")
    row = _fetchone("SELECT * FROM users WHERE username=?", (target_uname,))
    if not row:
        await safe_send(context.bot, msg.chat_id, "❌ Пользователь не найден.")
        return
    await send_profile(update, context, row, is_self=(update.effective_user.id == row["user_id"]))


# ============================================================
# 7. РЕДАКТОР ПРОФИЛЯ
# ============================================================

async def edit_menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if msg.chat.type != "private":
        await safe_send(context.bot, msg.chat_id, "✏️ Редактор профиля доступен в ЛС.")
        return
    await safe_send(context.bot, msg.chat_id, "✏️ Выбери, что редактировать:",
                    reply_markup=profile_edit_kb())


async def edit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = register_user(q.from_user)
    if data == "edit_close":
        await safe_edit(q, "✏️ Редактор закрыт.")
        return
    if data == "edit_statuses":
        await show_statuses(update, context)
        return
    if data == "edit_nickname":
        context.user_data["editing_field"] = "nickname"
        await safe_edit(q, "Введи новый ник:")
    elif data == "edit_pronouns":
        context.user_data["editing_field"] = "pronouns"
        await safe_edit(q, "Введи местоимения:")
    elif data == "edit_bio":
        context.user_data["editing_field"] = "bio"
        await safe_edit(q, "Введи описание:")
    elif data == "edit_add_photo":
        context.user_data["editing_field"] = "add_photo"
        await safe_edit(q, "Отправь фото:")
    elif data == "edit_del_photo":
        photos = [i for i in range(1, 6) if user[f"photo{i}"]]
        if not photos:
            await safe_edit(q, "Нет фото.")
            return
        buttons = [[InlineKeyboardButton(f"Фото {i}", callback_data=f"delphoto_{i}")] for i in photos]
        await safe_edit(q, "Какое фото удалить?", reply_markup=InlineKeyboardMarkup(buttons))
    elif data.startswith("delphoto_"):
        idx = int(data.split("_")[1])
        _exec(f"UPDATE users SET photo{idx}=NULL WHERE user_id=?", (q.from_user.id,))
        _commit()
        await safe_edit(q, "Фото удалено.")


async def edit_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    field = context.user_data.get("editing_field")
    if not field or field == "add_photo":
        return False
    msg = update.effective_message
    text = msg.text.strip()
    if field in ("nickname", "pronouns", "bio"):
        _exec(f"UPDATE users SET {field}=? WHERE user_id=?", (text, update.effective_user.id))
        _commit()
        await safe_send(context.bot, msg.chat_id, "✅ Сохранено.")
        context.user_data.pop("editing_field", None)
        return True
    return False


async def edit_photo_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    field = context.user_data.get("editing_field")
    if field != "add_photo":
        return False
    msg = update.effective_message
    if not msg.photo:
        return False
    user = register_user(update.effective_user)
    file_id = msg.photo[-1].file_id
    max_slots = 5 if has_plus(user) else 3
    for i in range(1, max_slots + 1):
        if not user[f"photo{i}"]:
            _exec(f"UPDATE users SET photo{i}=? WHERE user_id=?", (file_id, update.effective_user.id))
            _commit()
            await safe_send(context.bot, msg.chat_id, "✅ Фото добавлено.")
            context.user_data.pop("editing_field", None)
            return True
    await safe_send(context.bot, msg.chat_id, "❌ Нет свободного слота для фото.")
    return True


# ============================================================
# 8. МАГАЗИН
# ============================================================

def shop_page1_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"ICHORLING BUDDY — {ICHORLING_PRICE} 🖤",
                              callback_data=f"buy_ichorling:{uid}")],
        [InlineKeyboardButton("➡️ Дальше", callback_data=f"shop_page:2:{uid}")],
    ])


def shop_page2_kb(uid: int) -> InlineKeyboardMarkup:
    rows = []
    for stars, ichor in STAR_PACKS.items():
        rows.append([InlineKeyboardButton(
            f"{stars} ⭐ → {ichor} 🖤", callback_data=f"buy_stars:{stars}:{uid}")])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data=f"shop_page:1:{uid}"),
                 InlineKeyboardButton("➡️ Дальше", callback_data=f"shop_page:3:{uid}")])
    return InlineKeyboardMarkup(rows)


def shop_page3_kb(uid: int) -> InlineKeyboardMarkup:
    rows = []
    for row in _fetchall("SELECT * FROM shop_stock ORDER BY slot"):
        rows.append([InlineKeyboardButton(
            f"{row['status_emoji']} {row['status_name']} — {row['price']} 🎞️",
            callback_data=f"buy_status:{row['slot']}:{uid}")])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data=f"shop_page:2:{uid}"),
                 InlineKeyboardButton("➡️ Дальше", callback_data=f"shop_page:4:{uid}")])
    return InlineKeyboardMarkup(rows)


def shop_page4_kb(uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"DANDY’S PLUS — {PLUS_PRICE_ICHOR} 🖤 / {PLUS_PRICE_STARS} ⭐",
                              callback_data=f"buy_plus:{uid}")],
        [InlineKeyboardButton(f"Сертификат — {HANDLER_PRICE_ICHOR} 🖤 / {HANDLER_PRICE_STARS} ⭐",
                              callback_data=f"buy_certificate:{uid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data=f"shop_page:3:{uid}")],
    ])


SHOP_PAGES = {1: shop_page1_kb, 2: shop_page2_kb, 3: shop_page3_kb, 4: shop_page4_kb}
SHOP_TITLES = {
    1: "🛒 МАГАЗИН (1/4) — ICHORLING BUDDY",
    2: "🛒 МАГАЗИН (2/4) — Паки ⭐",
    3: "🛒 МАГАЗИН (3/4) — Статусы",
    4: "🛒 МАГАЗИН (4/4) — PLUS / Сертификат",
}


async def shop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = update.effective_user.id
    await safe_send(context.bot, msg.chat_id, SHOP_TITLES[1], reply_markup=shop_page1_kb(uid))


async def shop_page_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    parts = q.data.split(":")
    page = int(parts[1])
    author_id = int(parts[2])
    if q.from_user.id != author_id:
        await q.answer("Кнопка адресована другому пользователю!", show_alert=True)
        return
    await q.answer()
    await safe_edit(q, SHOP_TITLES.get(page, "🛒"), reply_markup=SHOP_PAGES[page](author_id))


async def shop_buy_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data
    uid = q.from_user.id
    user = register_user(q.from_user)

    # проверка author_id
    parts = data.split(":")
    author_id = int(parts[-1])
    if uid != author_id:
        await q.answer("Кнопка адресована другому пользователю!", show_alert=True)
        return
    await q.answer()

    kind = parts[0]
    if kind == "buy_ichorling":
        if (user["ichor"] or 0) < ICHORLING_PRICE:
            await q.answer("❌ Недостаточно ихора.", show_alert=True)
            return
        _exec("UPDATE users SET ichor=ichor-? WHERE user_id=?", (ICHORLING_PRICE, uid))
        _commit()
        context.user_data["ich_naming"] = True
        await safe_send(context.bot, q.message.chat_id, "👁️‍🗨️ Напиши имя для ихорлинга:")
    elif kind == "buy_stars":
        stars = int(parts[1])
        ichor = STAR_PACKS.get(stars)
        if not ichor:
            await q.answer("❌ Пак не найден.", show_alert=True)
            return
        try:
            await context.bot.send_invoice(
                chat_id=q.message.chat_id,
                title=f"{ichor} 🖤 ихора",
                description=f"Пак {stars} ⭐",
                payload=f"stars_{stars}_{uid}",
                provider_token="",
                currency=STARS_CURRENCY,
                prices=[LabeledPrice(label=f"{stars} ⭐", amount=stars)],
            )
        except Exception as e:
            logger.warning(f"invoice: {e}")
            await q.answer("❌ Ошибка отправки счёта.", show_alert=True)
    elif kind == "buy_status":
        slot = int(parts[1])
        row = _fetchone("SELECT * FROM shop_stock WHERE slot=?", (slot,))
        if not row:
            await q.answer("❌ Статус недоступен.", show_alert=True)
            return
        price = row["price"]
        if (user["tapes"] or 0) < price:
            await q.answer("❌ Недостаточно кассет.", show_alert=True)
            return
        _exec("UPDATE users SET tapes=tapes-? WHERE user_id=?", (price, uid))
        _exec("INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
              (uid, row["status_name"], row["status_emoji"], now_ts()))
        _exec("DELETE FROM shop_stock WHERE slot=?", (slot,))
        _commit()
        await safe_send(context.bot, q.message.chat_id, "✅ Куплено!")
    elif kind == "buy_plus":
        # оплата ихором (50) или звездами (30)
        if (user["ichor"] or 0) >= PLUS_PRICE_ICHOR:
            _exec("UPDATE users SET ichor=ichor-? WHERE user_id=?", (PLUS_PRICE_ICHOR, uid))
            _exec("UPDATE users SET plus_until=? WHERE user_id=?",
                  (max(now_ts(), user["plus_until"] or 0) + PLUS_DAYS * 86400, uid))
            _commit()
            await safe_send(context.bot, q.message.chat_id, "✅ DANDY’S PLUS активирован!")
        else:
            try:
                await context.bot.send_invoice(
                    chat_id=q.message.chat_id,
                    title=f"DANDY’S PLUS на {PLUS_DAYS} дней",
                    description="Подписка DANDY’S PLUS",
                    payload=f"plus_{uid}",
                    provider_token="",
                    currency=STARS_CURRENCY,
                    prices=[LabeledPrice(label="PLUS", amount=PLUS_PRICE_STARS)],
                )
            except Exception as e:
                logger.warning(f"plus invoice: {e}")
    elif kind == "buy_certificate":
        if (user["ichor"] or 0) >= HANDLER_PRICE_ICHOR:
            _exec("UPDATE users SET ichor=ichor-? WHERE user_id=?", (HANDLER_PRICE_ICHOR, uid))
            _exec("UPDATE users SET certificate_until=? WHERE user_id=?",
                  (max(now_ts(), user["certificate_until"] or 0) + HANDLER_DAYS * 86400, uid))
            _commit()
            await safe_send(context.bot, q.message.chat_id, "✅ Сертификат активирован!")
        else:
            try:
                await context.bot.send_invoice(
                    chat_id=q.message.chat_id,
                    title=f"Сертификат на {HANDLER_DAYS} дней",
                    description="Сертификат (2 ихорлинга)",
                    payload=f"cert_{uid}",
                    provider_token="",
                    currency=STARS_CURRENCY,
                    prices=[LabeledPrice(label="Сертификат", amount=HANDLER_PRICE_STARS)],
                )
            except Exception as e:
                logger.warning(f"cert invoice: {e}")


# ============================================================
# 9. TELEGRAM STARS
# ============================================================

async def pre_checkout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.pre_checkout_query
    await q.answer(ok=True)


async def successful_payment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.successful_payment:
        return
    sp = msg.successful_payment
    charge_id = sp.telegram_payment_charge_id
    exists = _fetchone("SELECT id FROM star_payments WHERE telegram_payment_charge_id=?", (charge_id,))
    if exists:
        return
    payload = sp.invoice_payload or ""
    uid = msg.from_user.id
    _exec("""INSERT INTO star_payments
             (user_id,payload,amount,currency,telegram_payment_charge_id,
              provider_payment_charge_id,created_at)
             VALUES (?,?,?,?,?,?,?)""",
          (uid, payload, sp.total_amount, sp.currency, charge_id,
           sp.provider_payment_charge_id, now_ts()))
    _commit()

    if payload.startswith("stars_"):
        _, stars_s, _uid = payload.split("_")
        stars = int(stars_s)
        ichor = STAR_PACKS.get(stars, 0)
        _exec("UPDATE users SET ichor=ichor+? WHERE user_id=?", (ichor, uid))
        _commit()
        await safe_send(context.bot, msg.chat_id, f"✅ Начислено {ichor} 🖤 ихора!")
    elif payload.startswith("plus_"):
        _exec("UPDATE users SET plus_until=MAX(IFNULL(plus_until,0),?) + ? WHERE user_id=?",
              (now_ts(), PLUS_DAYS * 86400, uid))
        _commit()
        await safe_send(context.bot, msg.chat_id, "✅ DANDY’S PLUS активирован!")
    elif payload.startswith("cert_"):
        _exec("UPDATE users SET certificate_until=MAX(IFNULL(certificate_until,0),?) + ? WHERE user_id=?",
              (now_ts(), HANDLER_DAYS * 86400, uid))
        _commit()
        await safe_send(context.bot, msg.chat_id, "✅ Сертификат активирован!")


# ============================================================
# 10. /SetDeal /Deldeal
# ============================================================

async def setdeal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    if update.effective_message.chat.type != "private":
        return
    context.user_data["deal_state"] = {"step": 1}
    await safe_send(context.bot, update.effective_message.chat_id, "Введи название сделки:")


async def deldeal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    args = context.args
    if not args:
        await safe_send(context.bot, update.effective_message.chat_id, "❌ /deldeal <id>")
        return
    try:
        did = int(args[0])
    except ValueError:
        return
    _exec("UPDATE deals SET active=0 WHERE id=?", (did,))
    _commit()
    await safe_send(context.bot, update.effective_message.chat_id, "✅ Удалено.")


async def deal_state_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    state = context.user_data.get("deal_state")
    if not state:
        return False
    msg = update.effective_message
    text = msg.text or ""
    step = state["step"]
    if step == 1:
        state["title"] = text
        state["step"] = 2
        await safe_send(context.bot, msg.chat_id, "Тип сделки (ихор/кассеты/статус):")
    elif step == 2:
        state["deal_type"] = text
        state["step"] = 3
        await safe_send(context.bot, msg.chat_id, "Цель (username/status name):")
    elif step == 3:
        state["target"] = text
        state["step"] = 4
        await safe_send(context.bot, msg.chat_id, "Цена (число):")
    elif step == 4:
        try:
            state["price"] = int(text)
        except ValueError:
            await safe_send(context.bot, msg.chat_id, "❌ Число.")
            return True
        state["step"] = 5
        await safe_send(context.bot, msg.chat_id, "Валюта (tapes/ichor/stars):")
    elif step == 5:
        state["currency"] = text
        state["step"] = 6
        await safe_send(context.bot, msg.chat_id, "Срок (3м / 2ч / 1д):")
    elif step == 6:
        dur = parse_duration(text)
        if dur <= 0:
            await safe_send(context.bot, msg.chat_id, "❌ Неверный срок.")
            return True
        _exec("""INSERT INTO deals (title,deal_type,target,price,currency,expires_at,created_at,active)
                 VALUES (?,?,?,?,?,?,?,1)""",
              (state["title"], state["deal_type"], state["target"], state["price"],
               state["currency"], now_ts() + dur, now_ts()))
        _commit()
        context.user_data.pop("deal_state", None)
        await safe_send(context.bot, msg.chat_id, "✅ Сделка создана.")
    return True


# ============================================================
# 11. ИХОРЛИНГИ
# ============================================================

async def ich_naming_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data.get("ich_naming"):
        return False
    msg = update.effective_message
    name = (msg.text or "").strip()[:32]
    if not name:
        return False
    uid = update.effective_user.id
    # проверим, что ихор списан ранее
    _exec("""INSERT INTO ichorlings (user_id,name,created_at,last_income)
             VALUES (?,?,?,?)""", (uid, name, now_ts(), now_ts()))
    _commit()
    context.user_data.pop("ich_naming", None)
    await safe_send(context.bot, msg.chat_id, f"👁️‍🗨️ Ихорлинг «{name}» создан!")
    return True


async def ichorlings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if msg.chat.type != "private":
        await safe_send(context.bot, msg.chat_id, "👁️‍🗨️ Только в ЛС.")
        return
    uid = update.effective_user.id
    pets = _fetchall("SELECT * FROM ichorlings WHERE user_id=?", (uid,))
    if not pets:
        await safe_send(context.bot, msg.chat_id, "👁️‍🗨️ У тебя нет ихорлингов.")
        return
    buttons = []
    for p in pets:
        mark = "✅ " if p["equipped"] else ""
        buttons.append([InlineKeyboardButton(f"{mark}{p['name']} (ур.{p['level']})",
                                             callback_data=f"ich_equip:{p['id']}")])
    await safe_send(context.bot, msg.chat_id, "👁️‍🗨️ Твои ихорлинги:",
                    reply_markup=InlineKeyboardMarkup(buttons))


async def ich_equip_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    pid = int(q.data.split(":")[1])
    uid = q.from_user.id
    pet = _fetchone("SELECT * FROM ichorlings WHERE id=? AND user_id=?", (pid, uid))
    if not pet:
        return
    user = get_user(uid)
    limit = 2 if has_certificate(user) else 1
    equipped = _fetchall("SELECT * FROM ichorlings WHERE user_id=? AND equipped=1", (uid,))
    if pet["equipped"]:
        _exec("UPDATE ichorlings SET equipped=0 WHERE id=?", (pid,))
        _commit()
        await safe_edit(q, "Снят.")
        return
    if len(equipped) >= limit:
        await q.answer("❌ Достигнут лимит.", show_alert=True)
        return
    _exec("UPDATE ichorlings SET equipped=1 WHERE id=?", (pid,))
    _commit()
    await safe_edit(q, "✅ Надет.")


ICH_ACTIONS = ["погладить", "покормить", "обнять", "поиграть", "поговорить",
               "спеть", "пощекотать", "укусить", "полечить", "разбудить"]


async def ich_action_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    m = re.match(r"^/?их(?:орлинг)?\s+(\w+)", text)
    if not m:
        return False
    action = m.group(1)
    if action not in ICH_ACTIONS:
        return False
    uid = update.effective_user.id
    pet = _fetchone("SELECT * FROM ichorlings WHERE user_id=? AND equipped=1", (uid,))
    if not pet:
        await safe_send(context.bot, msg.chat_id, "❌ Нет активного ихорлинга.")
        return True
    last = pet["last_income"] or 0
    user = get_user(uid)
    last_action = user["ichorling_last_action"] or 0
    if now_ts() - last_action < ICHORLING_ACTION_CD:
        rem = ICHORLING_ACTION_CD - (now_ts() - last_action)
        await safe_send(context.bot, msg.chat_id,
                        f"⏳ Следующее действие через {fmt_duration(rem)}.")
        return True
    xp_gain = random.randint(*ICHORLING_XP_PER_ACTION)
    new_xp = pet["xp"] + xp_gain
    level = pet["level"]
    leveled = False
    reward = 0
    status_given = False
    while new_xp >= ICHORLING_XP_PER_LEVEL:
        new_xp -= ICHORLING_XP_PER_LEVEL
        level += 1
        leveled = True
    _exec("UPDATE ichorlings SET xp=?, level=? WHERE id=?", (new_xp, level, pet["id"]))
    _exec("UPDATE users SET ichorling_last_action=? WHERE user_id=?", (now_ts(), uid))
    _commit()

    if leveled:
        if level % 3 == 0:
            status_given = True
            _exec("""INSERT OR IGNORE INTO user_statuses
                     (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)""",
                  (uid, "ИХОРЛИНГЕР", "👁️‍🗨️", now_ts()))
            _commit()
        else:
            reward = random.randint(25, 80)
            _exec("UPDATE users SET tapes=tapes+? WHERE user_id=?", (reward, uid))
            _commit()

    header = f"{action.capitalize()} 👁️‍🗨️ {pet['name']}!\n+{xp_gain} XP"
    if leveled and status_given:
        await safe_send(context.bot, msg.chat_id,
                        f"{header}\n\n🎁 Уровень {level}! Получен статус 👁️‍🗨️ ИХОРЛИНГЕР!")
    elif leveled:
        await safe_send(context.bot, msg.chat_id,
                        f"{header}\n\n🎁 Уровень {level}! +{reward} 🎞️ кассет!")
    else:
        await safe_send(context.bot, msg.chat_id, header)
    return True


async def ichorling_income_loop(app: Application):
    while True:
        try:
            await asyncio.sleep(300)
            equipped = _fetchall("SELECT * FROM ichorlings WHERE equipped=1")
            for pet in equipped:
                interval = random.randint(ICHORLING_INCOME_MIN_SEC, ICHORLING_INCOME_MAX_SEC)
                if now_ts() - (pet["last_income"] or 0) < interval:
                    continue
                income = random.randint(ICHORLING_INCOME_MIN, ICHORLING_INCOME_MAX)
                _exec("UPDATE users SET tapes=tapes+? WHERE user_id=?", (income, pet["user_id"]))
                _exec("UPDATE ichorlings SET last_income=? WHERE id=?", (now_ts(), pet["id"]))
                _commit()
                try:
                    await app.bot.send_message(
                        chat_id=pet["user_id"],
                        text=f"👁️‍🗨️ {pet['name']} принес тебе {income} 🎞️ кассет!")
                except Exception as e:
                    logger.warning(f"income dm: {e}")
        except Exception as e:
            logger.warning(f"income loop: {e}")


# ============================================================
# 12. ОТНОШЕНИЯ
# ============================================================

async def relationships_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = update.effective_user.id
    if msg.reply_to_message:
        target = msg.reply_to_message.from_user
        if target.id == uid:
            await safe_send(context.bot, msg.chat_id, "❌ Нельзя себе.")
            return
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("Да", callback_data=f"rel_yes:{uid}:{target.id}"),
            InlineKeyboardButton("Нет", callback_data=f"rel_no:{uid}:{target.id}"),
        ]])
        await safe_send(context.bot, msg.chat_id,
                        f"💐 {display_name(get_user(uid))} предлагает отношения {target.first_name}!",
                        reply_markup=kb)
        return
    user = get_user(uid)
    if user and user["partner_id"]:
        p = get_user(user["partner_id"])
        if p:
            await safe_send(context.bot, msg.chat_id,
                            f"💐 Ты в отношениях с {display_name(p)}.")
            return
    await safe_send(context.bot, msg.chat_id, "💐 Ответь на сообщение, чтобы предложить отношения.")


async def rel_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    parts = data.split(":")
    action = parts[0]
    proposer_id = int(parts[1])
    target_id = int(parts[2])
    if q.from_user.id != target_id:
        await q.answer("Кнопка адресована другому пользователю!", show_alert=True)
        return
    if action == "rel_no":
        await safe_edit(q, "💔 Отказ.")
        return
    # yes
    _exec("UPDATE users SET partner_id=?, relationship_since=?, married=0, partner_points=0 WHERE user_id=?",
          (target_id, now_ts(), proposer_id))
    _exec("UPDATE users SET partner_id=?, relationship_since=?, married=0, partner_points=0 WHERE user_id=?",
          (proposer_id, now_ts(), target_id))
    _commit()
    await safe_edit(q, "💐 Теперь вы в отношениях!")


async def breakup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = update.effective_user.id
    user = register_user(update.effective_user)
    if not user["partner_id"]:
        await safe_send(context.bot, msg.chat_id, "💔 Ты не в отношениях.")
        return
    p = get_user(user["partner_id"])
    timer = fmt_duration_hm(now_ts() - (user["relationship_since"] or now_ts()))
    _exec("UPDATE users SET partner_id=0, relationship_since=0, married=0, partner_points=0 WHERE user_id IN (?,?)",
          (uid, user["partner_id"]))
    _commit()
    await safe_send(context.bot, msg.chat_id,
                    f"💔 {display_name(user)} и {display_name(p)} расстались.\n"
                    f"💐 Длилось: {timer}")


async def topcouples_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    rows = _fetchall("""SELECT * FROM users WHERE partner_id>0 AND user_id<partner_id
                        ORDER BY partner_points DESC LIMIT 10""")
    if not rows:
        await safe_send(context.bot, msg.chat_id, "💐 ТОП ПАРОЧЕК\n\nПока пусто.")
        return
    lines = ["💐 ТОП ПАРОЧЕК", ""]
    for i, r in enumerate(rows, 1):
        p = get_user(r["partner_id"])
        if not p:
            continue
        lines.append(f"{i}. {display_name(r)} + {display_name(p)} — {r['partner_points']} очков")
    await safe_send(context.bot, msg.chat_id, "\n".join(lines))


async def handle_partner_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    msg = update.effective_message
    if not msg or not msg.reply_to_message:
        return False
    uid = update.effective_user.id
    target = msg.reply_to_message.from_user
    user = get_user(uid)
    if not user or not user["partner_id"]:
        return False
    if user["partner_id"] != target.id:
        return False
    _exec("UPDATE users SET partner_points=partner_points+? WHERE user_id IN (?,?)",
          (PARTNER_POINTS_PER_REPLY, uid, target.id))
    _commit()
    # проверка свадьбы
    user = get_user(uid)
    if not user["married"] and (user["partner_points"] or 0) >= MARRIAGE_POINTS:
        p = get_user(user["partner_id"])
        if p:
            _exec("UPDATE users SET married=1 WHERE user_id IN (?,?)", (uid, target.id))
            _commit()
            await safe_send(context.bot, msg.chat_id,
                            f"💍 {display_name(user)} и {display_name(p)} поженились! 🎉")
    return False


# ============================================================
# 13. ПЕРЕДАЧА ВАЛЮТЫ
# ============================================================

async def transfer_ichor(update, context, target_id, amount) -> bool:
    msg = update.effective_message
    uid = update.effective_user.id
    if target_id == uid:
        await safe_send(context.bot, msg.chat_id, "❌ Нельзя себе.")
        return True
    if amount < TRANSFER_ICHOR_MIN:
        await safe_send(context.bot, msg.chat_id, f"❌ Минимум {TRANSFER_ICHOR_MIN} 🖤.")
        return True
    user = get_user(uid)
    if (user["ichor"] or 0) < amount:
        await safe_send(context.bot, msg.chat_id, "❌ Недостаточно ихора.")
        return True
    commission = int(amount * TRANSFER_ICHOR_COMMISSION)
    net = amount - commission
    _exec("UPDATE users SET ichor=ichor-? WHERE user_id=?", (amount, uid))
    _exec("UPDATE users SET ichor=ichor+? WHERE user_id=?", (net, target_id))
    _commit()
    t = get_user(target_id)
    await safe_send(context.bot, msg.chat_id,
                    f"✅ {display_name(user)} передал {display_name(t)} {amount} 🖤 (комиссия {commission} 🖤)")
    return True


async def transfer_tapes(update, context, target_id, amount) -> bool:
    msg = update.effective_message
    uid = update.effective_user.id
    if target_id == uid:
        await safe_send(context.bot, msg.chat_id, "❌ Нельзя себе.")
        return True
    if amount < TRANSFER_TAPES_MIN:
        await safe_send(context.bot, msg.chat_id, f"❌ Минимум {TRANSFER_TAPES_MIN} 🎞️.")
        return True
    user = get_user(uid)
    if (user["tapes"] or 0) < amount:
        await safe_send(context.bot, msg.chat_id, "❌ Недостаточно кассет.")
        return True
    commission = int(amount * TRANSFER_TAPES_COMMISSION)
    net = amount - commission
    _exec("UPDATE users SET tapes=tapes-? WHERE user_id=?", (amount, uid))
    _exec("UPDATE users SET tapes=tapes+? WHERE user_id=?", (net, target_id))
    _commit()
    t = get_user(target_id)
    await safe_send(context.bot, msg.chat_id,
                    f"✅ {display_name(user)} передал {display_name(t)} {amount} 🎞️ (комиссия {commission} 🎞️)")
    return True


async def transfer_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip()
    m = re.match(r"^передать\s+(ихор|кассеты)\s+(?:@(\w+)|(\d+))?\s*(\d+)?", text, re.IGNORECASE)
    if not m:
        # reply-формат: «передать ихор 10»
        m2 = re.match(r"^передать\s+(ихор|кассеты)\s+(\d+)", text, re.IGNORECASE)
        if not m2 or not msg.reply_to_message:
            return False
        currency = m2.group(1).lower()
        amount = int(m2.group(2))
        target_id = msg.reply_to_message.from_user.id
    else:
        currency = m.group(1).lower()
        if m.group(2):
            tname = m.group(2)
            t = _fetchone("SELECT * FROM users WHERE username=?", (tname,))
            if not t:
                await safe_send(context.bot, msg.chat_id, "❌ Пользователь не найден.")
                return True
            target_id = t["user_id"]
        elif m.group(3):
            target_id = int(m.group(3))
        else:
            return False
        if m.group(4):
            amount = int(m.group(4))
        else:
            return False
    if currency == "ихор":
        return await transfer_ichor(update, context, target_id, amount)
    else:
        return await transfer_tapes(update, context, target_id, amount)


# ============================================================
# 14. ЛАЙКИ
# ============================================================

async def like_handler(update, context) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    target_id = None
    if text.startswith("лайк"):
        m = re.search(r"@(\w+)", text)
        if m:
            t = _fetchone("SELECT * FROM users WHERE username=?", (m.group(1),))
            if t:
                target_id = t["user_id"]
        elif msg.reply_to_message:
            target_id = msg.reply_to_message.from_user.id
    if not target_id:
        return False
    uid = update.effective_user.id
    if target_id == uid:
        await safe_send(context.bot, msg.chat_id, "❌ Нельзя себе.")
        return True
    exists = _fetchone("SELECT 1 FROM profile_likes WHERE from_user=? AND to_user=?", (uid, target_id))
    if exists:
        await safe_send(context.bot, msg.chat_id, "❌ Ты уже лайкал этого пользователя.")
        return True
    _exec("INSERT INTO profile_likes (from_user,to_user,created_at) VALUES (?,?,?)",
          (uid, target_id, now_ts()))
    _exec("UPDATE users SET likes=likes+1 WHERE user_id=?", (target_id,))
    _commit()
    u = get_user(uid)
    t = get_user(target_id)
    await safe_send(context.bot, msg.chat_id,
                    f"❤️ {display_name(u)} поставил лайк {display_name(t)}! "
                    f"Теперь у него {t['likes'] or 0} 👍")
    return True


# ============================================================
# 15. РЕПОРТЫ
# ============================================================

async def report_handler(update, context) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    if not (text.startswith("реп ") or text.startswith("репорт ") or text == "реп"):
        return False
    target_id = None
    if msg.reply_to_message:
        target_id = msg.reply_to_message.from_user.id
    else:
        m = re.search(r"@(\w+)", text)
        if m:
            t = _fetchone("SELECT * FROM users WHERE username=?", (m.group(1),))
            if t:
                target_id = t["user_id"]
    if not target_id:
        return False
    uid = update.effective_user.id
    sender = get_user(uid)
    target = get_user(target_id)
    chat = msg.chat
    chat_title = chat.title or chat.full_name or str(chat.id)
    link = f"https://t.me/c/{str(chat.id).replace('-100','')}/{msg.message_id}"
    src_text = (msg.reply_to_message.text if msg.reply_to_message and msg.reply_to_message.text
                else msg.text)
    _exec("""INSERT INTO reports (from_user,target_user,chat_id,message_id,reason,created_at)
             VALUES (?,?,?,?,?,?)""",
          (uid, target_id, chat.id, msg.message_id, text, now_ts()))
    _commit()
    report_text = (
        f"🚨 РЕПОРТ\n"
        f"От: {display_name(sender)}\n"
        f"На: {display_name(target)}\n"
        f"Чат: {chat_title}\n"
        f"Ссылка: {link}\n"
        f"Текст: {src_text}"
    )
    await safe_send(context.bot, OWNER_ID, report_text)
    return True


# ============================================================
# 16. НАКАЗАНИЯ
# ============================================================

async def punishment_handler(update, context) -> bool:
    msg = update.effective_message
    if not msg.reply_to_message:
        return False
    text = (msg.text or "").strip().lower()
    if not text:
        return False
    parts = text.split(maxsplit=2)
    command = parts[0]
    admin = get_user(update.effective_user.id)
    if not is_admin(admin):
        return False

    labels = {"бан": "🔨 Бан", "мут": "🔇 Мут", "кик": "👢 Кик", "варн": "⚠️ Варн"}
    if command not in labels and not command.startswith("варн"):
        return False

    target = msg.reply_to_message.from_user
    target_row = get_user(target.id) or register_user(target)
    duration = 0
    reason = ""
    if len(parts) > 1 and parts[1]:
        duration = parse_duration(parts[1])
    if len(parts) > 2:
        reason = " " + parts[2]

    # для бан/мут: если команда без срока — default 1ч
    if command in ("бан", "мут") and duration == 0:
        duration = 3600
    if command == "кик":
        duration = 0

    duration_text = f" на {fmt_duration(duration)}" if duration else ""
    reason_text = f" (причина: {reason.strip()})" if reason else ""

    if command == "варн" or command.startswith("варн"):
        warns = (target_row["warns"] or 0) + 1
        label = f"⚠️ Варн ({warns}/3)"
        _exec("UPDATE users SET warns=? WHERE user_id=?", (warns, target.id))
        _commit()
        await safe_send(context.bot, msg.chat_id,
                        f"{label} для {display_name(target_row)}{duration_text}{reason_text}")
        if warns >= 3:
            new_rep = max(0, (target_row["reputation"] or 0) - 25)
            _exec("UPDATE users SET reputation=?, warns=0 WHERE user_id=?", (new_rep, target.id))
            _commit()
            await safe_send(context.bot, msg.chat_id,
                            f"⚠️ 3-й варн! {display_name(target_row)}: реп -25 (теперь {new_rep}/100).")
        return True

    label = labels[command]
    _exec("""INSERT INTO punishments (user_id,admin_id,type,duration,reason,created_at,expires_at)
             VALUES (?,?,?,?,?,?,?)""",
          (target.id, update.effective_user.id, command, duration, reason.strip(),
           now_ts(), now_ts() + duration if duration else 0))
    _commit()

    if command == "бан":
        try:
            await context.bot.ban_chat_member(msg.chat_id, target.id)
        except Exception as e:
            logger.warning(f"ban: {e}")
    elif command == "мут":
        try:
            perms = ChatPermissions(can_send_messages=False)
            await context.bot.restrict_chat_member(msg.chat_id, target.id, perms,
                                                   until_date=now_ts() + duration)
        except Exception as e:
            logger.warning(f"mute: {e}")
    elif command == "кик":
        try:
            await context.bot.ban_chat_member(msg.chat_id, target.id)
            await context.bot.unban_chat_member(msg.chat_id, target.id)
        except Exception as e:
            logger.warning(f"kick: {e}")

    await safe_send(context.bot, msg.chat_id,
                    f"{label} для {display_name(target_row)}{duration_text}{reason_text}")
    return True


# ============================================================
# 17. GIFTSHOP
# ============================================================

async def giftshop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    rows = _fetchall("SELECT * FROM giftshop_stock ORDER BY slot")
    if not rows:
        await safe_send(context.bot, msg.chat_id, "🎁 Giftshop пуст.")
        return
    buttons = [[InlineKeyboardButton(f"{r['status_emoji']} {r['status_name']} — {r['price']} 🎞️",
                                     callback_data=f"gift_buy:{r['slot']}")] for r in rows]
    await safe_send(context.bot, msg.chat_id, "🎁 GIFTSHOP:", reply_markup=InlineKeyboardMarkup(buttons))


async def gift_buy_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    slot = int(q.data.split(":")[1])
    row = _fetchone("SELECT * FROM giftshop_stock WHERE slot=?", (slot,))
    if not row:
        await q.answer("❌", show_alert=True)
        return
    user = register_user(q.from_user)
    if (user["tapes"] or 0) < row["price"]:
        await q.answer("❌ Недостаточно кассет.", show_alert=True)
        return
    _exec("UPDATE users SET tapes=tapes-? WHERE user_id=?", (row["price"], q.from_user.id))
    _exec("INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
          (q.from_user.id, row["status_name"], row["status_emoji"], now_ts()))
    _exec("DELETE FROM giftshop_stock WHERE slot=?", (slot,))
    _commit()
    await safe_send(context.bot, q.message.chat_id, "✅ Куплено!")


async def gift_give_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Подарок 1250 🎞️ за 500 🔴."""
    q = update.callback_query
    await q.answer()
    parts = q.data.split(":")
    if parts[0] != "gift_give":
        return
    target_id = int(parts[1])
    uid = q.from_user.id
    if uid == target_id:
        await q.answer("❌ Нельзя себе.", show_alert=True)
        return
    user = get_user(uid)
    if (user["toys"] or 0) < 500:
        await q.answer("❌ Недостаточно игрушек.", show_alert=True)
        return
    _exec("UPDATE users SET toys=toys-500 WHERE user_id=?", (uid,))
    _exec("UPDATE users SET tapes=tapes+1250 WHERE user_id=?", (target_id,))
    _commit()
    t = get_user(target_id)
    await safe_send(context.bot, q.message.chat_id,
                    f"🎁 ВАМ ПОДАРОК! {display_name(user)} отправил 1250 🎞️!")


async def gift_awaiting_target_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data.get("gift_awaiting_target"):
        return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    m = re.search(r"@(\w+)", text)
    if not m:
        return False
    t = _fetchone("SELECT * FROM users WHERE username=?", (m.group(1),))
    if not t:
        await safe_send(context.bot, msg.chat_id, "❌ Пользователь не найден.")
        return True
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🎁 Подарить 1250 🎞️ за 500 🔴",
                             callback_data=f"gift_give:{t['user_id']}")]])
    context.user_data.pop("gift_awaiting_target", None)
    await safe_send(context.bot, msg.chat_id,
                    f"🎁 Подарок для {display_name(t)}:", reply_markup=kb)
    return True


async def giftshop_rotation_loop(app: Application):
    """Ротация giftshop каждые 12 часов (7:00/19:00)."""
    while True:
        try:
            await asyncio.sleep(300)
            now = now_msk()
            if now.hour in (7, 19) and now.minute < 5:
                _exec("DELETE FROM giftshop_stock")
                catalog = [k for k, v in STATUS_CATALOG.items() if v[1] > 0]
                sample = random.sample(catalog, min(5, len(catalog)))
                for i, name in enumerate(sample, 1):
                    emoji, price, _ = STATUS_CATALOG[name]
                    _exec("""INSERT INTO giftshop_stock (slot,status_name,status_emoji,price,is_status)
                             VALUES (?,?,?,?,1)""", (i, name, emoji, price))
                _commit()
        except Exception as e:
            logger.warning(f"giftshop rotation: {e}")


# ============================================================
# 18. АДВЕНТ
# ============================================================

ADVENT = {
    3: ("toys", 50), 4: ("toys", 25), 5: ("status", "БЕЗДЕЛУШКА"),
    6: ("toys", 25), 7: ("boost", 24), 8: ("tapes", 100),
    9: ("toys", 25), 10: ("status", "ИСПОРЧЕННЫЙ ПОДАРОК"), 11: ("boost", 24),
    12: ("ichor", 5), 13: ("toys", 30), 14: ("toys", 50), 15: ("gigi_token", 1),
    16: ("tapes", 100), 17: ("toys", 50), 18: ("boost", 24), 19: ("ichor", 10),
    20: ("x3", 24), 21: ("toys", 50), 22: ("tapes", 200), 23: ("toys", 75),
    24: ("status", "ИДЕАЛЬНОЕ РОЖДЕСТВО"), 25: ("boost", 24), 26: ("ichor", 5),
    27: ("tapes", 100), 28: ("x3", 24), 29: ("toys", 25), 30: ("ichor", 5),
    31: ("status", "2 0 2 7"),
}


async def advent_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = register_user(update.effective_user)
    today = now_msk()
    day = today.day
    if day not in ADVENT:
        await safe_send(context.bot, msg.chat_id, "📅 Сегодня нет подарка.")
        return
    if user["advent_last"] == today.strftime("%Y-%m-%d"):
        await safe_send(context.bot, msg.chat_id, "📅 Уже забрал сегодня!")
        return
    kind, val = ADVENT[day]
    _exec("UPDATE users SET advent_last=? WHERE user_id=?",
          (today.strftime("%Y-%m-%d"), user["user_id"]))

    if kind == "toys":
        _exec("UPDATE users SET toys=toys+? WHERE user_id=?", (val, user["user_id"]))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 +{val} 🔴!"
    elif kind == "tapes":
        _exec("UPDATE users SET tapes=tapes+? WHERE user_id=?", (val, user["user_id"]))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 +{val} 🎞️!"
    elif kind == "ichor":
        _exec("UPDATE users SET ichor=ichor+? WHERE user_id=?", (val, user["user_id"]))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 +{val} 🖤!"
    elif kind == "boost":
        _exec("UPDATE users SET farm_boost_until=? WHERE user_id=?",
              (now_ts() + val * 3600, user["user_id"]))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 Бонус фермы {val}ч!"
    elif kind == "x3":
        _exec("UPDATE users SET farm_x3_until=? WHERE user_id=?",
              (now_ts() + val * 3600, user["user_id"]))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 Х3 {val}ч!"
    elif kind == "status":
        emoji = STATUS_CATALOG.get(val, ("✨", 0, False))[0]
        _exec("INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
              (user["user_id"], val, emoji, now_ts()))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 Статус {val}!"
    elif kind == "gigi_token":
        _exec("UPDATE users SET toys=toys+? WHERE user_id=?", (1, user["user_id"]))
        text = f"📅 Адвент — {day} декабря!\n\n🎁 +1 🔴!"
    else:
        text = f"📅 Адвент — {day} декабря!"
    _commit()
    await safe_send(context.bot, msg.chat_id, text)


# ============================================================
# 19. НГ-ИВЕНТ
# ============================================================

def ng_event_counter(user_row) -> None:
    """Каждые 25 сообщений → +2 🔴, лимит 50/сутки."""
    today = now_msk().strftime("%Y-%m-%d")
    toys_today = user_row["toys_today"] or 0
    toys_day = user_row["toys_day"] or ""
    if toys_day != today:
        toys_today = 0
        toys_day = today
    new_msgs = (user_row["msg_counter"] or 0) + 1
    if new_msgs >= 25:
        new_msgs = 0
        if toys_today < 50:
            gain = min(2, 50 - toys_today)
            toys_today += gain
            _exec("UPDATE users SET toys=toys+? WHERE user_id=?", (gain, user_row["user_id"]))
    _exec("UPDATE users SET msg_counter=?, toys_today=?, toys_day=? WHERE user_id=?",
          (new_msgs, toys_today, toys_day, user_row["user_id"]))
    _commit()


# ============================================================
# 20. ТОПЫ
# ============================================================

async def top_all_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    rows = _fetchall("SELECT * FROM users ORDER BY total_msgs DESC LIMIT 10")
    lines = ["🏆 ТОП ВСЯ (за всё время)", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {display_name(r)} — {r['total_msgs'] or 0} соо")
    await safe_send(context.bot, msg.chat_id, "\n".join(lines))


async def top_daily_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    rows = _fetchall("SELECT * FROM users ORDER BY daily_msgs DESC LIMIT 10")
    lines = ["🏆 ТОП ДЕНЬ (за сегодня)", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {display_name(r)} — {r['daily_msgs'] or 0} соо")
    total = sum((r["daily_msgs"] or 0) for r in rows)
    now = now_msk()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rem = int((tomorrow - now).total_seconds())
    lines += ["————————————",
              f"ВСЕГО СООБЩЕНИЙ: {total}",
              f"До сброса {fmt_duration_hm(rem)}."]
    await safe_send(context.bot, msg.chat_id, "\n".join(lines))


async def _daily_top_reset_loop(app: Application):
    last_day = ""
    while True:
        try:
            await asyncio.sleep(60)
            now = now_msk()
            today = now.strftime("%Y-%m-%d")
            if now.hour == 0 and now.minute < 5 and last_day != today:
                last_day = today
                rows = _fetchall("SELECT * FROM users ORDER BY daily_msgs DESC LIMIT 3")
                if rows:
                    rewards = []
                    for i, r in enumerate(rows, 1):
                        reward = DAILY_TOP_REWARDS.get(i, 0)
                        if reward:
                            _exec("UPDATE users SET ichor=ichor+? WHERE user_id=?",
                                  (reward, r["user_id"]))
                            rewards.append(f"{['🥇','🥈','🥉'][i-1]} {display_name(r)} — {r['daily_msgs']} соо!\n"
                                           f"Награда: {reward} ихора")
                    _commit()
                    if rewards:
                        text = ("🥇 ТОП ОБНОВИЛСЯ!\n"
                                "Вот награды топ-3 самым активным:\n\n"
                                + "\n".join(rewards)
                                + "\n\nНаграда зачислена топам на баланс.")
                        # найдём чат? — шлём в первый доступный чат не представляется возможным
                        # ДОПУЩЕНИЕ: сохраняем last_chat_id в settings, шлём туда
                        row = _fetchone("SELECT value FROM settings WHERE name='last_chat_id'")
                        if row:
                            try:
                                await app.bot.send_message(chat_id=int(row["value"]), text=text)
                            except Exception as e:
                                logger.warning(f"top reset send: {e}")
                _exec("UPDATE users SET daily_msgs=0, daily_day=?", (today,))
                _commit()
        except Exception as e:
            logger.warning(f"daily reset: {e}")


# ============================================================
# 21. START
# ============================================================

START_TEXT = (
    "🌼 Привет, {first_name}!\n\n"
    "Я Дэнди, рад видеть тебя в Gardenview Roleplay!\n\n"
    "🎞️ ферма / фарм — кассеты\n"
    "👤 мой профиль — свой профиль\n"
    "👤 профиль @username — чужой профиль\n"
    "✏️ редактировать профиль — ЛС\n"
    "🌟 мои статусы — статусы (ЛС)\n"
    "🖤 мои ихорлинги — питомцы\n"
    "🗣️ сплетня — случайная сплетня\n"
    "💐 отношения / 💔 развод\n"
    "⭐ +реп (ответом)\n"
    "🛒 магазин / shop\n"
    "🎁 ивент / giftshop\n"
    "📅 адвент / advent\n"
    "🏆 топ вся / топ день\n\n"
    "Удачного пребывания в Gardenview!"
)

WELCOME_TEXT = (
    "🌼 Новый посетитель Gardenview!\n\n"
    "Привет, {first_name}!\n"
    "Я Дэнди, добро пожаловать в мой сад!\n\n"
    "Осматривайся, знакомься с тунами и не забудь ознакомиться с правилами."
)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    tg_user = update.effective_user
    if not tg_user or not msg:
        return
    register_user(tg_user)
    args = context.args or []
    if args and args[0] == "edit":
        await edit_menu_cmd(update, context)
        return
    await safe_send(context.bot, msg.chat_id,
                    START_TEXT.format(first_name=tg_user.first_name or "друг"))


async def welcome_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.new_chat_members:
        return
    for m in msg.new_chat_members:
        if m.is_bot:
            continue
        register_user(m)
        await safe_send(context.bot, msg.chat_id,
                        WELCOME_TEXT.format(first_name=m.first_name or "друг"))


# ============================================================
# 22. СПЛЕТНИ
# ============================================================

GOSSIP_DIALOGS = [
    "Говорят, Дэнди видели ночью в саду с фонариком… что он там искал?",
    "Слышал(а), что ихорлинги иногда шепчутся по ночам о своих хозяевах.",
    "Кто-то оставил в беседке пирожок с предсказанием. Внутри было написано: «Ты справишься».",
    "Поговаривают, что в старом фонтане живёт призрак, который любит считать кассеты.",
    "Один тунец уверял, что видел радугу зимой. Ему до сих пор не верят.",
    "В саду появились новые следы… говорят, это ихорлинг-новичок.",
    "Говорят, если трижды обнять ихорлинга, он даст больше XP. Но это не точно.",
    "Кто-то нашёл в кустах записку: «Не забывай заглядывать в адвент».",
    "Поговаривают, что Дэнди коллекционирует испорченные подарки. Зачем?",
    "Ветер принёс запах имбирного печенья… кто-то готовится к праздникам.",
    "Говорят, на ферме иногда находят кассеты, которых там не должно быть.",
    "Один из тунов утверждает, что умеет разговаривать с ихорлингами. Ему верят не все.",
    "Слышал(а) шёпот у старого дуба: «Топ обновляется в полночь…»",
]


async def gossip_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = register_user(update.effective_user)
    last = user["last_gossip"] or 0
    if now_ts() - last < GOSSIP_COOLDOWN:
        rem = GOSSIP_COOLDOWN - (now_ts() - last)
        await safe_send(context.bot, msg.chat_id,
                        f"🗣️ Следующая сплетня через {fmt_duration(rem)}.")
        return
    _exec("UPDATE users SET last_gossip=? WHERE user_id=?", (now_ts(), user["user_id"]))
    _commit()
    await safe_send(context.bot, msg.chat_id, f"🗣️ {random.choice(GOSSIP_DIALOGS)}")


# ============================================================
# 23. РП
# ============================================================

RP_ACTIONS = {
    "обнять": "обнимает",
    "поцеловать": "целует",
    "ударить": "бьёт",
    "погладить": "гладит",
    "пнуть": "пинает",
    "куснуть": "кусает",
    "пощекотать": "щекочет",
    "покормить": "кормит",
    "спеть": "поёт для",
    "поговорить": "разговаривает с",
    "улыбнуться": "улыбается",
    "подмигнуть": "подмигивает",
    "помахать": "машет",
    "поздравить": "поздравляет",
}


async def rp_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    if not text:
        return False
    parts = text.split(maxsplit=1)
    action = parts[0]
    if action not in RP_ACTIONS:
        return False
    target_row = None
    if msg.reply_to_message:
        target_row = get_user(msg.reply_to_message.from_user.id)
    elif len(parts) > 1 and parts[1].startswith("@"):
        uname = parts[1].lstrip("@").split()[0]
        target_row = _fetchone("SELECT * FROM users WHERE username=?", (uname,))
    if not target_row:
        await safe_send(context.bot, msg.chat_id,
                        f"❌ Ответь на сообщение участника или укажи @username.\n"
                        f"Пример: {action} @username")
        return True
    user = register_user(update.effective_user)
    await safe_send(context.bot, msg.chat_id,
                    f"{display_name(user)} {RP_ACTIONS[action]} {display_name(target_row)}")
    return True


# ============================================================
# 24. РЕПУТАЦИЯ
# ============================================================

async def reputation_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    uid = update.effective_user.id
    target_row = None
    if msg.reply_to_message:
        target_row = get_user(msg.reply_to_message.from_user.id)
    if not target_row:
        await safe_send(context.bot, msg.chat_id, "❌ Ответь на сообщение участника.")
        return
    if target_row["user_id"] == uid:
        await safe_send(context.bot, msg.chat_id, "❌ Нельзя себе.")
        return
    user = register_user(update.effective_user)
    last = user["last_rep"] or 0
    if now_ts() - last < COOLDOWN:
        rem = COOLDOWN - (now_ts() - last)
        await safe_send(context.bot, msg.chat_id, f"⏳ Следующий +реп через {fmt_duration(rem)}.")
        return
    new_rep = min(REP_MAX, (target_row["reputation"] or 0) + 1)
    _exec("UPDATE users SET reputation=?, last_rep=? WHERE user_id=?",
          (new_rep, now_ts(), target_row["user_id"]))
    _exec("UPDATE users SET last_rep=? WHERE user_id=?", (now_ts(), uid))
    _commit()
    await safe_send(context.bot, msg.chat_id,
                    f"⭐ {display_name(target_row)}: +1 реп ({new_rep}/{REP_MAX})")


# ============================================================
# 25. СТАТУСЫ (показ)
# ============================================================

async def statuses_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if msg.chat.type != "private":
        await safe_send(context.bot, msg.chat_id, "🌟 Только в ЛС.")
        return
    uid = update.effective_user.id
    rows = _fetchall("SELECT * FROM user_statuses WHERE user_id=?", (uid,))
    if not rows:
        await safe_send(context.bot, msg.chat_id, "🌟 У тебя нет статусов.")
        return
    text = "🌟 Твои статусы:\n" + "\n".join(f"{r['status_emoji']} {r['status_name']}" for r in rows)
    await safe_send(context.bot, msg.chat_id, text)


async def show_statuses(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await statuses_cmd(update, context)


# ============================================================
# 26. text_router
# ============================================================

async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    tg_user = update.effective_user
    if not msg or not tg_user:
        return

    # 1. register
    user = register_user(tg_user)

    # 2. ng_event_counter
    ng_event_counter(user)

    # 3. счётчики
    today = now_msk().strftime("%Y-%m-%d")
    daily = user["daily_msgs"] or 0
    if (user["daily_day"] or "") != today:
        daily = 0
    daily += 1
    total = (user["total_msgs"] or 0) + 1
    _exec("UPDATE users SET daily_msgs=?, total_msgs=?, daily_day=? WHERE user_id=?",
          (daily, total, today, tg_user.id))
    _commit()

    # сохраняем last_chat_id
    _exec("INSERT OR REPLACE INTO settings (name,value) VALUES ('last_chat_id',?)",
          (str(msg.chat_id),))
    _commit()

    # 4. special states
    if context.user_data.get("gift_awaiting_target"):
        if await gift_awaiting_target_handler(update, context):
            return
    if context.user_data.get("deal_state"):
        if await deal_state_handler(update, context):
            return
    if context.user_data.get("ich_naming"):
        if await ich_naming_handler(update, context):
            return
    if context.user_data.get("editing_field"):
        if await edit_text_input(update, context):
            return

    # 5. punishment
    if await punishment_handler(update, context):
        return

    # 6. setrole (админ)
    # ДОПУЩЕНИЕ: /setrole @user Роль — обрабатывается командой ниже; в text_router пропустим
    if msg.text and msg.text.strip().lower().startswith("сетроль"):
        if is_admin(get_user(tg_user.id)):
            parts = msg.text.split(maxsplit=2)
            if len(parts) >= 3 and msg.reply_to_message:
                role = parts[2]
                _exec("UPDATE users SET role=? WHERE user_id=?",
                      (role, msg.reply_to_message.from_user.id))
                _commit()
                await safe_send(context.bot, msg.chat_id, "✅ Роль обновлена.")
                return

    # 7. partner reply
    if await handle_partner_reply(update, context):
        return

    # 8. RP
    if await rp_handler(update, context):
        return

    # 9. лайк / реп / репорт / передать
    if await like_handler(update, context):
        return
    if await report_handler(update, context):
        return
    if await transfer_handler(update, context):
        return

    # 10. TEXT_COMMANDS
    text = (msg.text or "").strip().lower()
    command_map = {
        ("ферма", "фарм", "кассеты"): farm_handler,
        ("мой профиль",): my_profile_cmd,
        ("профиль",): profile_cmd,
        ("старт", "начать"): start_cmd,
        ("редактировать профиль", "изменить профиль"): edit_menu_cmd,
        ("мои статусы", "статусы"): statuses_cmd,
        ("мои ихорлинги",): ichorlings_cmd,
        ("отношения",): relationships_cmd,
        ("развод", "расстаться"): breakup_cmd,
        ("+реп", "реп"): reputation_cmd,
        ("магазин", "shop"): shop_cmd,
        ("ивент", "giftshop"): giftshop_cmd,
        ("адвент", "advent", "календарь"): advent_cmd,
        ("топ вся", "топ все", "top all"): top_all_cmd,
        ("топ день", "топ сутки", "top daily"): top_daily_cmd,
        ("сплетня", "сплетни"): gossip_cmd,
        ("топ парочек", "topcouples"): topcouples_cmd,
    }
    for keys, handler in command_map.items():
        if text in keys:
            await handler(update, context)
            return

    # 11. профиль @username
    if text.startswith("профиль ") and "@" in text:
        await profile_cmd(update, context)
        return

    # 12. ихорлинг +глагол
    if await ich_action_handler(update, context):
        return


# ============================================================
# 27. main()
# ============================================================

async def post_init(app: Application):
    me = await app.bot.get_me()
    app.bot_data["username"] = me.username
    logger.info(f"Bot @{me.username} started")

    # инициализация giftshop если пусто
    rows = _fetchall("SELECT * FROM giftshop_stock")
    if not rows:
        catalog = [k for k, v in STATUS_CATALOG.items() if v[1] > 0]
        sample = random.sample(catalog, min(5, len(catalog)))
        for i, name in enumerate(sample, 1):
            emoji, price, _ = STATUS_CATALOG[name]
            _exec("""INSERT INTO giftshop_stock (slot,status_name,status_emoji,price,is_status)
                     VALUES (?,?,?,?,1)""", (i, name, emoji, price))
        _commit()

    # инициализация shop_stock если пусто
    rows = _fetchall("SELECT * FROM shop_stock")
    if not rows:
        catalog = [k for k, v in STATUS_CATALOG.items() if v[1] > 0]
        sample = random.sample(catalog, min(5, len(catalog)))
        for i, name in enumerate(sample, 1):
            emoji, price, _ = STATUS_CATALOG[name]
            _exec("""INSERT INTO shop_stock (slot,status_name,status_emoji,price,is_limited,available_until)
                     VALUES (?,?,?,?,0,0)""", (i, name, emoji, price))
        _commit()

    asyncio.create_task(ichorling_income_loop(app))
    asyncio.create_task(_daily_top_reset_loop(app))
    asyncio.create_task(giftshop_rotation_loop(app))


def main():
    db_init()
    app = Application.builder().token(TOKEN).post_init(post_init).build()

    # CommandHandlers
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("setdeal", setdeal_cmd))
    app.add_handler(CommandHandler("deldeal", deldeal_cmd))
    app.add_handler(CommandHandler("ichorlings", ichorlings_cmd))

    # CallbackQueryHandlers
    app.add_handler(CallbackQueryHandler(edit_callback, pattern=r"^edit_"))
    app.add_handler(CallbackQueryHandler(shop_page_cb, pattern=r"^shop_page:"))
    app.add_handler(CallbackQueryHandler(shop_buy_cb, pattern=r"^(buy_|delphoto_)"))
    app.add_handler(CallbackQueryHandler(gift_buy_cb, pattern=r"^gift_buy:"))
    app.add_handler(CallbackQueryHandler(gift_give_cb, pattern=r"^gift_give:"))
    app.add_handler(CallbackQueryHandler(rel_cb, pattern=r"^rel_"))
    app.add_handler(CallbackQueryHandler(ich_equip_cb, pattern=r"^ich_equip:"))

    # PreCheckout + Successful Payment
    app.add_handler(PreCheckoutQueryHandler(pre_checkout_handler))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))

    # Photo
    app.add_handler(MessageHandler(filters.PHOTO, edit_photo_input))

    # New chat members
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_members))

    # Text
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    logger.info("Starting polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
