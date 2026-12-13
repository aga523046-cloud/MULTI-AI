# -*- coding: utf-8 -*-
"""
Gardenview Roleplay (Dandy AI) — Telegram Bot
python-telegram-bot v20+, Python 3.11+, SQLite3
Обновление 13.12: роли, рассылка, ивент-титулы, фиксы топов/наказаний/магазина.
"""

import os
import re
import random
import sqlite3
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, List

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, ChatPermissions, InputMediaPhoto,
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, PreCheckoutQueryHandler, ContextTypes, filters,
)

# ============================================================
# 1. КОНФИГ
# ============================================================

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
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
STAR_PACKS = {7: 5, 30: 20, 75: 50, 120: 80}
STARS_CURRENCY = "XTR"
DAILY_TOP_REWARDS = {1: 10, 2: 5, 3: 3}
MARRIAGE_POINTS = 600
PARTNER_POINTS_PER_REPLY = 2
TRANSFER_ICHOR_COMMISSION = 0.10
TRANSFER_TAPES_COMMISSION = 0.03
TRANSFER_ICHOR_MIN = 1
TRANSFER_TAPES_MIN = 10

EVENT_END = datetime(2027, 1, 1, 0, 0, tzinfo=MSK)
CURRENCY_EMOJI = {"ichor": "🖤", "tapes": "🎞️", "ornaments": "🔴", "stars": "⭐"}

# НОВЫЕ ивентовые титулы (за орнаменты)
EVENT_STATUSES = {
    "⛄️ ТУНОВИК": ("⛄️", 125),
    "🎅 САНТА, СКАЖИ МНЕ!": ("🎅", 125),
    "🦌 НЕ ГОНЮ ЛОШАДЕЙ": ("🦌", 125),
    "🎄 ЖДУ ТЕБЯ ПОД ЕЛКОЙ…": ("🎄", 125),
    "🏃 УЖЕ БЕГУ ПОД ЕЛКУ..!": ("🏃", 125),
}


# ============================================================
# 2. БАЗА ДАННЫХ
# ============================================================

conn: Optional[sqlite3.Connection] = None


def db_init() -> sqlite3.Connection:
    global conn
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            tapes INTEGER DEFAULT 0, toys INTEGER DEFAULT 0, ichor INTEGER DEFAULT 0,
            role TEXT DEFAULT 'Участник', last_tapes INTEGER DEFAULT 0,
            warns INTEGER DEFAULT 0, nickname TEXT, pronouns TEXT, bio TEXT,
            partner_id INTEGER DEFAULT 0, relationship_since INTEGER DEFAULT 0,
            partner_points INTEGER DEFAULT 0, married INTEGER DEFAULT 0,
            joined_at INTEGER DEFAULT 0, likes INTEGER DEFAULT 0,
            photo1 TEXT, photo2 TEXT, photo3 TEXT, photo4 TEXT, photo5 TEXT,
            plus_until INTEGER DEFAULT 0, status TEXT, status_emoji TEXT,
            farm_boost_until INTEGER DEFAULT 0, farm_x3_until INTEGER DEFAULT 0,
            msg_counter INTEGER DEFAULT 0, toys_today INTEGER DEFAULT 0,
            toys_day TEXT, advent_last TEXT, total_msgs INTEGER DEFAULT 0,
            daily_msgs INTEGER DEFAULT 0, daily_day TEXT,
            ichorling_last_action INTEGER DEFAULT 0,
            certificate_until INTEGER DEFAULT 0
        )
    """)
    c.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS punishments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, admin_id INTEGER,
        type TEXT, duration INTEGER, reason TEXT,
        created_at INTEGER, expires_at INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS user_statuses (
        user_id INTEGER, status_name TEXT, status_emoji TEXT,
        acquired_at INTEGER, PRIMARY KEY (user_id, status_name))""")
    c.execute("""CREATE TABLE IF NOT EXISTS shop_stock (
        slot INTEGER PRIMARY KEY, status_name TEXT, status_emoji TEXT,
        price INTEGER, is_limited INTEGER, available_until INTEGER)""")
    c.execute("CREATE TABLE IF NOT EXISTS shop_meta (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS giftshop_stock (
        slot INTEGER PRIMARY KEY, status_name TEXT, status_emoji TEXT,
        price INTEGER, is_status INTEGER)""")
    c.execute("CREATE TABLE IF NOT EXISTS giftshop_meta (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS deals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, deal_type TEXT,
        target TEXT, price INTEGER, currency TEXT,
        expires_at INTEGER, created_at INTEGER, active INTEGER DEFAULT 1)""")
    c.execute("""CREATE TABLE IF NOT EXISTS ichorlings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT,
        level INTEGER DEFAULT 1, xp INTEGER DEFAULT 0,
        equipped INTEGER DEFAULT 0, created_at INTEGER, last_income INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS star_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, payload TEXT,
        amount INTEGER, currency TEXT, telegram_payment_charge_id TEXT,
        provider_payment_charge_id TEXT, created_at INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS profile_likes (
        from_user INTEGER, to_user INTEGER, created_at INTEGER,
        PRIMARY KEY (from_user, to_user))""")
    c.execute("""CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT, from_user INTEGER,
        target_user INTEGER, chat_id INTEGER, message_id INTEGER,
        reason TEXT, created_at INTEGER)""")
    c.execute("CREATE TABLE IF NOT EXISTS daily_top_meta (key TEXT PRIMARY KEY, value TEXT)")

    migrations = [
        ("username", "TEXT"), ("first_name", "TEXT"),
        ("tapes", "INTEGER DEFAULT 0"), ("toys", "INTEGER DEFAULT 0"),
        ("ichor", "INTEGER DEFAULT 0"), ("role", "TEXT DEFAULT 'Участник'"),
        ("last_tapes", "INTEGER DEFAULT 0"), ("warns", "INTEGER DEFAULT 0"),
        ("nickname", "TEXT"), ("pronouns", "TEXT"), ("bio", "TEXT"),
        ("partner_id", "INTEGER DEFAULT 0"), ("relationship_since", "INTEGER DEFAULT 0"),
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

    # Удаляем старые колонки репутации (если есть)
    for old_col in ("reputation", "last_rep"):
        if old_col in existing:
            try:
                c.execute(f"ALTER TABLE users DROP COLUMN {old_col}")
                logger.info(f"dropped column {old_col}")
            except sqlite3.OperationalError as e:
                logger.warning(f"drop {old_col}: {e}")

    if "premium_until" in existing and "plus_until" not in existing:
        try:
            c.execute("ALTER TABLE users RENAME COLUMN premium_until TO plus_until")
        except sqlite3.OperationalError as e:
            logger.warning(f"premium rename: {e}")
    conn.commit()
    return conn


def _fetchone(q, p=()):
    cur = conn.cursor(); cur.execute(q, p); return cur.fetchone()


def _fetchall(q, p=()):
    cur = conn.cursor(); cur.execute(q, p); return cur.fetchall()


def _commit(): conn.commit()


# ============================================================
# 3. ХЕЛПЕРЫ
# ============================================================

def now_msk(): return datetime.now(MSK)
def now_ts(): return int(datetime.now(timezone.utc).timestamp())


def register_user(tg_user) -> sqlite3.Row:
    uid = tg_user.id
    row = _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
    if row is None:
        conn.cursor().execute(
            "INSERT INTO users (user_id, username, first_name, joined_at, likes) VALUES (?,?,?,?,0)",
            (uid, tg_user.username, tg_user.first_name, now_ts()))
        _commit()
        row = _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
    else:
        if row["username"] != tg_user.username or row["first_name"] != tg_user.first_name:
            conn.cursor().execute("UPDATE users SET username=?, first_name=? WHERE user_id=?",
                                  (tg_user.username, tg_user.first_name, uid))
            _commit()
            row = _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
    return row


def get_user(uid): return _fetchone("SELECT * FROM users WHERE user_id=?", (uid,))
def get_user_by_id(uid): return get_user(uid)


def display_name(row) -> str:
    if not row: return "Неизвестный"
    if row["username"]: return f"@{row['username']}"
    return row["first_name"] or "Неизвестный"


def is_admin(row) -> bool:
    if not row: return False
    return row["role"] in ("Админ", "Модератор") or row["user_id"] == OWNER_ID


def has_plus(row) -> bool:
    return bool(row and (row["plus_until"] or 0) > now_ts())


def has_certificate(row) -> bool:
    return bool(row and (row["certificate_until"] or 0) > now_ts())


_DUR_RE = re.compile(r"(\d+)\s*([дчмdhm])", re.IGNORECASE)


def parse_duration(text: str) -> int:
    if not text: return 0
    total = 0
    for val, unit in _DUR_RE.findall(text):
        v = int(val); u = unit.lower()
        if u in ("д", "d"): total += v * 86400
        elif u in ("ч", "h"): total += v * 3600
        elif u in ("м", "m"): total += v * 60
    return total


def fmt_duration(seconds: int) -> str:
    seconds = int(max(0, seconds))
    d, h, m, s = seconds // 86400, (seconds % 86400) // 3600, (seconds % 3600) // 60, seconds % 60
    parts = []
    if d: parts.append(f"{d}д")
    if h: parts.append(f"{h}ч")
    if m: parts.append(f"{m}мин")
    if s and not parts: parts.append(f"{s}сек")
    return " ".join(parts) if parts else "0сек"


def fmt_duration_hm(seconds: int) -> str:
    seconds = int(max(0, seconds))
    d, h, m = seconds // 86400, (seconds % 86400) // 3600, (seconds % 3600) // 60
    parts = []
    if d: parts.append(f"{d}дн")
    if h: parts.append(f"{h}ч")
    if m and not d: parts.append(f"{m}мин")
    return " ".join(parts) if parts else "0мин"


def fmt_relationship(row) -> str:
    pid = row["partner_id"] or 0
    since = row["relationship_since"] or 0
    if not pid: return ""
    p = get_user(pid)
    if not p: return ""
    delta = now_ts() - (since or now_ts())
    return f"💐 в отношениях с {display_name(p)} уже {fmt_duration_hm(delta)}"


def event_countdown() -> str:
    delta = int((EVENT_END - now_msk()).total_seconds())
    if delta < 0: return "0д 0ч"
    d = delta // 86400
    h = (delta % 86400) // 3600
    return f"{d}д {h}ч"


# ============================================================
# ТОПИКИ
# ============================================================

def thread_kw(msg) -> dict:
    if msg is None: return {}
    tid = getattr(msg, "message_thread_id", None)
    return {"message_thread_id": tid} if tid else {}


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


async def reply_in_thread(update, context, text, **kwargs):
    msg = update.effective_message
    kw = thread_kw(msg)
    kw.update(kwargs)
    return await safe_send(context.bot, msg.chat_id, text, **kw)


async def _cb_reject(q):
    await q.answer("Кнопка адресована другому пользователю!", show_alert=True)


def cb_check_author(q, author_id) -> bool:
    if author_id is None: return True
    return q.from_user.id == author_id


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
    "🌠 ФАНАТ АСТРО": ("🌠", 0, True),
    # новые ивентовые (за орнаменты, недоступны в обычном магазине)
    "⛄️ ТУНОВИК": ("⛄️", 0, False),
    "🎅 САНТА, СКАЖИ МНЕ!": ("🎅", 0, False),
    "🦌 НЕ ГОНЮ ЛОШАДЕЙ": ("🦌", 0, False),
    "🎄 ЖДУ ТЕБЯ ПОД ЕЛКОЙ…": ("🎄", 0, False),
    "🏃 УЖЕ БЕГУ ПОД ЕЛКУ..!": ("🏃", 0, False),
}


def status_emoji(name: str) -> str:
    return STATUS_CATALOG.get(name, ("✨", 0, False))[0]


# ============================================================
# 5. ФЕРМА
# ============================================================

async def farm_handler(update, context):
    msg = update.effective_message
    tg_user = update.effective_user
    if not tg_user or not msg: return
    user = register_user(tg_user)
    base_cd = COOLDOWN_VIP if has_plus(user) else COOLDOWN
    elapsed = now_ts() - (user["last_tapes"] or 0)
    if elapsed < base_cd:
        rem = base_cd - elapsed
        await reply_in_thread(update, context,
            f"🎞️ Ты уже собирал ферму!\n\n⏳ Следующий сбор через {fmt_duration_hm(rem)}.")
        return
    plus = has_plus(user)
    base = random.randint(20, 35) if plus else random.randint(15, 30)
    toys_gain = random.randint(1, 3)
    total = base
    plus_bonus = 0
    if plus:
        plus_bonus = int(base * 0.5); total = base + plus_bonus
    if (user["farm_x3_until"] or 0) > now_ts():
        total *= 3
    conn.cursor().execute("UPDATE users SET tapes=tapes+?, toys=toys+?, last_tapes=? WHERE user_id=?",
                          (total, toys_gain, now_ts(), tg_user.id))
    _commit()
    if plus:
        text = (f"📺 УСПЕШНО! Получено {base} 🎞️ кассет + 🎞️🌟 {plus_bonus} кассет (DANDY’S PLUS ×1.5)\n"
                f"\nИТОГО: {total} 🎞️\n🔴 +{toys_gain} игрушек\n\n"
                f"⏳ Следующий сбор будет доступен через {fmt_duration_hm(base_cd)}.")
    else:
        text = (f"📺 УСПЕШНО! Получено {total} 🎞️ кассет\n"
                f"🔴 +{toys_gain} игрушек\n\n"
                f"⏳ Следующий сбор будет доступен через {fmt_duration_hm(base_cd)}.")
    await reply_in_thread(update, context, text)


# ============================================================
# 6. ПРОФИЛЬ (без репутации!)
# ============================================================

def build_profile_text(row) -> str:
    plus_mark = "💎" if has_plus(row) else "👤"
    role = row["role"] or "Участник"
    status_name = row["status"] or "—"
    status_emoji_val = row["status_emoji"] or (status_emoji(status_name) if row["status"] else "💣")
    status_line = f"{status_emoji_val} {status_name}"
    bio = row["bio"] or "—"
    pronouns = row["pronouns"] or "—"
    rel = fmt_relationship(row)
    ev = event_countdown()
    toys_line = f"🔴 {row['toys'] or 0} ({ev})"
    uname = f"@{row['username']}" if row["username"] else (row["first_name"] or "—")
    lines = [
        f"🌼 GARDENVIEW | Профиль {uname}", "",
        f"{plus_mark} {display_name(row)}",
        f"📺 {role}", status_line,
        "📝 ОПИСАНИЕ:", bio,
        "🫂 МЕСТОИМЕНИЯ:", pronouns,
    ]
    if rel: lines.append(rel)
    lines += [
        "", "💰 БАЛАНС:",
        f"🎞️ {row['tapes'] or 0} 🖤 {row['ichor'] or 0} {toys_line}",
        f"❤️ Лайков: {row['likes'] or 0}",
        f"💬 Сообщений всего: {row['total_msgs'] or 0}",
        f"     💭 За сутки: {row['daily_msgs'] or 0}",
    ]
    return "\n".join(lines)


def profile_edit_kb(author_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏷️ Прозвище", callback_data=f"edit:nickname:{author_id}"),
         InlineKeyboardButton("🏳️ Местоимения", callback_data=f"edit:pronouns:{author_id}")],
        [InlineKeyboardButton("📝 Описание", callback_data=f"edit:bio:{author_id}"),
         InlineKeyboardButton("🖼️ Добавить фото", callback_data=f"edit:photo:{author_id}")],
        [InlineKeyboardButton("🗑️ Удалить фото", callback_data=f"edit:delfoto:{author_id}"),
         InlineKeyboardButton("🌟 Статусы", callback_data=f"edit:statuses:{author_id}")],
        [InlineKeyboardButton("❌ Закрыть", callback_data=f"edit:close:{author_id}")],
    ])


async def send_profile(update, context, target_row, is_self=False):
    msg = update.effective_message
    bot = context.bot
    text = build_profile_text(target_row)
    photos = [target_row[f"photo{i}"] for i in range(1, 6) if target_row[f"photo{i}"]]
    photos = photos[:5 if has_plus(target_row) else 3]
    kw = thread_kw(msg)
    kb = None
    if is_self:
        if msg.chat.type == "private":
            kb = profile_edit_kb(target_row["user_id"])
        else:
            me = await bot.get_me()
            link = f"https://t.me/{me.username}?start=edit"
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(
                "✏️ Редактировать профиль", url=link)]])
    if not photos:
        await safe_send(bot, msg.chat_id, text, reply_markup=kb, **kw)
    elif len(photos) == 1:
        try:
            await bot.send_photo(chat_id=msg.chat_id, photo=photos[0],
                                 caption=text, reply_markup=kb, **kw)
        except Exception as e:
            logger.warning(f"send_photo: {e}")
            await safe_send(bot, msg.chat_id, text, reply_markup=kb, **kw)
    else:
        try:
            media = [InputMediaPhoto(p, caption=text if i == 0 else None)
                     for i, p in enumerate(photos)]
            await bot.send_media_group(chat_id=msg.chat_id, media=media, **kw)
            if kb:
                await safe_send(bot, msg.chat_id, "✏️ Управление профилем:",
                                reply_markup=kb, **kw)
        except Exception as e:
            logger.warning(f"media_group: {e}")
            await safe_send(bot, msg.chat_id, text, reply_markup=kb, **kw)


async def my_profile_cmd(update, context):
    tg_user = update.effective_user
    if not tg_user: return
    row = register_user(tg_user)
    await send_profile(update, context, row, is_self=True)


async def profile_cmd(update, context):
    msg = update.effective_message
    tg_user = update.effective_user
    if not tg_user or not msg: return
    args = context.args or []
    if args and args[0].startswith("@"):
        tname = args[0].lstrip("@")
        row = _fetchone("SELECT * FROM users WHERE username=?", (tname,))
        if not row:
            return await reply_in_thread(update, context, "❌ Пользователь не найден.")
        await send_profile(update, context, row, is_self=(tg_user.id == row["user_id"]))
        return
    if msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
        row = get_user(target.id) or register_user(target)
        await send_profile(update, context, row, is_self=(tg_user.id == row["user_id"]))
        return
    row = register_user(tg_user)
    await send_profile(update, context, row, is_self=True)


# ============================================================
# 7. РЕДАКТОР ПРОФИЛЯ
# ============================================================

async def edit_menu_cmd(update, context):
    msg = update.effective_message
    if msg.chat.type != "private":
        return await reply_in_thread(update, context, "✏️ Редактор профиля доступен в ЛС.")
    await safe_send(context.bot, msg.chat_id, "✏️ Выбери, что редактировать:",
                    reply_markup=profile_edit_kb(update.effective_user.id))


async def edit_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    await q.answer()
    if parts[0] == "edit_menu":
        await safe_edit(q, "✏️ Выбери, что редактировать:",
                        reply_markup=profile_edit_kb(q.from_user.id)); return
    if len(parts) < 2: return
    action = parts[1]
    if action == "close":
        await safe_edit(q, "✏️ Редактор закрыт."); return
    if action == "statuses":
        await show_statuses_ls(update, context); return
    if action == "nickname":
        context.user_data["editing_field"] = "nickname"
        await safe_edit(q, "Введи новый ник:"); return
    if action == "pronouns":
        context.user_data["editing_field"] = "pronouns"
        await safe_edit(q, "Введи местоимения:"); return
    if action == "bio":
        context.user_data["editing_field"] = "bio"
        await safe_edit(q, "Введи описание:"); return
    if action == "photo":
        context.user_data["editing_field"] = "add_photo"
        await safe_edit(q, "Отправь фото:"); return
    if action == "delfoto":
        uid = q.from_user.id
        if len(parts) == 3:
            user = get_user(uid)
            photos = [i for i in range(1, 6) if user[f"photo{i}"]]
            if not photos:
                await safe_edit(q, "Нет фото."); return
            rows = [[InlineKeyboardButton(f"Удалить фото {i}",
                                          callback_data=f"edit:delfoto:{i}:{uid}")] for i in photos]
            rows.append([InlineKeyboardButton("↩️ Назад", callback_data=f"edit_menu:{uid}")])
            await safe_edit(q, "🗑️ Какое фото удалить?", reply_markup=InlineKeyboardMarkup(rows))
        else:
            idx = int(parts[2])
            conn.cursor().execute(f"UPDATE users SET photo{idx}=NULL WHERE user_id=?", (uid,))
            _commit()
            await safe_edit(q, "Фото удалено.")
        return
    if action == "setstatus":
        name = parts[2]; uid = q.from_user.id
        if name == "__none__":
            conn.cursor().execute("UPDATE users SET status=NULL, status_emoji=NULL WHERE user_id=?", (uid,))
            _commit()
            await safe_edit(q, "🚫 Статус снят.")
        else:
            emoji = status_emoji(name)
            conn.cursor().execute("UPDATE users SET status=?, status_emoji=? WHERE user_id=?",
                                  (name, emoji, uid))
            _commit()
            await safe_edit(q, f"✅ Статус: {emoji} {name}")


async def edit_text_input(update, context) -> bool:
    field = context.user_data.get("editing_field")
    if not field or field == "add_photo": return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    if field in ("nickname", "pronouns", "bio"):
        conn.cursor().execute(f"UPDATE users SET {field}=? WHERE user_id=?",
                              (text, update.effective_user.id))
        _commit()
        await reply_in_thread(update, context, "✅ Сохранено.")
        context.user_data.pop("editing_field", None)
        return True
    return False


async def edit_photo_input(update, context) -> bool:
    field = context.user_data.get("editing_field")
    if field != "add_photo": return False
    msg = update.effective_message
    if not msg.photo: return False
    user = register_user(update.effective_user)
    file_id = msg.photo[-1].file_id
    max_slots = 5 if has_plus(user) else 3
    for i in range(1, max_slots + 1):
        if not user[f"photo{i}"]:
            conn.cursor().execute(f"UPDATE users SET photo{i}=? WHERE user_id=?",
                                  (file_id, update.effective_user.id))
            _commit()
            await reply_in_thread(update, context, "✅ Фото добавлено.")
            context.user_data.pop("editing_field", None)
            return True
    await reply_in_thread(update, context, "❌ Нет свободного слота для фото.")
    return True


# ============================================================
# 8. МАГАЗИН — ИСПРАВЛЕНА НАВИГАЦИЯ
# ============================================================

def _balance_line(user) -> str:
    return f"🎞️ У тебя: {user['tapes'] or 0} | 🔴 {user['toys'] or 0} | 🖤 {user['ichor'] or 0}"


def _nav_row(page: int, author_id: int):
    """Кнопки навигации. ⬅️ на page>1, ➡️ на page<4."""
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"shop:page:{page-1}:{author_id}"))
    if page < 4:
        nav.append(InlineKeyboardButton("➡️", callback_data=f"shop:page:{page+1}:{author_id}"))
    return nav


def shop_page1(user, author_id: int):
    deals = _fetchall("SELECT * FROM deals WHERE active=1 AND expires_at>?", (now_ts(),))
    lines = [
        "📺 ВИ-МАГАЗИН: Страница 1", "",
        "👁️‍🗨️ ICHORLING BUDDY", "🖤 75 ICHOR",
        "- Дает питомца Ихорлинга, подробнее ниже. Питомец навсегда", "",
        "🔥 СПЕЦИАЛЬНЫЕ ПРЕДЛОЖЕНИЯ:",
    ]
    if deals:
        for d in deals:
            emoji = CURRENCY_EMOJI.get(d["currency"], "💱")
            lines.append(f"{d['title']} — {d['price']} {emoji}")
    else:
        lines.append("Пока нет специальных предложений.")
    lines += ["", _balance_line(user)]
    rows = [[InlineKeyboardButton("👁️‍🗨️ ICHORLING BUDDY (75🖤)",
                                  callback_data=f"shop:buy_ichorling:{author_id}")]]
    for d in deals:
        emoji = CURRENCY_EMOJI.get(d["currency"], "💱")
        rows.append([InlineKeyboardButton(f"{d['title']} ({d['price']} {emoji})",
                                          callback_data=f"shop:buy_deal:{d['id']}:{author_id}")])
    nav = _nav_row(1, author_id)
    if nav: rows.append(nav)
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def shop_page2(user, author_id: int):
    lines = ["📺 ВИ-МАГАЗИН: Страница 2", "", "🖤 ПРЕДЛОЖЕНИЯ", ""]
    rows = []
    for stars, amount in STAR_PACKS.items():
        lines.append(f"🖤 {amount} ICHOR — {stars} ⭐ телеграм")
        rows.append([InlineKeyboardButton(f"🖤 {amount} ICHOR — {stars}⭐",
                                          callback_data=f"shop:buy_ichor:{amount}:{author_id}")])
    lines += ["", "⭐ Оплата через Telegram Stars", "", _balance_line(user)]
    nav = _nav_row(2, author_id)
    if nav: rows.append(nav)
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def shop_page3(user, author_id: int):
    stock = _fetchall("SELECT * FROM shop_stock ORDER BY slot")
    lines = ["📺 ВИ-МАГАЗИН: Страница 3", "", "🎨 СТАТУСЫ (ротация каждые 24ч):", ""]
    rows = []
    for s in stock:
        lines.append(f"{s['status_emoji']} {s['status_name']} — {s['price']} 🎞️")
        rows.append([InlineKeyboardButton(
            f"{s['status_emoji']} {s['status_name']} ({s['price']}🎞️)",
            callback_data=f"shop:buy_status:{s['status_name']}:{author_id}")])
    lines += ["", f"⏰ Ротация: {_shop_rotation_ts()} МСК", "", _balance_line(user)]
    nav = _nav_row(3, author_id)
    if nav: rows.append(nav)
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def shop_page4(user, author_id: int):
    lines = [
        "📺 ВИ-МАГАЗИН: Страница 4", "",
        "💎 ПОДПИСКИ", "",
        "💎 DANDY’S PLUS", "🖤 50 ICHOR / 30 ⭐", "",
        "Действует 30 дней. Включает:",
        "- До пяти фотографий в профиле",
        "- VIP-Статус «💎 ПЛЮСАНУТЫЙ ТУН»",
        "- Ускоренный таймер фермы (1ч)",
        "- ×1.5 множитель кассет",
        "- Таймер +реп уменьшен вдвое", "",
        "🎟️ GREAT HANDLER CERTIFICATE", "🖤 25 ICHOR / 15 ⭐", "",
        "- Носить до 2 ихорлингов", "- Действует 30 дней", "",
        _balance_line(user),
    ]
    rows = [
        [InlineKeyboardButton("💎 DANDY’S PLUS (50🖤 / 30⭐)",
                              callback_data=f"shop:buy_plus:{author_id}")],
        [InlineKeyboardButton("🎟️ СЕРТИФИКАТ (25🖤 / 15⭐)",
                              callback_data=f"shop:buy_handler:{author_id}")],
    ]
    nav = _nav_row(4, author_id)
    if nav: rows.append(nav)
    return "\n".join(lines), InlineKeyboardMarkup(rows)


SHOP_BUILDERS = {1: shop_page1, 2: shop_page2, 3: shop_page3, 4: shop_page4}


def _shop_rotation_ts() -> str:
    now = now_msk()
    target = now.replace(hour=19, minute=0, second=0, microsecond=0)
    if now >= target: target += timedelta(days=1)
    return target.strftime("%d.%m %H:%M")


async def shop_cmd(update, context):
    uid = update.effective_user.id
    user = register_user(update.effective_user)
    text, kb = shop_page1(user, uid)
    await reply_in_thread(update, context, text, reply_markup=kb)


async def shop_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)

    # ⚠️ НАВИГАЦИЯ — работала только page1→2, теперь 1↔2↔3↔4
    if parts[1] == "page":
        page = int(parts[2])
        user = register_user(q.from_user)
        text, kb = SHOP_BUILDERS.get(page, shop_page1)(user, q.from_user.id)
        await q.answer()
        await safe_edit(q, text, reply_markup=kb)
        return

    user = register_user(q.from_user)
    action = parts[1]

    if action == "buy_ichorling":
        await q.answer()
        if (user["ichor"] or 0) < ICHORLING_PRICE:
            return await q.answer("❌ Недостаточно ихора.", show_alert=True)
        conn.cursor().execute("UPDATE users SET ichor=ichor-? WHERE user_id=?",
                              (ICHORLING_PRICE, q.from_user.id))
        _commit()
        context.user_data["ich_naming"] = True
        await safe_send(context.bot, q.message.chat_id,
                        "👁️‍🗨️ Ихорлинг куплен! Отправь ему ИМЯ (до 20 символов):",
                        **thread_kw(q.message))
        return

    if action == "buy_deal":
        deal_id = int(parts[2])
        d = _fetchone("SELECT * FROM deals WHERE id=? AND active=1", (deal_id,))
        if not d: return await q.answer("❌ Сделка недоступна.", show_alert=True)
        await q.answer()
        if (d["expires_at"] or 0) < now_ts():
            return await q.answer("❌ Сделка истекла.", show_alert=True)
        cur = d["currency"]; price = d["price"]
        bal_field = {"ichor": "ichor", "tapes": "tapes", "ornaments": "toys",
                     "stars": None}.get(cur)
        if bal_field and (user[bal_field] or 0) < price:
            return await q.answer(f"❌ Недостаточно {CURRENCY_EMOJI.get(cur,'')}.", show_alert=True)
        if cur == "stars":
            try:
                await context.bot.send_invoice(
                    chat_id=q.from_user.id, title=d["title"],
                    description=f"Сделка #{d['id']}", payload=f"deal:{d['id']}",
                    provider_token="", currency="XTR",
                    prices=[LabeledPrice(label=d["title"], amount=price)])
                return await q.answer("Счёт отправлен в ЛС!")
            except Exception as e:
                logger.warning(f"deal inv: {e}")
                return await q.answer("❌ Ошибка счёта.", show_alert=True)
        if bal_field:
            conn.cursor().execute(f"UPDATE users SET {bal_field}={bal_field}-? WHERE user_id=?",
                                  (price, q.from_user.id))
        if d["deal_type"] == "status":
            emoji = status_emoji(d["target"])
            conn.cursor().execute(
                "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
                (q.from_user.id, d["target"], emoji, now_ts()))
        elif d["deal_type"] == "ichor":
            conn.cursor().execute("UPDATE users SET ichor=ichor+? WHERE user_id=?",
                                  (int(d["target"] or 0), q.from_user.id))
        elif d["deal_type"] == "tapes":
            conn.cursor().execute("UPDATE users SET tapes=tapes+? WHERE user_id=?",
                                  (int(d["target"] or 0), q.from_user.id))
        _commit()
        return await q.answer("✅ Куплено!", show_alert=True)

    if action == "buy_ichor":
        amount = int(parts[2])
        stars = next((s for s, a in STAR_PACKS.items() if a == amount), None)
        if not stars: return await q.answer("❌ Пак не найден.", show_alert=True)
        await q.answer()
        try:
            await context.bot.send_invoice(
                chat_id=q.from_user.id, title=f"🖤 {amount} ICHOR",
                description=f"Пак {amount} ИХОР для Gardenview Roleplay",
                payload=f"ichor:{amount}", provider_token="", currency="XTR",
                prices=[LabeledPrice(label=f"{amount} ICHOR", amount=stars)])
        except Exception as e:
            logger.warning(f"ichor inv: {e}")
            return await q.answer("❌ Ошибка счёта.", show_alert=True)
        return

    if action == "buy_status":
        name = parts[2]
        await q.answer()
        row = _fetchone("SELECT * FROM shop_stock WHERE status_name=?", (name,))
        if not row: return await q.answer("❌ Статус недоступен.", show_alert=True)
        if (user["tapes"] or 0) < row["price"]:
            return await q.answer("❌ Недостаточно кассет.", show_alert=True)
        conn.cursor().execute("UPDATE users SET tapes=tapes-? WHERE user_id=?",
                              (row["price"], q.from_user.id))
        conn.cursor().execute(
            "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
            (q.from_user.id, row["status_name"], row["status_emoji"], now_ts()))
        conn.cursor().execute("DELETE FROM shop_stock WHERE slot=?", (row["slot"],))
        _commit()
        await safe_send(context.bot, q.message.chat_id, "✅ Куплено!", **thread_kw(q.message))
        return

    if action == "buy_plus":
        await q.answer()
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("🖤 50 ICHOR", callback_data=f"shop:pay_plus:ichor:{q.from_user.id}"),
            InlineKeyboardButton("⭐ 30 Stars", callback_data=f"shop:pay_plus:stars:{q.from_user.id}"),
        ]])
        await safe_send(context.bot, q.message.chat_id,
                        "💎 DANDY’S PLUS — выбери способ оплаты:",
                        reply_markup=kb, **thread_kw(q.message))
        return

    if action == "pay_plus":
        method = parts[2]
        await q.answer()
        if method == "ichor":
            if (user["ichor"] or 0) < PLUS_PRICE_ICHOR:
                return await q.answer("❌ Недостаточно ихора.", show_alert=True)
            conn.cursor().execute("UPDATE users SET ichor=ichor-? WHERE user_id=?",
                                  (PLUS_PRICE_ICHOR, q.from_user.id))
            conn.cursor().execute("UPDATE users SET plus_until=? WHERE user_id=?",
                                  (max(now_ts(), user["plus_until"] or 0) + PLUS_DAYS * 86400,
                                   q.from_user.id))
            _commit()
            await safe_send(context.bot, q.message.chat_id,
                            "✅ PLUS активирован!", **thread_kw(q.message))
        else:
            try:
                await context.bot.send_invoice(
                    chat_id=q.from_user.id, title="DANDY’S PLUS",
                    description=f"Подписка на {PLUS_DAYS} дней",
                    payload=f"plus:{q.from_user.id}", provider_token="", currency="XTR",
                    prices=[LabeledPrice(label="PLUS", amount=PLUS_PRICE_STARS)])
                return await q.answer("Счёт отправлен в ЛС!")
            except Exception as e:
                logger.warning(f"plus inv: {e}")
                return await q.answer("❌ Ошибка счёта.", show_alert=True)
        return

    if action == "buy_handler":
        await q.answer()
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("🖤 25 ICHOR", callback_data=f"shop:pay_handler:ichor:{q.from_user.id}"),
            InlineKeyboardButton("⭐ 15 Stars", callback_data=f"shop:pay_handler:stars:{q.from_user.id}"),
        ]])
        await safe_send(context.bot, q.message.chat_id,
                        "🎟️ GREAT HANDLER CERTIFICATE — выбери способ оплаты:",
                        reply_markup=kb, **thread_kw(q.message))
        return

    if action == "pay_handler":
        method = parts[2]
        await q.answer()
        if method == "ichor":
            if (user["ichor"] or 0) < HANDLER_PRICE_ICHOR:
                return await q.answer("❌ Недостаточно ихора.", show_alert=True)
            conn.cursor().execute("UPDATE users SET ichor=ichor-? WHERE user_id=?",
                                  (HANDLER_PRICE_ICHOR, q.from_user.id))
            conn.cursor().execute("UPDATE users SET certificate_until=? WHERE user_id=?",
                                  (max(now_ts(), user["certificate_until"] or 0) + HANDLER_DAYS * 86400,
                                   q.from_user.id))
            _commit()
            await safe_send(context.bot, q.message.chat_id,
                            "✅ Сертификат активирован!", **thread_kw(q.message))
        else:
            try:
                await context.bot.send_invoice(
                    chat_id=q.from_user.id, title="GREAT HANDLER CERTIFICATE",
                    description=f"Сертификат на {HANDLER_DAYS} дней",
                    payload=f"handler:{q.from_user.id}", provider_token="", currency="XTR",
                    prices=[LabeledPrice(label="Сертификат", amount=HANDLER_PRICE_STARS)])
                return await q.answer("Счёт отправлен в ЛС!")
            except Exception as e:
                logger.warning(f"handler inv: {e}")
                return await q.answer("❌ Ошибка счёта.", show_alert=True)
        return


# ============================================================
# 9. TELEGRAM STARS
# ============================================================

async def pre_checkout_handler(update, context):
    await update.pre_checkout_query.answer(ok=True)


async def successful_payment_handler(update, context):
    msg = update.effective_message
    if not msg or not msg.successful_payment: return
    sp = msg.successful_payment
    cid = sp.telegram_payment_charge_id
    if _fetchone("SELECT 1 FROM star_payments WHERE telegram_payment_charge_id=?", (cid,)):
        return
    payload = sp.invoice_payload or ""
    uid = msg.from_user.id
    conn.cursor().execute("""INSERT INTO star_payments
        (user_id,payload,amount,currency,telegram_payment_charge_id,provider_payment_charge_id,created_at)
        VALUES (?,?,?,?,?,?,?)""",
        (uid, payload, sp.total_amount, sp.currency, cid, sp.provider_payment_charge_id, now_ts()))
    _commit()
    parts = payload.split(":")
    if parts[0] == "ichor":
        amount = int(parts[1])
        conn.cursor().execute("UPDATE users SET ichor=ichor+? WHERE user_id=?", (amount, uid))
        _commit()
        await reply_in_thread(update, context, f"✅ Начислено {amount} 🖤 ихора!")
    elif parts[0] == "plus":
        u = get_user(uid)
        conn.cursor().execute("UPDATE users SET plus_until=? WHERE user_id=?",
                              (max(now_ts(), u["plus_until"] or 0) + PLUS_DAYS * 86400, uid))
        _commit()
        await reply_in_thread(update, context, "✅ PLUS активирован!")
    elif parts[0] == "handler":
        u = get_user(uid)
        conn.cursor().execute("UPDATE users SET certificate_until=? WHERE user_id=?",
                              (max(now_ts(), u["certificate_until"] or 0) + HANDLER_DAYS * 86400, uid))
        _commit()
        await reply_in_thread(update, context, "✅ Сертификат активирован!")
    elif parts[0] == "deal":
        deal_id = int(parts[1])
        d = _fetchone("SELECT * FROM deals WHERE id=?", (deal_id,))
        if d and d["deal_type"] == "status":
            emoji = status_emoji(d["target"])
            conn.cursor().execute(
                "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
                (uid, d["target"], emoji, now_ts()))
            _commit()
        await reply_in_thread(update, context, "✅ Куплено!")


# ============================================================
# 10. СДЕЛКИ
# ============================================================

async def setdeal_cmd(update, context):
    if update.effective_user.id != OWNER_ID: return
    if update.effective_message.chat.type != "private": return
    context.user_data["deal_state"] = {"step": 1}
    await safe_send(context.bot, update.effective_message.chat_id,
                    "🎁 Создание предложения\n\nШаг 1/6 — НАЗВАНИЕ.\n\n/cancel — отменить.")


async def cancel_cmd(update, context):
    if context.user_data.pop("deal_state", None):
        await safe_send(context.bot, update.effective_message.chat_id, "Отменено.")


async def deal_state_handler(update, context) -> bool:
    state = context.user_data.get("deal_state")
    if not state: return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    step = state["step"]
    if step == 1:
        state["title"] = text; state["step"] = 2
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("🎨 Статус", callback_data=f"deal:type:status:{update.effective_user.id}"),
            InlineKeyboardButton("🖤 ИХОР", callback_data=f"deal:type:ichor:{update.effective_user.id}"),
            InlineKeyboardButton("🎞️ Кассеты", callback_data=f"deal:type:tapes:{update.effective_user.id}"),
        ]])
        await safe_send(context.bot, msg.chat_id, f"✅ Название.\n\nШаг 2/6 — ТИП:", reply_markup=kb)
    elif step == 3:
        state["target"] = text; state["step"] = 4
        label = ("✅ Статус." if state["deal_type"] == "status"
                 else ("✅ Количество ИХОР." if state["deal_type"] == "ichor" else "✅ Количество кассет."))
        await safe_send(context.bot, msg.chat_id, f"{label}\n\nШаг 4/6 — ЦЕНА (число):")
    elif step == 4:
        try: state["price"] = int(text)
        except ValueError:
            await safe_send(context.bot, msg.chat_id, "❌ Введи число."); return True
        state["step"] = 5
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🖤 ICHOR", callback_data=f"deal:cur:ichor:{update.effective_user.id}")],
            [InlineKeyboardButton("🎞️ TAPES", callback_data=f"deal:cur:tapes:{update.effective_user.id}")],
            [InlineKeyboardButton("🔴 ORNAMENTS", callback_data=f"deal:cur:ornaments:{update.effective_user.id}")],
            [InlineKeyboardButton("⭐ STARS", callback_data=f"deal:cur:stars:{update.effective_user.id}")],
        ])
        await safe_send(context.bot, msg.chat_id, "✅ Цена.\n\nШаг 5/6 — ВАЛЮТА:", reply_markup=kb)
    elif step == 6:
        dur = parse_duration(text)
        if dur <= 0:
            await safe_send(context.bot, msg.chat_id, "❌ Введи 30м/2ч/1д/7д."); return True
        expires = now_ts() + dur
        conn.cursor().execute("""INSERT INTO deals (title,deal_type,target,price,currency,expires_at,created_at,active)
            VALUES (?,?,?,?,?,?,?,1)""",
            (state["title"], state["deal_type"], state["target"], state["price"],
             state["currency"], expires, now_ts()))
        _commit()
        emoji = CURRENCY_EMOJI.get(state["currency"], "💱")
        dt = datetime.fromtimestamp(expires, MSK).strftime("%d.%m.%Y %H:%M")
        context.user_data.pop("deal_state", None)
        await safe_send(context.bot, msg.chat_id,
            f"✅ Предложение создано!\n\n📌 {state['title']}\n"
            f"💰 {state['price']} {emoji}\n⏳ До: {dt} МСК")
    return True


async def deal_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    state = context.user_data.get("deal_state")
    if not state:
        await q.answer("❌ Сессия сделки истекла.", show_alert=True); return
    action = parts[1]; await q.answer()
    if action == "type":
        state["deal_type"] = parts[2]; state["step"] = 3
        if parts[2] == "status":
            rows = []
            for name in STATUS_CATALOG:
                emoji = status_emoji(name)
                rows.append([InlineKeyboardButton(f"{emoji} {name}",
                    callback_data=f"deal:pickstatus:{name}:{q.from_user.id}")])
            await safe_send(context.bot, q.message.chat_id, "Выбери статус:",
                            reply_markup=InlineKeyboardMarkup(rows), **thread_kw(q.message))
        elif parts[2] == "ichor":
            await safe_send(context.bot, q.message.chat_id, "Сколько ИХОР выдавать?",
                            **thread_kw(q.message))
        else:
            await safe_send(context.bot, q.message.chat_id, "Сколько кассет выдавать?",
                            **thread_kw(q.message))
    elif action == "pickstatus":
        state["target"] = parts[2]; state["step"] = 4
        await safe_send(context.bot, q.message.chat_id,
                        "✅ Статус.\n\nШаг 4/6 — ЦЕНА (число):", **thread_kw(q.message))
    elif action == "cur":
        state["currency"] = parts[2]; state["step"] = 6
        await safe_send(context.bot, q.message.chat_id,
                        "✅ Валюта.\n\nШаг 6/6 — ВРЕМЯ (30м/2ч/1д/7д):", **thread_kw(q.message))


async def deldeal_cmd(update, context):
    if update.effective_user.id != OWNER_ID: return
    rows = _fetchall("SELECT * FROM deals WHERE active=1")
    if not rows:
        return await safe_send(context.bot, update.effective_message.chat_id, "Нет активных сделок.")
    kb_rows = []
    for d in rows:
        emoji = CURRENCY_EMOJI.get(d["currency"], "💱")
        kb_rows.append([InlineKeyboardButton(f"❌ {d['title']} ({d['price']} {emoji})",
            callback_data=f"deldeal:{d['id']}:{update.effective_user.id}")])
    await safe_send(context.bot, update.effective_message.chat_id,
                    "Выбери для удаления:", reply_markup=InlineKeyboardMarkup(kb_rows))


async def deldeal_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    did = int(parts[1])
    conn.cursor().execute("UPDATE deals SET active=0 WHERE id=?", (did,))
    _commit()
    await q.answer("✅ Предложение удалено.", show_alert=True)
    try: await q.edit_message_reply_markup(reply_markup=None)
    except Exception: pass


# ============================================================
# 11. ИХОРЛИНГИ
# ============================================================

async def ich_naming_handler(update, context) -> bool:
    if not context.user_data.get("ich_naming"): return False
    msg = update.effective_message
    name = (msg.text or "").strip()[:20]
    if not name: return False
    uid = update.effective_user.id
    conn.cursor().execute("INSERT INTO ichorlings (user_id,name,created_at,last_income) VALUES (?,?,?,?)",
                          (uid, name, now_ts(), now_ts()))
    _commit()
    context.user_data.pop("ich_naming", None)
    await reply_in_thread(update, context, f"✅ Питомец назван «{name}»!")
    return True


async def ichorlings_cmd(update, context):
    msg = update.effective_message
    if msg.chat.type != "private":
        return await reply_in_thread(update, context, "👁️‍🗨️ Только в ЛС.")
    uid = update.effective_user.id
    user = get_user(uid)
    pets = _fetchall("SELECT * FROM ichorlings WHERE user_id=?", (uid,))
    if not pets:
        return await reply_in_thread(update, context, "👁️‍🗨️ У тебя нет ихорлингов.")
    limit = 2 if has_certificate(user) else 1
    equipped = sum(1 for p in pets if p["equipped"])
    lines = [f"👁️‍🗨️ ТВОИ ИХОРЛИНГИ ({equipped}/{limit} надеты)", ""]
    rows = []
    for p in pets:
        mark = "✅ " if p["equipped"] else ""
        lines.append(f"{mark}{p['name']} | ур. {p['level']} | XP: {p['xp']}/500")
        rows.append([InlineKeyboardButton(f"{mark}{p['name']} (ур.{p['level']})",
                                          callback_data=f"ich:toggle:{p['id']}:{uid}")])
    lines += ["", "Нажми на питомца, чтобы надеть/снять."]
    await safe_send(context.bot, msg.chat_id, "\n".join(lines),
                    reply_markup=InlineKeyboardMarkup(rows))


async def ich_toggle_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    pet_id = int(parts[2]); uid = q.from_user.id
    pet = _fetchone("SELECT * FROM ichorlings WHERE id=? AND user_id=?", (pet_id, uid))
    if not pet: return await q.answer("❌", show_alert=True)
    user = get_user(uid)
    limit = 2 if has_certificate(user) else 1
    if pet["equipped"]:
        conn.cursor().execute("UPDATE ichorlings SET equipped=0 WHERE id=?", (pet_id,))
        _commit()
    else:
        if len(_fetchall("SELECT * FROM ichorlings WHERE user_id=? AND equipped=1", (uid,))) >= limit:
            return await q.answer("❌ Лимит достигнут.", show_alert=True)
        conn.cursor().execute("UPDATE ichorlings SET equipped=1 WHERE id=?", (pet_id,))
        _commit()
    await q.answer("✅")
    await ichorlings_cmd(update, context)


ICH_ACTIONS = ["погладить", "покормить", "обнять", "поиграть", "поговорить",
               "спеть", "пощекотать", "укусить", "полечить", "разбудить"]


async def ich_action_handler(update, context) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    m = re.match(r"^/?их(?:орлинг)?\s+(\w+)", text)
    if not m: return False
    action = m.group(1)
    if action not in ICH_ACTIONS: return False
    uid = update.effective_user.id
    pet = _fetchone("SELECT * FROM ichorlings WHERE user_id=? AND equipped=1", (uid,))
    if not pet:
        return await reply_in_thread(update, context, "❌ Нет активного ихорлинга.") or True
    user = get_user(uid)
    if now_ts() - (user["ichorling_last_action"] or 0) < ICHORLING_ACTION_CD:
        rem = ICHORLING_ACTION_CD - (now_ts() - (user["ichorling_last_action"] or 0))
        return await reply_in_thread(update, context,
            f"⏳ Следующее действие через {fmt_duration(rem)}.") or True
    xp_gain = random.randint(*ICHORLING_XP_PER_ACTION)
    new_xp = pet["xp"] + xp_gain
    level = pet["level"]; leveled = False
    while new_xp >= ICHORLING_XP_PER_LEVEL:
        new_xp -= ICHORLING_XP_PER_LEVEL; level += 1; leveled = True
    conn.cursor().execute("UPDATE ichorlings SET xp=?, level=? WHERE id=?", (new_xp, level, pet["id"]))
    conn.cursor().execute("UPDATE users SET ichorling_last_action=? WHERE user_id=?", (now_ts(), uid))
    _commit()
    header = f"{action.capitalize()} 👁️‍🗨️ {pet['name']}!\n+{xp_gain} XP"
    if leveled:
        if level % 3 == 0:
            conn.cursor().execute(
                "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
                (uid, "ИХОРЛИНГЕР", "👁️‍🗨️", now_ts()))
            _commit()
            await reply_in_thread(update, context,
                f"{header}\n\n🎁 Уровень {level}! Получен статус 👁️‍🗨️ ИХОРЛИНГЕР!")
        else:
            reward = random.randint(25, 80)
            conn.cursor().execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (reward, uid))
            _commit()
            await reply_in_thread(update, context,
                f"{header}\n\n🎁 Уровень {level}! +{reward} 🎞️ кассет!")
    else:
        await reply_in_thread(update, context, header)
    return True


async def ichorling_income_loop(app):
    while True:
        try:
            await asyncio.sleep(300)
            for pet in _fetchall("SELECT * FROM ichorlings WHERE equipped=1"):
                interval = random.randint(ICHORLING_INCOME_MIN_SEC, ICHORLING_INCOME_MAX_SEC)
                if now_ts() - (pet["last_income"] or 0) < interval: continue
                income = random.randint(ICHORLING_INCOME_MIN, ICHORLING_INCOME_MAX)
                conn.cursor().execute("UPDATE users SET tapes=tapes+? WHERE user_id=?",
                                      (income, pet["user_id"]))
                conn.cursor().execute("UPDATE ichorlings SET last_income=? WHERE id=?",
                                      (now_ts(), pet["id"]))
                _commit()
                try:
                    await app.bot.send_message(chat_id=pet["user_id"],
                        text=f"👁️‍🗨️ {pet['name']} принес тебе {income} 🎞️ кассет!")
                except Exception as e:
                    logger.warning(f"income dm: {e}")
        except Exception as e:
            logger.warning(f"income loop: {e}")


# ============================================================
# 12. ОТНОШЕНИЯ + СВАДЬБА
# ============================================================

async def relationships_cmd(update, context):
    msg = update.effective_message
    uid = update.effective_user.id
    if msg.reply_to_message:
        target = msg.reply_to_message.from_user
        if target.id == uid:
            return await reply_in_thread(update, context, "❌ Нельзя себе.")
        sender_row = get_user(uid) or register_user(update.effective_user)
        target_row = get_user(target.id) or register_user(target)
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Да",
                callback_data=f"rel_yes:{sender_row['user_id']}:{target_row['user_id']}:{target_row['user_id']}"),
            InlineKeyboardButton("❌ Нет",
                callback_data=f"rel_no:{sender_row['user_id']}:{target_row['user_id']}:{target_row['user_id']}"),
        ]])
        await safe_send(context.bot, msg.chat_id,
            f"💐 {display_name(sender_row)} предлагает отношения {display_name(target_row)}!\n\n"
            f"{display_name(target_row)}, согласен(на)?",
            reply_markup=kb, **thread_kw(msg))
        return
    user = get_user(uid)
    if user and user["partner_id"]:
        p = get_user(user["partner_id"])
        if p:
            return await reply_in_thread(update, context,
                f"💐 Ты в отношениях с {display_name(p)}.")
    await reply_in_thread(update, context,
        "💐 Ответь на сообщение, чтобы предложить отношения.")


async def rel_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    action = parts[0]
    sender_id = int(parts[1]); target_id = int(parts[2])
    author = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else target_id
    if not cb_check_author(q, author): return await _cb_reject(q)
    await q.answer()
    if action == "rel_no":
        await safe_edit(q, "💔 Отклонено."); return
    conn.cursor().execute(
        "UPDATE users SET partner_id=?, relationship_since=?, married=0, partner_points=0 WHERE user_id=?",
        (target_id, now_ts(), sender_id))
    conn.cursor().execute(
        "UPDATE users SET partner_id=?, relationship_since=?, married=0, partner_points=0 WHERE user_id=?",
        (sender_id, now_ts(), target_id))
    _commit()
    s = get_user(sender_id); t = get_user(target_id)
    await safe_edit(q, f"💐 {display_name(s)} и {display_name(t)} вместе! 🎉")


async def breakup_cmd(update, context):
    uid = update.effective_user.id
    user = register_user(update.effective_user)
    if not user["partner_id"]:
        return await reply_in_thread(update, context, "💔 Ты не в отношениях.")
    p = get_user(user["partner_id"])
    timer = fmt_duration_hm(now_ts() - (user["relationship_since"] or now_ts()))
    conn.cursor().execute(
        "UPDATE users SET partner_id=0, relationship_since=0, married=0, partner_points=0 WHERE user_id IN (?,?)",
        (uid, user["partner_id"]))
    _commit()
    await reply_in_thread(update, context,
        f"💔 {display_name(user)} и {display_name(p)} расстались.\n💐 Длилось: {timer}")


async def marriage_cmd(update, context):
    uid = update.effective_user.id
    user = register_user(update.effective_user)
    if not user["partner_id"]:
        return await reply_in_thread(update, context, "💔 Ты не в отношениях.")
    if user["married"]:
        return await reply_in_thread(update, context, "💍 Вы уже женаты.")
    p = get_user(user["partner_id"])
    if not p:
        return await reply_in_thread(update, context, "❌ Партнёр не найден.")
    if (user["partner_points"] or 0) < MARRIAGE_POINTS:
        return await reply_in_thread(update, context,
            f"💍 Пока рано — нужно {MARRIAGE_POINTS} очков пары "
            f"(у тебя {user['partner_points'] or 0}).")
    conn.cursor().execute("UPDATE users SET married=1 WHERE user_id IN (?,?)",
                          (uid, user["partner_id"]))
    _commit()
    await reply_in_thread(update, context,
        f"💍 {display_name(user)} и {display_name(p)} поженились! 🎉")


async def topcouples_cmd(update, context):
    rows = _fetchall("""SELECT * FROM users WHERE partner_id>0 AND user_id<partner_id
                        ORDER BY partner_points DESC LIMIT 10""")
    if not rows:
        return await reply_in_thread(update, context, "💐 ТОП ПАРОЧЕК\n\nПока пусто.")
    lines = ["💐 ТОП ПАРОЧЕК", ""]
    for i, r in enumerate(rows, 1):
        p = get_user(r["partner_id"])
        if not p: continue
        lines.append(f"{i}. {display_name(r)} + {display_name(p)} — {r['partner_points']} очков")
    await reply_in_thread(update, context, "\n".join(lines))


async def handle_partner_reply(update, context) -> bool:
    msg = update.effective_message
    if not msg or not msg.reply_to_message: return False
    uid = update.effective_user.id
    target = msg.reply_to_message.from_user
    user = get_user(uid)
    if not user or not user["partner_id"]: return False
    if user["partner_id"] != target.id: return False
    conn.cursor().execute("UPDATE users SET partner_points=partner_points+? WHERE user_id IN (?,?)",
                          (PARTNER_POINTS_PER_REPLY, uid, target.id))
    _commit()
    user = get_user(uid)
    if not user["married"] and (user["partner_points"] or 0) >= MARRIAGE_POINTS:
        p = get_user(user["partner_id"])
        if p:
            conn.cursor().execute("UPDATE users SET married=1 WHERE user_id IN (?,?)",
                                  (uid, target.id))
            _commit()
            await reply_in_thread(update, context,
                f"💍 {display_name(user)} и {display_name(p)} поженились! 🎉")
    return False


# ============================================================
# 13. ПЕРЕДАЧА ВАЛЮТЫ
# ============================================================

async def transfer_ichor(update, context, target_id, amount) -> bool:
    uid = update.effective_user.id
    if target_id == uid:
        return await reply_in_thread(update, context, "❌ Нельзя себе.") or True
    if amount < TRANSFER_ICHOR_MIN:
        return await reply_in_thread(update, context, f"❌ Минимум {TRANSFER_ICHOR_MIN} 🖤.") or True
    user = get_user(uid)
    if (user["ichor"] or 0) < amount:
        return await reply_in_thread(update, context, "❌ Недостаточно ихора.") or True
    commission = int(amount * TRANSFER_ICHOR_COMMISSION)
    net = amount - commission
    conn.cursor().execute("UPDATE users SET ichor=ichor-? WHERE user_id=?", (amount, uid))
    conn.cursor().execute("UPDATE users SET ichor=ichor+? WHERE user_id=?", (net, target_id))
    _commit()
    t = get_user(target_id)
    await reply_in_thread(update, context,
        f"✅ {display_name(user)} передал {display_name(t)} {amount} 🖤 (комиссия {commission} 🖤)")
    return True


async def transfer_tapes(update, context, target_id, amount) -> bool:
    uid = update.effective_user.id
    if target_id == uid:
        return await reply_in_thread(update, context, "❌ Нельзя себе.") or True
    if amount < TRANSFER_TAPES_MIN:
        return await reply_in_thread(update, context, f"❌ Минимум {TRANSFER_TAPES_MIN} 🎞️.") or True
    user = get_user(uid)
    if (user["tapes"] or 0) < amount:
        return await reply_in_thread(update, context, "❌ Недостаточно кассет.") or True
    commission = int(amount * TRANSFER_TAPES_COMMISSION)
    net = amount - commission
    conn.cursor().execute("UPDATE users SET tapes=tapes-? WHERE user_id=?", (amount, uid))
    conn.cursor().execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (net, target_id))
    _commit()
    t = get_user(target_id)
    await reply_in_thread(update, context,
        f"✅ {display_name(user)} передал {display_name(t)} {amount} 🎞️ (комиссия {commission} 🎞️)")
    return True


async def transfer_handler(update, context) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip()
    m = re.match(r"^передать\s+(ихор|кассеты)\s+@(\w+)\s+(\d+)", text, re.IGNORECASE)
    if m:
        cur, uname, amount = m.group(1).lower(), m.group(2), int(m.group(3))
        t = _fetchone("SELECT * FROM users WHERE username=?", (uname,))
        if not t:
            return await reply_in_thread(update, context, "❌ Пользователь не найден.") or True
        return (await transfer_ichor(update, context, t["user_id"], amount)
                if cur == "ихор" else
                await transfer_tapes(update, context, t["user_id"], amount))
    m2 = re.match(r"^передать\s+(ихор|кассеты)\s+(\d+)", text, re.IGNORECASE)
    if m2 and msg.reply_to_message:
        cur, amount = m2.group(1).lower(), int(m2.group(2))
        target_id = msg.reply_to_message.from_user.id
        return (await transfer_ichor(update, context, target_id, amount)
                if cur == "ихор" else
                await transfer_tapes(update, context, target_id, amount))
    return False


# ============================================================
# 14. ЛАЙКИ
# ============================================================

async def like_handler(update, context) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    if not (text == "лайк" or text.startswith("лайк ")): return False
    target_id = None
    m = re.search(r"@(\w+)", text)
    if m:
        t = _fetchone("SELECT * FROM users WHERE username=?", (m.group(1),))
        if t: target_id = t["user_id"]
    elif msg.reply_to_message and msg.reply_to_message.from_user:
        target_id = msg.reply_to_message.from_user.id
    if not target_id:
        return await reply_in_thread(update, context,
            "❌ Отметь @username или ответь на сообщение.") or True
    uid = update.effective_user.id
    if target_id == uid:
        return await reply_in_thread(update, context, "❌ Нельзя себе.") or True
    if _fetchone("SELECT 1 FROM profile_likes WHERE from_user=? AND to_user=?", (uid, target_id)):
        return await reply_in_thread(update, context,
            "❌ Ты уже лайкал этого пользователя.") or True
    t_row = get_user(target_id)
    if not t_row:
        try:
            tg_target = await context.bot.get_chat(target_id)
            register_user(tg_target)
        except Exception:
            return await reply_in_thread(update, context,
                "❌ Пользователь не найден.") or True
    conn.cursor().execute("INSERT INTO profile_likes (from_user,to_user,created_at) VALUES (?,?,?)",
                          (uid, target_id, now_ts()))
    conn.cursor().execute("UPDATE users SET likes=likes+1 WHERE user_id=?", (target_id,))
    _commit()
    u = get_user(uid); t = get_user(target_id)
    await reply_in_thread(update, context,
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
            if t: target_id = t["user_id"]
    if not target_id: return False
    uid = update.effective_user.id
    sender = get_user(uid)
    target = get_user(target_id)
    chat = msg.chat
    chat_title = chat.title or chat.full_name or str(chat.id)
    link = f"https://t.me/c/{str(chat.id).replace('-100','')}/{msg.message_id}"
    src = msg.reply_to_message.text if msg.reply_to_message and msg.reply_to_message.text else msg.text
    conn.cursor().execute("""INSERT INTO reports (from_user,target_user,chat_id,message_id,reason,created_at)
        VALUES (?,?,?,?,?,?)""",
        (uid, target_id, chat.id, msg.message_id, text, now_ts()))
    _commit()
    await safe_send(context.bot, OWNER_ID,
        f"🚨 РЕПОРТ\nОт: {display_name(sender)}\nНа: {display_name(target)}\n"
        f"Чат: {chat_title}\nСсылка: {link}\nТекст: {src}")
    return True


# ============================================================
# 16. НАКАЗАНИЯ (ИСПРАВЛЕНО)
# ============================================================

async def punishment_handler(update, context) -> bool:
    msg = update.effective_message
    if not msg.reply_to_message: return False
    text = (msg.text or "").strip().lower()
    if not text: return False
    parts = text.split(maxsplit=2)
    command = parts[0]
    if not is_admin(get_user(update.effective_user.id)): return False
    labels = {"бан": "🔨 Бан", "мут": "🔇 Мут", "кик": "👢 Кик"}
    if command not in labels and not command.startswith("варн"): return False

    target = msg.reply_to_message.from_user
    target_row = get_user(target.id) or register_user(target)
    duration = parse_duration(parts[1]) if len(parts) > 1 and parts[1] else 0
    reason = (" " + parts[2]) if len(parts) > 2 else ""
    if command in ("бан", "мут") and duration == 0: duration = 3600
    if command == "кик": duration = 0
    dur_text = f" на {fmt_duration(duration)}" if duration else ""
    reason_text = f" (причина: {reason.strip()})" if reason else ""

    if command.startswith("варн"):
        warns = (target_row["warns"] or 0) + 1
        conn.cursor().execute("UPDATE users SET warns=? WHERE user_id=?", (warns, target.id))
        _commit()
        await reply_in_thread(update, context,
            f"⚠️ Варн ({warns}/3) для {display_name(target_row)}{dur_text}{reason_text}")
        if warns >= 3:
            conn.cursor().execute("UPDATE users SET warns=0 WHERE user_id=?", (target.id,))
            _commit()
            await reply_in_thread(update, context,
                f"⚠️ 3-й варн! {display_name(target_row)}: реп -25.")
        return True

    label = labels[command]
    conn.cursor().execute("""INSERT INTO punishments (user_id,admin_id,type,duration,reason,created_at,expires_at)
        VALUES (?,?,?,?,?,?,?)""",
        (target.id, update.effective_user.id, command, duration, reason.strip(),
         now_ts(), now_ts() + duration if duration else 0))
    _commit()

    # ⚠️ ИСПРАВЛЕНО: бан/мут/кик
    try:
        if command == "бан":
            await context.bot.ban_chat_member(chat_id=msg.chat_id, user_id=target.id)
        elif command == "мут":
            until = now_ts() + duration if duration else 0
            perms = ChatPermissions(can_send_messages=False, can_send_audios=False,
                                    can_send_documents=False, can_send_photos=False,
                                    can_send_videos=False, can_send_video_notes=False,
                                    can_send_voice_notes=False, can_send_polls=False,
                                    can_send_other_messages=False, can_add_web_page_previews=False)
            await context.bot.restrict_chat_member(
                chat_id=msg.chat_id, user_id=target.id,
                permissions=perms, until_date=until if until else None)
        elif command == "кик":
            await context.bot.ban_chat_member(chat_id=msg.chat_id, user_id=target.id)
            await context.bot.unban_chat_member(chat_id=msg.chat_id, user_id=target.id)
    except Exception as e:
        logger.warning(f"punish {command}: {e}")
        return await reply_in_thread(update, context,
            f"❌ Не удалось выполнить {command}: {e}") or True

    await reply_in_thread(update, context,
        f"{label} для {display_name(target_row)}{dur_text}{reason_text}")
    return True


# ============================================================
# 17. GIFTSHOP
# ============================================================

async def giftshop_cmd(update, context):
    msg = update.effective_message
    author_id = update.effective_user.id
    user = register_user(update.effective_user)
    stock = _fetchall("SELECT * FROM giftshop_stock ORDER BY slot")
    lines = ["🎁 МАГАЗИН ПОДАРКОВ", "", "🌟 Уникальные статусы (ротация 12ч):"]
    rows = []
    if stock:
        for s in stock:
            lines.append(f"{s['status_emoji']} {s['status_name']} — {s['price']} 🔴")
            rows.append([InlineKeyboardButton(
                f"{s['status_emoji']} {s['status_name']} ({s['price']}🔴)",
                callback_data=f"gift_buy_status:{s['status_name']}:{author_id}")])
    else:
        lines.append("Пока пусто.")
    lines += ["", "🎁 ПОДАРКИ", "🎁 1250 КАССЕТ — 500 🔴", "", f"🔴 У тебя: {user['toys'] or 0}"]
    rows.append([InlineKeyboardButton("🎁 1250 КАССЕТ (500🔴)",
                                      callback_data=f"gift_buy_tapes:{author_id}")])
    await safe_send(context.bot, msg.chat_id, "\n".join(lines),
                    reply_markup=InlineKeyboardMarkup(rows), **thread_kw(msg))


async def gift_buy_status_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    name = parts[1]; await q.answer()
    row = _fetchone("SELECT * FROM giftshop_stock WHERE status_name=?", (name,))
    if not row: return await q.answer("❌", show_alert=True)
    user = register_user(q.from_user)
    if (user["toys"] or 0) < row["price"]:
        return await q.answer("❌ Недостаточно игрушек.", show_alert=True)
    conn.cursor().execute("UPDATE users SET toys=toys-? WHERE user_id=?",
                          (row["price"], q.from_user.id))
    conn.cursor().execute(
        "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
        (q.from_user.id, row["status_name"], row["status_emoji"], now_ts()))
    conn.cursor().execute("DELETE FROM giftshop_stock WHERE slot=?", (row["slot"],))
    _commit()
    await safe_send(context.bot, q.message.chat_id, "✅ Куплено!", **thread_kw(q.message))


async def gift_buy_tapes_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    user = register_user(q.from_user)
    if (user["toys"] or 0) < 500:
        return await q.answer("❌ Недостаточно игрушек.", show_alert=True)
    await q.answer()
    context.user_data["gift_awaiting_target"] = True
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("⏭️ Себе",
        callback_data=f"gift_skip:{q.from_user.id}")]])
    await safe_send(context.bot, q.message.chat_id,
                    "🎁 Отправь @username получателя или нажми «Себе».",
                    reply_markup=kb, **thread_kw(q.message))


async def gift_skip_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    await q.answer()
    context.user_data.pop("gift_awaiting_target", None)
    uid = q.from_user.id
    user = get_user(uid)
    if (user["toys"] or 0) < 500:
        return await q.answer("❌ Недостаточно игрушек.", show_alert=True)
    conn.cursor().execute("UPDATE users SET toys=toys-500, tapes=tapes+1250 WHERE user_id=?", (uid,))
    _commit()
    await safe_send(context.bot, q.message.chat_id, "🎁 +1250 🎞️ кассет!",
                    **thread_kw(q.message))


async def gift_awaiting_target_handler(update, context) -> bool:
    if not context.user_data.get("gift_awaiting_target"): return False
    msg = update.effective_message
    text = (msg.text or "").strip()
    m = re.search(r"@(\w+)", text)
    if not m: return False
    t = _fetchone("SELECT * FROM users WHERE username=?", (m.group(1),))
    if not t:
        await reply_in_thread(update, context, "❌ Пользователь не найден."); return True
    uid = update.effective_user.id
    user = get_user(uid)
    if (user["toys"] or 0) < 500:
        await reply_in_thread(update, context, "❌ Недостаточно игрушек."); return True
    conn.cursor().execute("UPDATE users SET toys=toys-500 WHERE user_id=?", (uid,))
    conn.cursor().execute("UPDATE users SET tapes=tapes+1250 WHERE user_id=?", (t["user_id"],))
    _commit()
    context.user_data.pop("gift_awaiting_target", None)
    sender = get_user(uid)
    await reply_in_thread(update, context,
        f"🎁 ВАМ ПОДАРОК! {display_name(sender)} отправил 1250 🎞️!")
    return True


async def giftshop_rotation_loop(app):
    while True:
        try:
            await asyncio.sleep(300)
            now = now_msk()
            if now.hour in (7, 19) and now.minute < 5:
                conn.cursor().execute("DELETE FROM giftshop_stock")
                catalog = [k for k, v in STATUS_CATALOG.items() if v[1] > 0]
                sample = random.sample(catalog, min(5, len(catalog)))
                for i, name in enumerate(sample, 1):
                    emoji, price, _ = STATUS_CATALOG[name]
                    conn.cursor().execute(
                        "INSERT INTO giftshop_stock (slot,status_name,status_emoji,price,is_status) VALUES (?,?,?,?,1)",
                        (i, name, emoji, price))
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


async def advent_cmd(update, context):
    user = register_user(update.effective_user)
    today = now_msk(); day = today.day
    if day not in ADVENT:
        return await reply_in_thread(update, context, "📅 Сегодня нет подарка.")
    if user["advent_last"] == today.strftime("%Y-%m-%d"):
        return await reply_in_thread(update, context, "📅 Уже забрал сегодня!")
    kind, val = ADVENT[day]
    conn.cursor().execute("UPDATE users SET advent_last=? WHERE user_id=?",
                          (today.strftime("%Y-%m-%d"), user["user_id"]))
    header = f"📅 Адвент — {day} декабря!\n\n"
    if kind == "toys":
        conn.cursor().execute("UPDATE users SET toys=toys+? WHERE user_id=?", (val, user["user_id"]))
        text = header + f"🎁 +{val} 🔴!"
    elif kind == "tapes":
        conn.cursor().execute("UPDATE users SET tapes=tapes+? WHERE user_id=?", (val, user["user_id"]))
        text = header + f"🎁 +{val} 🎞️!"
    elif kind == "ichor":
        conn.cursor().execute("UPDATE users SET ichor=ichor+? WHERE user_id=?", (val, user["user_id"]))
        text = header + f"🎁 +{val} 🖤!"
    elif kind == "boost":
        conn.cursor().execute("UPDATE users SET farm_boost_until=? WHERE user_id=?",
                              (now_ts() + val * 3600, user["user_id"]))
        text = header + f"🎁 Бонус фермы {val}ч!"
    elif kind == "x3":
        conn.cursor().execute("UPDATE users SET farm_x3_until=? WHERE user_id=?",
                              (now_ts() + val * 3600, user["user_id"]))
        text = header + f"🎁 Х3 {val}ч!"
    elif kind == "status":
        emoji = status_emoji(val)
        conn.cursor().execute(
            "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
            (user["user_id"], val, emoji, now_ts()))
        text = header + f"🎁 Статус {val}!"
    elif kind == "gigi_token":
        conn.cursor().execute("UPDATE users SET toys=toys+? WHERE user_id=?", (1, user["user_id"]))
        text = header + "🎁 +1 🔴!"
    else:
        text = header
    _commit()
    await reply_in_thread(update, context, text)


# ============================================================
# 19. НГ-ИВЕНТ
# ============================================================

def ng_event_counter(user_row) -> None:
    today = now_msk().strftime("%Y-%m-%d")
    toys_today = user_row["toys_today"] or 0
    if (user_row["toys_day"] or "") != today: toys_today = 0
    new_msgs = (user_row["msg_counter"] or 0) + 1
    if new_msgs >= 25:
        new_msgs = 0
        if toys_today < 50:
            gain = min(2, 50 - toys_today)
            toys_today += gain
            conn.cursor().execute("UPDATE users SET toys=toys+? WHERE user_id=?",
                                  (gain, user_row["user_id"]))
    conn.cursor().execute("UPDATE users SET msg_counter=?, toys_today=?, toys_day=? WHERE user_id=?",
                          (new_msgs, toys_today, today, user_row["user_id"]))
    _commit()


# ============================================================
# 20. ТОПЫ (ИСПРАВЛЕНО: сброс в 00:00 МСК, итоги в чат запроса)
# ============================================================

async def top_all_cmd(update, context):
    msg = update.effective_message
    rows = _fetchall("SELECT * FROM users ORDER BY total_msgs DESC LIMIT 10")
    lines = ["🏆 ТОП ВСЯ (за всё время)", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {display_name(r)} — {r['total_msgs'] or 0} соо")
    # запоминаем чат для итогов
    conn.cursor().execute("INSERT OR REPLACE INTO settings (name,value) VALUES ('top_chat_id',?)",
                          (str(msg.chat_id),))
    conn.cursor().execute("INSERT OR REPLACE INTO settings (name,value) VALUES ('top_thread_id',?)",
                          (str(getattr(msg, "message_thread_id", 0) or 0),))
    _commit()
    await reply_in_thread(update, context, "\n".join(lines))


async def top_daily_cmd(update, context):
    msg = update.effective_message
    rows = _fetchall("SELECT * FROM users ORDER BY daily_msgs DESC LIMIT 10")
    lines = ["🏆 ТОП ДЕНЬ (за сегодня)", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}. {display_name(r)} — {r['daily_msgs'] or 0} соо")
    total = sum((r["daily_msgs"] or 0) for r in rows)
    now = now_msk()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    rem = int((tomorrow - now).total_seconds())
    lines += ["————————————", f"ВСЕГО СООБЩЕНИЙ: {total}", f"До сброса {fmt_duration_hm(rem)}."]
    # запоминаем чат для итогов
    conn.cursor().execute("INSERT OR REPLACE INTO settings (name,value) VALUES ('top_chat_id',?)",
                          (str(msg.chat_id),))
    conn.cursor().execute("INSERT OR REPLACE INTO settings (name,value) VALUES ('top_thread_id',?)",
                          (str(getattr(msg, "message_thread_id", 0) or 0),))
    _commit()
    await reply_in_thread(update, context, "\n".join(lines))


async def _daily_top_reset_loop(app):
    """Каждые 00:00 МСК сбрасываем daily_msgs и шлём итоги в чат/тему последнего запроса."""
    last_day = _fetchone("SELECT value FROM settings WHERE name='last_reset_day'")
    last_day = last_day["value"] if last_day else ""
    while True:
        try:
            await asyncio.sleep(60)
            now = now_msk(); today = now.strftime("%Y-%m-%d")
            # Ждём 00:00 + 60 сек, чтобы точно был новый день
            if now.hour == 0 and now.minute < 5 and last_day != today:
                last_day = today
                rows = _fetchall("SELECT * FROM users ORDER BY daily_msgs DESC LIMIT 3")
                if rows and (rows[0]["daily_msgs"] or 0) > 0:
                    rewards = []
                    for i, r in enumerate(rows, 1):
                        reward = DAILY_TOP_REWARDS.get(i, 0)
                        if reward and (r["daily_msgs"] or 0) > 0:
                            conn.cursor().execute("UPDATE users SET ichor=ichor+? WHERE user_id=?",
                                                  (reward, r["user_id"]))
                            rewards.append(f"{['🥇','🥈','🥉'][i-1]} {display_name(r)} — {r['daily_msgs']} соо!\n"
                                           f"Награда: {reward} ихора")
                    _commit()
                    if rewards:
                        text = ("🥇 ТОП ОБНОВИЛСЯ!\n"
                                "Вот награды топ-3 самым активным:\n\n"
                                + "\n".join(rewards)
                                + "\n\nНаграда зачислена топам на баланс.")
                        # отправляем в последний чат/тему где запрашивали топ
                        chat_row = _fetchone("SELECT value FROM settings WHERE name='top_chat_id'")
                        thread_row = _fetchone("SELECT value FROM settings WHERE name='top_thread_id'")
                        if chat_row:
                            tid = int(thread_row["value"]) if thread_row and thread_row["value"] else 0
                            kw = {"message_thread_id": tid} if tid else {}
                            try:
                                await app.bot.send_message(chat_id=int(chat_row["value"]),
                                                           text=text, **kw)
                            except Exception as e:
                                logger.warning(f"top reset send: {e}")
                # сбрасываем всех на 0
                conn.cursor().execute("UPDATE users SET daily_msgs=0, daily_day=?", (today,))
                conn.cursor().execute("INSERT OR REPLACE INTO settings (name,value) VALUES ('last_reset_day',?)",
                                      (today,))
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
    "💐 отношения / 💔 развод\n"
    "⭐ +реп (ответом)\n"
    "🛒 магазин / shop\n"
    "🎁 ивент / giftshop\n"
    "🎄 /event — ивентовые титулы\n"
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


async def start_cmd(update, context):
    tg_user = update.effective_user
    if not tg_user: return
    register_user(tg_user)
    args = context.args or []
    if args and args[0] == "edit":
        return await edit_menu_cmd(update, context)
    await reply_in_thread(update, context, START_TEXT.format(first_name=tg_user.first_name or "друг"))


async def welcome_new_members(update, context):
    msg = update.effective_message
    if not msg or not msg.new_chat_members: return
    for m in msg.new_chat_members:
        if m.is_bot: continue
        register_user(m)
        await safe_send(context.bot, msg.chat_id,
                        WELCOME_TEXT.format(first_name=m.first_name or "друг"),
                        **thread_kw(msg))


# ============================================================
# 22. ИВЕНТ-МАГАЗИН (/event)
# ============================================================

async def event_cmd(update, context):
    msg = update.effective_message
    author_id = update.effective_user.id
    user = register_user(update.effective_user)
    lines = [
        "🎄 ИВЕНТОВЫЙ МАГАЗИН",
        "",
        f"🔴 У тебя: {user['toys'] or 0}",
        "",
        "🎁 ТИТУЛЫ (125 🔴 каждый):",
    ]
    rows = []
    for name, (emoji, price) in EVENT_STATUSES.items():
        lines.append(f"{emoji} {name} — {price} 🔴")
        rows.append([InlineKeyboardButton(
            f"{emoji} {name} ({price}🔴)",
            callback_data=f"evt:buy:{name}:{author_id}")])
    await safe_send(context.bot, msg.chat_id, "\n".join(lines),
                    reply_markup=InlineKeyboardMarkup(rows), **thread_kw(msg))


async def event_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    name = parts[2]
    await q.answer()
    if name not in EVENT_STATUSES:
        return await q.answer("❌ Титул недоступен.", show_alert=True)
    emoji, price = EVENT_STATUSES[name]
    user = register_user(q.from_user)
    if (user["toys"] or 0) < price:
        return await q.answer("❌ Недостаточно орнаментов.", show_alert=True)
    conn.cursor().execute("UPDATE users SET toys=toys-? WHERE user_id=?",
                          (price, q.from_user.id))
    conn.cursor().execute(
        "INSERT OR IGNORE INTO user_statuses (user_id,status_name,status_emoji,acquired_at) VALUES (?,?,?,?)",
        (q.from_user.id, name, emoji, now_ts()))
    _commit()
    await safe_send(context.bot, q.message.chat_id,
                    f"✅ Куплено! {emoji} {name}", **thread_kw(q.message))


# ============================================================
# 23. РОЛИ — выдача и список
# ============================================================

async def setrole_cmd(update, context):
    """/setrole (@юз) РОЛЬ — выдать роль. Если ответ — @юз не нужен."""
    msg = update.effective_message
    admin_row = get_user(update.effective_user.id)
    if not is_admin(admin_row):
        return await reply_in_thread(update, context, "❌ Только для админов.")
    args = context.args or []
    if not args:
        return await reply_in_thread(update, context,
            "Использование:\n/setrole @username РОЛЬ\n"
            "или ответом: /setrole РОЛЬ")
    target_row = None; role_parts = args
    if args[0].startswith("@"):
        uname = args[0].lstrip("@")
        target_row = _fetchone("SELECT * FROM users WHERE username=?", (uname,))
        role_parts = args[1:]
    elif msg.reply_to_message and msg.reply_to_message.from_user:
        target_row = get_user(msg.reply_to_message.from_user.id) \
                     or register_user(msg.reply_to_message.from_user)
        role_parts = args
    if not target_row:
        return await reply_in_thread(update, context, "❌ Пользователь не найден.")
    if not role_parts:
        return await reply_in_thread(update, context, "❌ Укажи роль.")
    new_role = " ".join(role_parts).strip()
    conn.cursor().execute("UPDATE users SET role=? WHERE user_id=?",
                          (new_role, target_row["user_id"]))
    _commit()
    await reply_in_thread(update, context,
        f"✅ Роль {display_name(target_row)} изменена на «{new_role}».")


async def setrole_text_handler(update, context) -> bool:
    """Обработка «роль @юз РОЛЬ» / «роль РОЛЬ» (ответом)."""
    msg = update.effective_message
    text = (msg.text or "").strip()
    m = re.match(r"^(?:/)?роль\s+(.+)$", text, re.IGNORECASE)
    if not m: return False
    admin_row = get_user(update.effective_user.id)
    if not is_admin(admin_row):
        return await reply_in_thread(update, context, "❌ Только для админов.") or True
    rest = m.group(1).strip()
    target_row = None
    if rest.startswith("@"):
        parts = rest.split(maxsplit=1)
        uname = parts[0].lstrip("@")
        target_row = _fetchone("SELECT * FROM users WHERE username=?", (uname,))
        if len(parts) < 2:
            return await reply_in_thread(update, context, "❌ Укажи роль.") or True
        new_role = parts[1].strip()
    elif msg.reply_to_message and msg.reply_to_message.from_user:
        target_row = get_user(msg.reply_to_message.from_user.id) \
                     or register_user(msg.reply_to_message.from_user)
        new_role = rest
    else:
        return await reply_in_thread(update, context,
            "❌ Отметь @юз или ответь на сообщение.") or True
    if not target_row:
        return await reply_in_thread(update, context, "❌ Пользователь не найден.") or True
    conn.cursor().execute("UPDATE users SET role=? WHERE user_id=?",
                          (new_role, target_row["user_id"]))
    _commit()
    await reply_in_thread(update, context,
        f"✅ Роль {display_name(target_row)} изменена на «{new_role}».")
    return True


async def roles_cmd(update, context):
    """/roles или «роли» — список всех ролей в ЛС админу."""
    msg = update.effective_message
    admin_row = get_user(update.effective_user.id)
    if not is_admin(admin_row):
        return await reply_in_thread(update, context, "❌ Только для админов.")
    rows = _fetchall("SELECT user_id, username, first_name, role FROM users ORDER BY role, user_id")
    if not rows:
        return await safe_send(context.bot, update.effective_user.id, "Ролей нет.")
    # группируем по роли
    grouped = {}
    for r in rows:
        grouped.setdefault(r["role"] or "Участник", []).append(
            f"@{r['username']}" if r["username"] else (r["first_name"] or r["user_id"]))
    lines = ["📋 СПИСОК РОЛЕЙ", ""]
    for role, users in grouped.items():
        lines.append(f"🔹 {role} ({len(users)}):")
        for u in users[:50]:
            lines.append(f"  • {u}")
        if len(users) > 50:
            lines.append(f"  … и ещё {len(users)-50}")
        lines.append("")
    text = "\n".join(lines)
    # отправляем в ЛС
    try:
        await context.bot.send_message(chat_id=update.effective_user.id, text=text[:4096])
    except Exception as e:
        logger.warning(f"roles dm: {e}")
        await reply_in_thread(update, context, "❌ Не удалось отправить в ЛС. Напиши боту в личку.")


async def roles_text_handler(update, context) -> bool:
    text = (update.effective_message.text or "").strip().lower()
    if text not in ("роли", "/roles"): return False
    await roles_cmd(update, context)
    return True


# ============================================================
# 24. РАССЫЛКА (/CreateMailing)
# ============================================================

async def createmailing_cmd(update, context):
    msg = update.effective_message
    admin_row = get_user(update.effective_user.id)
    if not admin_row or not is_admin(admin_row):
        return await safe_send(context.bot, msg.chat_id, "❌ Только для админов.")
    if msg.chat.type != "private":
        return await safe_send(context.bot, msg.chat_id, "❌ Только в ЛС бота.")
    context.user_data["mailing"] = {
        "text": "", "photo": None, "interval": 0, "targets": [], "step": "photo",
    }
    await safe_send(context.bot, msg.chat_id,
        "📨 СОЗДАНИЕ РАССЫЛКИ\n\n"
        "Шаг 1/4 — Отправь ФОТО (или напиши «пропустить» чтобы без фото).\n"
        "/cancel — отменить.")


async def mailing_cancel_cmd(update, context):
    if context.user_data.pop("mailing", None):
        await safe_send(context.bot, update.effective_message.chat_id, "Рассылка отменена.")


async def mailing_handler(update, context) -> bool:
    state = context.user_data.get("mailing")
    if not state: return False
    msg = update.effective_message
    step = state["step"]

    if step == "photo":
        if msg.photo:
            state["photo"] = msg.photo[-1].file_id
            state["step"] = "text"
            await safe_send(context.bot, msg.chat_id,
                "✅ Фото принято.\n\nШаг 2/4 — Отправь ТЕКСТ рассылки:")
        elif (msg.text or "").strip().lower() == "пропустить":
            state["step"] = "text"
            await safe_send(context.bot, msg.chat_id,
                "✅ Без фото.\n\nШаг 2/4 — Отправь ТЕКСТ рассылки:")
        else:
            await safe_send(context.bot, msg.chat_id, "❌ Отправь фото или напиши «пропустить».")
        return True

    if step == "text":
        state["text"] = (msg.text or "").strip()
        if not state["text"]:
            await safe_send(context.bot, msg.chat_id, "❌ Текст пустой."); return True
        state["step"] = "interval"
        await safe_send(context.bot, msg.chat_id,
            "✅ Текст принят.\n\nШаг 3/4 — ЧЕРЕЗ СКОЛЬКО РАЗОСЛАТЬ?\n"
            "Формат: 1м / 30м / 2ч / 1д")
        return True

    if step == "interval":
        secs = parse_duration(msg.text or "")
        if secs <= 0:
            await safe_send(context.bot, msg.chat_id, "❌ Введи 30м/1ч/1д."); return True
        state["interval"] = secs
        state["step"] = "target"
        # список чатов, где бот админ
        chats = await _get_bot_admin_chats(context)
        buttons = []
        for c in chats[:20]:
            buttons.append([InlineKeyboardButton(c["title"][:50],
                callback_data=f"mail:chat:{c['id']}:{update.effective_user.id}")])
        buttons.append([InlineKeyboardButton("🌍 ВСЕ (все чаты где бот админ)",
            callback_data=f"mail:all:{update.effective_user.id}")])
        await safe_send(context.bot, msg.chat_id,
            "✅ Время принято.\n\nШаг 4/4 — КУДА РАССЫЛАТЬ?",
            reply_markup=InlineKeyboardMarkup(buttons))
        return True
    return True


async def _get_bot_admin_chats(context) -> List[dict]:
    """Все чаты, где бот админ (упрощённо: все чаты где его видели)."""
    # В реальности PTB не хранит список чатов — берём из settings (last_chat_id) + топ чатов
    chats = {}
    for key in ("last_chat_id", "top_chat_id"):
        row = _fetchone("SELECT value FROM settings WHERE name=?", (key,))
        if row and row["value"]:
            try:
                cid = int(row["value"])
                if cid not in chats:
                    try:
                        chat = await context.bot.get_chat(cid)
                        chats[cid] = {"id": cid, "title": chat.title or chat.full_name or str(cid)}
                    except Exception:
                        chats[cid] = {"id": cid, "title": str(cid)}
            except Exception:
                pass
    return list(chats.values())


async def mailing_callback(update, context):
    q = update.callback_query
    parts = q.data.split(":")
    author = int(parts[-1]) if parts[-1].isdigit() else None
    if not cb_check_author(q, author): return await _cb_reject(q)
    state = context.user_data.get("mailing")
    if not state:
        await q.answer("❌ Сессия истекла.", show_alert=True); return
    await q.answer()

    if parts[1] == "chat":
        try: state["targets"] = [int(parts[2])]
        except Exception: state["targets"] = []
    elif parts[1] == "all":
        chats = await _get_bot_admin_chats(context)
        state["targets"] = [c["id"] for c in chats]
    else:
        return

    # запуск рассылки
    delay = state["interval"]
    await safe_send(context.bot, q.message.chat_id,
        f"✅ Рассылка запущена через {fmt_duration_hm(delay)}.\n"
        f"Чатов: {len(state['targets'])}")
    context.user_data.pop("mailing", None)
    # в фоне
    asyncio.create_task(_run_mailing(context, state, delay))


async def _run_mailing(context, state: dict, delay: int):
    await asyncio.sleep(delay)
    text = state["text"]; photo = state.get("photo")
    sent = 0; failed = 0
    for cid in state["targets"]:
        try:
            if photo:
                await context.bot.send_photo(chat_id=cid, photo=photo, caption=text)
            else:
                await context.bot.send_message(chat_id=cid, text=text)
            sent += 1
            await asyncio.sleep(0.1)
        except Exception as e:
            failed += 1
            logger.warning(f"mail {cid}: {e}")
    try:
        await context.bot.send_message(chat_id=OWNER_ID,
            text=f"📨 Рассылка завершена.\nОтправлено: {sent}\nОшибок: {failed}")
    except Exception:
        pass


# ============================================================
# 25. text_router
# ============================================================

async def text_router(update, context):
    msg = update.effective_message
    tg_user = update.effective_user
    if not msg or not tg_user: return

    user = register_user(tg_user)
    ng_event_counter(user)

    today = now_msk().strftime("%Y-%m-%d")
    daily = 0 if (user["daily_day"] or "") != today else (user["daily_msgs"] or 0)
    daily += 1
    total = (user["total_msgs"] or 0) + 1
    conn.cursor().execute("UPDATE users SET daily_msgs=?, total_msgs=?, daily_day=? WHERE user_id=?",
                          (daily, total, today, tg_user.id))
    _commit()

    # рассылка
    if context.user_data.get("mailing"):
        if await mailing_handler(update, context): return

    if context.user_data.get("gift_awaiting_target"):
        if await gift_awaiting_target_handler(update, context): return
    if context.user_data.get("deal_state"):
        if await deal_state_handler(update, context): return
    if context.user_data.get("ich_naming"):
        if await ich_naming_handler(update, context): return
    if context.user_data.get("editing_field"):
        if await edit_text_input(update, context): return

    if await punishment_handler(update, context): return
    if await handle_partner_reply(update, context): return
    if await rp_handler(update, context): return
    if await like_handler(update, context): return
    if await report_handler(update, context): return
    if await transfer_handler(update, context): return
    if await setrole_text_handler(update, context): return
    if await roles_text_handler(update, context): return

    text = (msg.text or "").strip().lower()

    if text in ("профиль", "профиль @"):
        await profile_cmd(update, context); return
    if text.startswith("профиль "):
        m = re.match(r"^профиль\s+@(\w+)", text)
        if m:
            context.args = [f"@{m.group(1)}"]
            await profile_cmd(update, context); return

    command_map = {
        ("ферма", "фарм", "кассеты"): farm_handler,
        ("мой профиль",): my_profile_cmd,
        ("старт", "начать"): start_cmd,
        ("редактировать профиль", "изменить профиль"): edit_menu_cmd,
        ("мои статусы", "статусы"): statuses_cmd,
        ("мои ихорлинги",): ichorlings_cmd,
        ("отношения",): relationships_cmd,
        ("развод", "расстаться"): breakup_cmd,
        ("свадьба",): marriage_cmd,
        ("+реп", "реп"): reputation_cmd,
        ("магазин", "shop"): shop_cmd,
        ("ивент", "giftshop"): giftshop_cmd,
        ("эвент", "event", "/event"): event_cmd,
        ("адвент", "advent", "календарь"): advent_cmd,
        ("топ вся", "топ все", "top all"): top_all_cmd,
        ("топ день", "топ сутки", "top daily"): top_daily_cmd,
        ("топ парочек", "topcouples"): topcouples_cmd,
    }
    for keys, handler in command_map.items():
        if text in keys:
            await handler(update, context); return

    if await ich_action_handler(update, context): return


# ============================================================
# 26. РЕПУТАЦИЯ (+реп) — только likes-совместимая, без "репутации профиля"
# ============================================================

async def reputation_cmd(update, context):
    """+реп — legacy, начисляет лайк (если ещё не лайкал)."""
    msg = update.effective_message
    if not msg.reply_to_message:
        return await reply_in_thread(update, context, "❌ Ответь на сообщение участника.")
    target = msg.reply_to_message.from_user
    uid = update.effective_user.id
    if target.id == uid:
        return await reply_in_thread(update, context, "❌ Нельзя себе.")
    if _fetchone("SELECT 1 FROM profile_likes WHERE from_user=? AND to_user=?", (uid, target.id)):
        return await reply_in_thread(update, context,
            "❌ Ты уже лайкал этого пользователя.")
    register_user(target)
    conn.cursor().execute("INSERT INTO profile_likes (from_user,to_user,created_at) VALUES (?,?,?)",
                          (uid, target.id, now_ts()))
    conn.cursor().execute("UPDATE users SET likes=likes+1 WHERE user_id=?", (target.id,))
    _commit()
    t = get_user(target.id)
    await reply_in_thread(update, context,
        f"⭐ {display_name(t)}: +1 лайк ({t['likes'] or 0} 👍)")


# ============================================================
# 27. СТАТУСЫ
# ============================================================

async def statuses_cmd(update, context):
    msg = update.effective_message
    if msg.chat.type != "private":
        return await reply_in_thread(update, context, "🌟 Только в ЛС.")
    uid = update.effective_user.id
    rows = _fetchall("SELECT * FROM user_statuses WHERE user_id=?", (uid,))
    if not rows:
        return await reply_in_thread(update, context, "🌟 У тебя нет статусов.")
    text = "🌟 Твои статусы:\n" + "\n".join(f"{r['status_emoji']} {r['status_name']}" for r in rows)
    await safe_send(context.bot, msg.chat_id, text)


async def show_statuses_ls(update, context):
    q = update.callback_query
    uid = q.from_user.id
    user = get_user(uid)
    active = user["status"] if user else None
    rows = _fetchall("SELECT * FROM user_statuses WHERE user_id=?", (uid,))
    lines = [f"🌟 Твои статусы (активный: {active or '—'}):", ""]
    kb_rows = []
    for r in rows:
        mark = "✅ " if active == r["status_name"] else ""
        lines.append(f"{mark}{r['status_emoji']} {r['status_name']}")
        kb_rows.append([InlineKeyboardButton(
            f"{mark}{r['status_emoji']} {r['status_name']}",
            callback_data=f"edit:setstatus:{r['status_name']}:{uid}")])
    kb_rows.append([InlineKeyboardButton("🚫 Снять статус",
        callback_data=f"edit:setstatus:__none__:{uid}")])
    kb_rows.append([InlineKeyboardButton("↩️ Назад", callback_data=f"edit_menu:{uid}")])
    await safe_edit(q, "\n".join(lines), reply_markup=InlineKeyboardMarkup(kb_rows))


# ============================================================
# 28. РП
# ============================================================

RP_ACTIONS = {
    "обнять": ("🫂", "обнял(а)"),
    "поцеловать": ("😘", "поцеловал(а)"),
    "ударить": ("👊", "ударил(а)"),
    "погладить": ("✋", "погладил(а)"),
    "пнуть": ("🦶", "пнул(а)"),
    "куснуть": ("😬", "куснул(а)"),
    "пощекотать": ("🤣", "пощекотал(а)"),
    "покормить": ("🍱", "покормил(а)"),
    "спеть": ("🎤", "спел(а) для"),
    "поговорить": ("💬", "поговорил(а) с"),
    "улыбнуться": ("😊", "улыбнулся(ась)"),
    "подмигнуть": ("😉", "подмигнул(а)"),
    "помахать": ("👋", "помахал(а)"),
    "поздравить": ("🎉", "поздравил(а)"),
}


async def rp_handler(update, context) -> bool:
    msg = update.effective_message
    text = (msg.text or "").strip().lower()
    if not text: return False
    parts = text.split(maxsplit=1)
    action = parts[0]
    if action not in RP_ACTIONS: return False
    target_row = None
    if msg.reply_to_message:
        target_row = get_user(msg.reply_to_message.from_user.id) or register_user(msg.reply_to_message.from_user)
    elif len(parts) > 1 and parts[1].startswith("@"):
        uname = parts[1].lstrip("@").split()[0]
        target_row = _fetchone("SELECT * FROM users WHERE username=?", (uname,))
    if not target_row:
        return await reply_in_thread(update, context,
            f"❌ Ответь на сообщение участника или укажи @username.\n"
            f"Пример: {action} @username") or True
    user = register_user(update.effective_user)
    emoji, verb = RP_ACTIONS[action]
    line1 = f"{emoji} {display_name(user)} {verb} {display_name(target_row)}"
    love_line = ""
    uid = user["user_id"]; tid = target_row["user_id"]
    in_rel = (user["partner_id"] == tid) and (target_row["partner_id"] == uid)
    if in_rel and (user["married"] or target_row["married"]):
        conn.cursor().execute("UPDATE users SET partner_points=partner_points+? WHERE user_id IN (?,?)",
                              (PARTNER_POINTS_PER_REPLY, uid, tid))
        _commit()
        love_line = "\n\n❤️ +2 любви"
    await reply_in_thread(update, context, line1 + love_line)
    return True


# ============================================================
# 29. main()
# ============================================================

async def post_init(app):
    me = await app.bot.get_me()
    app.bot_data["username"] = me.username
    logger.info(f"Bot @{me.username} started")

    if not _fetchall("SELECT * FROM giftshop_stock"):
        catalog = [k for k, v in STATUS_CATALOG.items() if v[1] > 0]
        sample = random.sample(catalog, min(5, len(catalog)))
        for i, name in enumerate(sample, 1):
            emoji, price, _ = STATUS_CATALOG[name]
            conn.cursor().execute(
                "INSERT INTO giftshop_stock (slot,status_name,status_emoji,price,is_status) VALUES (?,?,?,?,1)",
                (i, name, emoji, price))
        _commit()

    if not _fetchall("SELECT * FROM shop_stock"):
        catalog = [k for k, v in STATUS_CATALOG.items() if v[1] > 0 and v[2] is False]
        sample = random.sample(catalog, min(5, len(catalog)))
        for i, name in enumerate(sample, 1):
            emoji, price, _ = STATUS_CATALOG[name]
            conn.cursor().execute(
                "INSERT INTO shop_stock (slot,status_name,status_emoji,price,is_limited,available_until) VALUES (?,?,?,?,0,0)",
                (i, name, emoji, price))
        _commit()

    asyncio.create_task(ichorling_income_loop(app))
    asyncio.create_task(_daily_top_reset_loop(app))
    asyncio.create_task(giftshop_rotation_loop(app))


def main():
    db_init()
    app = Application.builder().token(TOKEN).post_init(post_init).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("setrole", setrole_cmd))
    app.add_handler(CommandHandler("roles", roles_cmd))
    app.add_handler(CommandHandler("createmailing", createmailing_cmd))
    app.add_handler(CommandHandler("cancel", mailing_cancel_cmd))
    app.add_handler(CommandHandler("event", event_cmd))
    app.add_handler(CommandHandler("setdeal", setdeal_cmd))
    app.add_handler(CommandHandler("deldeal", deldeal_cmd))
    app.add_handler(CommandHandler("ichorlings", ichorlings_cmd))

    app.add_handler(CallbackQueryHandler(edit_callback, pattern=r"^edit"))
    app.add_handler(CallbackQueryHandler(shop_callback, pattern=r"^shop:"))
    app.add_handler(CallbackQueryHandler(deal_callback, pattern=r"^deal:"))
    app.add_handler(CallbackQueryHandler(deldeal_callback, pattern=r"^deldeal:"))
    app.add_handler(CallbackQueryHandler(gift_buy_status_callback, pattern=r"^gift_buy_status:"))
    app.add_handler(CallbackQueryHandler(gift_buy_tapes_callback, pattern=r"^gift_buy_tapes:"))
    app.add_handler(CallbackQueryHandler(gift_skip_callback, pattern=r"^gift_skip:"))
    app.add_handler(CallbackQueryHandler(rel_callback, pattern=r"^rel_"))
    app.add_handler(CallbackQueryHandler(ich_toggle_callback, pattern=r"^ich:toggle:"))
    app.add_handler(CallbackQueryHandler(event_callback, pattern=r"^evt:buy:"))
    app.add_handler(CallbackQueryHandler(mailing_callback, pattern=r"^mail:"))

    app.add_handler(PreCheckoutQueryHandler(pre_checkout_handler))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))
    app.add_handler(MessageHandler(filters.PHOTO, edit_photo_input))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_members))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    logger.info("Starting polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
