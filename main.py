import os
import re
import time
import asyncio
import random
import sqlite3
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatPermissions
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# ==========================================
# CONFIG
# ==========================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OWNER_ID = 7783222972

COOLDOWN = 2 * 60 * 60
DATABASE = "gardenview.db"

REP_COOLDOWN = 5 * 60
REP_MAX = 100
REP_START = 10

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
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
    photo1 TEXT,
    photo2 TEXT,
    photo3 TEXT
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS settings (
    name TEXT PRIMARY KEY,
    value TEXT
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS punishments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    admin_id INTEGER,
    type TEXT,
    duration INTEGER,
    reason TEXT,
    created_at INTEGER,
    expires_at INTEGER
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id INTEGER,
    title TEXT,
    description TEXT,
    banner_file_id TEXT,
    button_text TEXT DEFAULT 'УЧАСТВУЮ',
    button_color TEXT DEFAULT '⚪',
    end_type TEXT,
    end_time INTEGER DEFAULT 0,
    end_count INTEGER DEFAULT 0,
    entry_type TEXT DEFAULT 'free',
    ticket_price INTEGER DEFAULT 0,
    ticket_max INTEGER DEFAULT 0,
    chat_id INTEGER DEFAULT 0,
    message_id INTEGER DEFAULT 0,
    status TEXT DEFAULT 'draft',
    created_at INTEGER,
    winner_id INTEGER DEFAULT 0
)
""")

db.execute("""
CREATE TABLE IF NOT EXISTS giveaway_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    giveaway_id INTEGER,
    user_id INTEGER,
    tickets INTEGER DEFAULT 1,
    created_at INTEGER
)
""")

db.commit()

# Миграции для старых баз
existing_cols = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
migrations = {
    "reputation": "INTEGER DEFAULT 10",
    "last_rep": "INTEGER DEFAULT 0",
    "warns": "INTEGER DEFAULT 0",
    "nickname": "TEXT",
    "pronouns": "TEXT",
    "bio": "TEXT",
    "partner_id": "INTEGER DEFAULT 0",
    "relationship_since": "INTEGER DEFAULT 0",
    "photo1": "TEXT",
    "photo2": "TEXT",
    "photo3": "TEXT",
}
for col, decl in migrations.items():
    if col not in existing_cols:
        db.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
db.commit()


def register_user(user):
    db.execute(
        """
        INSERT INTO users (user_id, username, first_name)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            username = excluded.username,
            first_name = excluded.first_name
        """,
        (user.id, user.username, user.first_name),
    )
    db.commit()


def get_user(user):
    register_user(user)
    return db.execute(
        "SELECT * FROM users WHERE user_id = ?", (user.id,)
    ).fetchone()


def get_user_by_id(user_id):
    return db.execute(
        "SELECT * FROM users WHERE user_id = ?", (user_id,)
    ).fetchone()


def display_name(row_or_user):
    if isinstance(row_or_user, sqlite3.Row):
        uname = row_or_user["username"]
        fname = row_or_user["first_name"]
    else:
        uname = row_or_user.username
        fname = row_or_user.first_name
    return f"@{uname}" if uname else (fname or "тун")


def is_admin(user_id: int) -> bool:
    return user_id == OWNER_ID


# ==========================================
# HELPERS — время
# ==========================================

DURATION_RE = re.compile(r"^(\d+)([мчдmhd])$", re.IGNORECASE)
DURATION_MULT = {"м": 60, "m": 60, "ч": 3600, "h": 3600, "д": 86400, "d": 86400}


def parse_duration(text: str):
    m = DURATION_RE.match(text.strip())
    if not m:
        return None
    return int(m.group(1)) * DURATION_MULT[m.group(2).lower()]


def fmt_duration(seconds: int) -> str:
    if seconds <= 0:
        return "0м"
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    parts = []
    if days:
        parts.append(f"{days}д")
    if hours:
        parts.append(f"{hours}ч")
    if minutes and not days:
        parts.append(f"{minutes}м")
    return " ".join(parts) or "0м"


def fmt_relationship(seconds: int) -> str:
    if seconds <= 0:
        return "0ч"

    MONTH = 30 * 86400
    DAY = 86400
    HOUR = 3600

    months = seconds // MONTH
    rem = seconds % MONTH
    days = rem // DAY
    rem %= DAY
    hours = rem // HOUR

    if months:
        tail = []
        if days:
            tail.append(f"{days}дн")
        if hours:
            tail.append(f"{hours}ч")
        return f"{months} мес, " + " ".join(tail) if tail else f"{months} мес"

    parts = []
    if days:
        parts.append(f"{days}дн")
    if hours:
        parts.append(f"{hours}ч")
    return " ".join(parts) or "0ч"


# ==========================================
# RP ACTIONS
# ==========================================

RP_ACTIONS = {
    "поцеловать": "поцеловал(а)",
    "обнять": "обнял(а)",
    "чмокнуть": "чмокнул(а)",
    "ударить": "ударил(а)",
    "убить": "убил(а)",
    "заняться сексом": "занялся(ась) сексом с",
    "погладить": "погладил(а)",
    "лизнуть": "лизнул(а)",
    "укусить": "укусил(а)",
    "шлёпнуть": "шлёпнул(а)",
    "приобнять": "приобнял(а)",
    "пнуть": "пнул(а)",
    "пощекотать": "пощекотал(а)",
    "помахать": "помахал(а) рукой",
}


async def rp_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, action: str):
    msg = update.effective_message
    user = update.effective_user
    register_user(user)

    target_row = None

    # reply
    if msg.reply_to_message and msg.reply_to_message.from_user:
        tu = msg.reply_to_message.from_user
        if not tu.is_bot and tu.id != user.id:
            target_row = get_user(tu)
    else:
        text = (msg.text or "").strip()
        parts = text.split(maxsplit=1)
        if len(parts) >= 2 and parts[1].strip().startswith("@"):
            username = parts[1].strip().lstrip("@").split()[0].lower()
            row = db.execute(
                "SELECT * FROM users WHERE LOWER(username) = ?", (username,)
            ).fetchone()
            if row and row["user_id"] != user.id:
                target_row = row

    if not target_row:
        await msg.reply_text(
            "❌ Ответь на сообщение участника или укажи @username.\n"
            f"Пример: {action} @username"
        )
        return

    await msg.reply_text(
        f"{display_name(user)} {RP_ACTIONS[action]} {display_name(target_row)}"
    )


# ==========================================
# START
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)

    args = context.args or []
    if args and args[0].lower() in ("edit", "edit_profile", "профиль"):
        await update.effective_message.reply_text(
            "✏️ Редактирование профиля\n\n"
            "Выбери, что хочешь изменить.\n"
            "Для фото — просто отправь изображение следующим сообщением "
            "(можно до 3 штук, старые заменяются).",
            reply_markup=edit_menu_kb(),
        )
        return

    await update.effective_message.reply_text(
        f"🌼 Привет, {user.first_name}!\n\n"
        "Я Дэнди, рад видеть тебя в Gardenview Roleplay!\n\n"
        "📜 правила — правила\n"
        "🎞️ ферма / фарм — кассеты\n"
        "👤 мой профиль — свой профиль\n"
        "👤 профиль — чужой профиль (ответом)\n"
        "👤 профиль @username — чужой профиль по юзу\n"
        "✏️ редактировать профиль — изменить профиль (ЛС)\n"
        "💐 отношения — предложить (ответом)\n"
        "💔 развод — завершить отношения\n"
        "⭐ +реп — репутация (ответом)\n\n"
        "Удачного пребывания в Gardenview!"
    )


# ==========================================
# WELCOME / RULES
# ==========================================

async def welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for member in update.message.new_chat_members:
        if member.is_bot:
            continue
        register_user(member)
        await update.message.reply_text(
            f"🌼 Новый посетитель Gardenview!\n\n"
            f"Привет, {member.first_name}!\n"
            "Я Дэнди, добро пожаловать в мой сад!\n\n"
            "Осматривайся, знакомься с тунами "
            "и не забудь ознакомиться с правилами.\n\n"
            "📜 правила"
        )


async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = db.execute(
        "SELECT value FROM settings WHERE name = 'rules'"
    ).fetchone()

    if result is None:
        await update.effective_message.reply_text(
            "📜 Правила Gardenview пока не установлены."
        )
        return

    await update.effective_message.reply_text(
        f"🌼 GARDENVIEW ROLEPLAY\n📜 Правила\n\n{result['value']}"
    )


async def setrules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return

    if update.effective_chat.type != "private":
        await update.effective_message.reply_text(
            "❌ Настраивать правила можно только в личных сообщениях с ботом."
        )
        return

    message = update.effective_message.text or ""
    parts = message.split(maxsplit=1)

    if len(parts) < 2 or not parts[1].strip():
        await update.effective_message.reply_text(
            "Использование:\n\nsetrules Текст правил"
        )
        return

    db.execute(
        """
        INSERT INTO settings (name, value)
        VALUES ('rules', ?)
        ON CONFLICT(name) DO UPDATE SET value = excluded.value
        """,
        (parts[1].strip(),),
    )
    db.commit()

    await update.effective_message.reply_text(
        "🌼 Дэнди успешно обновил правила Gardenview!"
    )


# ==========================================
# TAPES
# ==========================================

async def tapes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    data = get_user(user)

    now = int(time.time())
    remaining = COOLDOWN - (now - (data["last_tapes"] or 0))

    if remaining > 0:
        hours = remaining // 3600
        minutes = (remaining % 3600) // 60
        seconds = remaining % 60
        await update.effective_message.reply_text(
            "🎞️ Ты уже забирал кассеты!\n\n"
            f"⏳ Следующая награда через:\n"
            f"{hours} ч. {minutes} мин. {seconds} сек."
        )
        return

    reward = random.randint(30, 45)

    db.execute(
        """
        UPDATE users
        SET tapes = tapes + ?, last_tapes = ?
        WHERE user_id = ?
        """,
        (reward, now, user.id),
    )
    db.commit()

    await update.effective_message.reply_text(
        "📼 Дэнди приготовил для тебя награду!\n\n"
        f"🎞️ Получено кассет: +{reward}\n\n"
        "Возвращайся через 2 часа!"
    )


# ==========================================
# PROFILE
# ==========================================

def build_profile_text(row: sqlite3.Row) -> str:
    uname = display_name(row)
    nickname = row["nickname"]
    pronouns = row["pronouns"]
    bio = row["bio"]

    lines = ["🌼 GARDENVIEW | Личный кабинет", ""]

    if nickname:
        lines.append(f"👤 {nickname} ({uname})")
    else:
        lines.append(f"👤 {uname}")

    if pronouns:
        lines.append(f"🏳️ Местоимения: {pronouns}")

    if bio:
        lines.append(f"📝 {bio}")

    lines.append("")
    lines.append(f"🎞️ Кассеты: {row['tapes']}")
    lines.append(f"⭐ Репутация: {row['reputation']}/{REP_MAX}")
    lines.append(f"⚠️ Варны: {row['warns']}/3")
    lines.append(f"📺 Роль: {row['role']}")

    if row["partner_id"]:
        partner = get_user_by_id(row["partner_id"])
        if partner:
            since = row["relationship_since"] or 0
            delta = max(0, int(time.time()) - since) if since else 0
            timer = fmt_relationship(delta) if since else "0ч"
            lines.append(
                f"💐 в отношениях с {display_name(partner)} уже {timer}"
            )

    return "\n".join(lines)


def profile_keyboard(row: sqlite3.Row, requester_id: int, in_group: bool):
    if row["user_id"] != requester_id:
        return None

    if in_group:
        bot_username = get_bot_username()
        if bot_username:
            url = f"https://t.me/{bot_username}?start=edit"
            return InlineKeyboardMarkup(
                [[InlineKeyboardButton("✏️ Редактировать профиль", url=url)]]
            )
        return None

    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("✏️ Редактировать профиль", callback_data="edit_menu")]]
    )


async def send_profile(update: Update, target_row: sqlite3.Row):
    text = build_profile_text(target_row)
    in_group = update.effective_chat.type != "private"
    kb = profile_keyboard(target_row, update.effective_user.id, in_group)

    photos = [
        p for p in (target_row["photo1"], target_row["photo2"], target_row["photo3"]) if p
    ]

    if photos:
        try:
            await update.effective_message.reply_photo(
                photo=photos[0], caption=text, reply_markup=kb
            )
            for extra in photos[1:]:
                await update.effective_message.reply_photo(photo=extra)
            return
        except Exception as e:
            logger.warning(f"Не удалось отправить фото профиля: {e}")

    await update.effective_message.reply_text(text, reply_markup=kb)


async def my_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    data = get_user(user)
    await send_profile(update, data)


async def profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    register_user(user)

    text = (msg.text or "").strip()

    parts = text.split(maxsplit=1)
    if len(parts) >= 2 and parts[1].strip().startswith("@"):
        username = parts[1].strip().lstrip("@").lower()
        target = db.execute(
            "SELECT * FROM users WHERE LOWER(username) = ?",
            (username,),
        ).fetchone()
        if target is None:
            await msg.reply_text("❌ Пользователь не найден.")
            return
        await send_profile(update, target)
        return

    if msg.reply_to_message and msg.reply_to_message.from_user:
        target_user = msg.reply_to_message.from_user
        if target_user.is_bot:
            await msg.reply_text("❌ Нельзя смотреть профиль бота.")
            return
        if target_user.id == user.id:
            await send_profile(update, get_user(user))
            return
        await send_profile(update, get_user(target_user))
        return

    await msg.reply_text(
        "👤 Использование:\n"
        "• «мой профиль» — свой профиль\n"
        "• «профиль» ответом на сообщение — чужой профиль\n"
        "• «профиль @username» — чужой профиль по юзу"
    )


# ==========================================
# SET ROLE
# ==========================================

async def setrole(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    msg = update.effective_message
    text = (msg.text or msg.caption or "").strip()
    lower = text.lower()

    if msg.reply_to_message and msg.reply_to_message.from_user:
        target_user = msg.reply_to_message.from_user
        if target_user.is_bot:
            return

        parts = text.split(maxsplit=1)
        if len(parts) < 2 or not parts[1].strip():
            await msg.reply_text(
                "Использование (ответом):\nРоль РОЛЬ\n\n"
                "Использование (по юзу):\nроль @username РОЛЬ"
            )
            return

        role = parts[1].strip()
        register_user(target_user)
        db.execute(
            "UPDATE users SET role = ? WHERE user_id = ?",
            (role, target_user.id),
        )
        db.commit()

        await msg.reply_text(
            f"📺 Роль пользователя {display_name(target_user)} изменена!\n\n"
            f"Новая роль: {role}"
        )
        return

    if lower.startswith("/setrole"):
        args = text.split()[1:]
        if len(args) >= 2:
            username = args[0].lstrip("@").lower()
            role = " ".join(args[1:])
            target = db.execute(
                "SELECT user_id FROM users WHERE LOWER(username) = ?",
                (username,),
            ).fetchone()
            if target is None:
                await msg.reply_text(
                    "❌ Пользователь не найден.\n\n"
                    "Пусть он сначала напишет боту start "
                    "или отправит сообщение в группе."
                )
                return
            db.execute(
                "UPDATE users SET role = ? WHERE user_id = ?",
                (role, target["user_id"]),
            )
            db.commit()
            await msg.reply_text(
                f"📺 Роль пользователя @{username} изменена!\n\n"
                f"Новая роль: {role}"
            )
            return

    await msg.reply_text(
        "Использование:\n"
        "• Ответом на сообщение: Роль РОЛЬ\n"
        "• По юзу: /setrole @username РОЛЬ"
    )


# ==========================================
# REPUTATION
# ==========================================

async def reputation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    sender = update.effective_user
    register_user(sender)

    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text(
            "⭐ Чтобы повысить репутацию, ответь командой «+реп» на сообщение другого участника."
        )
        return

    target_user = msg.reply_to_message.from_user
    if target_user.is_bot:
        return
    if target_user.id == sender.id:
        await msg.reply_text("❌ Нельзя повышать репутацию самому себе.")
        return

    target_row = get_user(target_user)
    sender_row = get_user(sender)

    now = int(time.time())
    remaining = REP_COOLDOWN - (now - (sender_row["last_rep"] or 0))
    if remaining > 0:
        await msg.reply_text(
            f"⏳ Ты уже повышал репутацию недавно!\n"
            f"Следующий +реп через {fmt_duration(remaining)}."
        )
        return

    new_rep = min(REP_MAX, (target_row["reputation"] or 0) + 1)
    db.execute(
        "UPDATE users SET reputation = ? WHERE user_id = ?",
        (new_rep, target_user.id),
    )
    db.execute(
        "UPDATE users SET last_rep = ? WHERE user_id = ?",
        (now, sender.id),
    )
    db.commit()

    await msg.reply_text(
        f"⭐ {display_name(target_user)} получил +1 репутацию!\n"
        f"Теперь у него {new_rep}/{REP_MAX} 🌟"
    )


# ==========================================
# RELATIONSHIPS
# ==========================================

async def relationships(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    sender = update.effective_user
    sender_row = get_user(sender)

    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text(
            "💐 Чтобы предложить отношения, ответь командой «отношения» "
            "на сообщение другого участника."
        )
        return

    target_user = msg.reply_to_message.from_user
    if target_user.is_bot:
        return
    if target_user.id == sender.id:
        await msg.reply_text("❌ Нельзя предложить отношения самому себе.")
        return

    target_row = get_user(target_user)

    if sender_row["partner_id"]:
        await msg.reply_text("❌ Ты уже в отношениях. Сначала нужно их завершить.")
        return
    if target_row["partner_id"]:
        await msg.reply_text(f"❌ {display_name(target_user)} уже в отношениях.")
        return

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "✅ Да",
                    callback_data=f"rel_yes:{sender.id}:{target_user.id}",
                ),
                InlineKeyboardButton(
                    "❌ Нет",
                    callback_data=f"rel_no:{sender.id}:{target_user.id}",
                ),
            ]
        ]
    )

    await msg.reply_text(
        f"💐 {display_name(sender)} предлагает отношения {display_name(target_user)}!\n\n"
        f"{display_name(target_user)}, ты согласен(на)?",
        reply_markup=kb,
    )


async def relationship_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""

    try:
        parts = data.split(":")
        if len(parts) != 3:
            await q.answer("Некорректные данные.", show_alert=True)
            return
        kind, pid_raw, tid_raw = parts
        pid, tid = int(pid_raw), int(tid_raw)
    except (ValueError, IndexError):
        await q.answer("Некорректные данные.", show_alert=True)
        return

    if q.from_user.id != tid:
        await q.answer("Это предложение не для тебя.", show_alert=True)
        return

    proposer = get_user_by_id(pid)
    target = get_user_by_id(tid)
    if not proposer or not target:
        await q.answer("Пользователь не найден.", show_alert=True)
        return

    if kind == "rel_yes":
        if proposer["partner_id"] or target["partner_id"]:
            await q.edit_message_text("❌ Кто-то из вас уже в отношениях.")
            await q.answer()
            return

        now = int(time.time())
        db.execute(
            "UPDATE users SET partner_id = ?, relationship_since = ? WHERE user_id = ?",
            (tid, now, pid),
        )
        db.execute(
            "UPDATE users SET partner_id = ?, relationship_since = ? WHERE user_id = ?",
            (pid, now, tid),
        )
        db.commit()

        await q.edit_message_text(
            f"💐 {display_name(proposer)} и {display_name(target)} теперь в отношениях! 🎉"
        )
        await q.answer("Отношения приняты!")

    elif kind == "rel_no":
        await q.edit_message_text("💔 Предложение отношений отклонено.")
        await q.answer("Отклонено.")


async def breakup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    user_row = get_user(user)

    if not user_row["partner_id"]:
        await msg.reply_text("💔 Ты не в отношениях.")
        return

    partner = get_user_by_id(user_row["partner_id"])
    if not partner:
        db.execute(
            "UPDATE users SET partner_id = 0, relationship_since = 0 WHERE user_id = ?",
            (user.id,),
        )
        db.commit()
        await msg.reply_text("💔 Отношения завершены.")
        return

    since = user_row["relationship_since"] or 0
    delta = max(0, int(time.time()) - since) if since else 0
    timer = fmt_relationship(delta) if since else "0ч"

    db.execute(
        "UPDATE users SET partner_id = 0, relationship_since = 0 WHERE user_id = ?",
        (user.id,),
    )
    db.execute(
        "UPDATE users SET partner_id = 0, relationship_since = 0 WHERE user_id = ?",
        (partner["user_id"],),
    )
    db.commit()

    await msg.reply_text(
        f"💔 {display_name(user)} и {display_name(partner)} расстались.\n"
        f"💐 Отношения длились: {timer}"
    )


# ==========================================
# EDIT PROFILE
# ==========================================

EDIT_FIELDS = {
    "nickname": "прозвище",
    "pronouns": "местоимения",
    "bio": "описание",
}

BOT_USERNAME_CACHE: dict[str, str | None] = {"username": None}


def get_bot_username():
    return BOT_USERNAME_CACHE["username"]


async def cache_bot_username(app):
    me = await app.bot.get_me()
    BOT_USERNAME_CACHE["username"] = me.username
    logger.info(f"Bot username cached: @{me.username}")


def edit_menu_kb():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🏷️ Прозвище", callback_data="edit:nickname")],
            [InlineKeyboardButton("🏳️ Местоимения", callback_data="edit:pronouns")],
            [InlineKeyboardButton("📝 Описание", callback_data="edit:bio")],
            [InlineKeyboardButton("🖼️ Добавить фото (до 3)", callback_data="edit:photo")],
            [InlineKeyboardButton("🗑️ Удалить фото", callback_data="edit:delfoto")],
            [InlineKeyboardButton("❌ Закрыть", callback_data="edit:close")],
        ]
    )


async def edit_profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    register_user(user)

    msg = update.effective_message

    if update.effective_chat.type != "private":
        bot_username = get_bot_username()
        if bot_username:
            url = f"https://t.me/{bot_username}?start=edit"
            kb = InlineKeyboardMarkup(
                [[InlineKeyboardButton("✏️ Перейти в ЛС", url=url)]]
            )
            await msg.reply_text(
                "✏️ Начни редактировать профиль в личных сообщениях!",
                reply_markup=kb,
            )
        else:
            await msg.reply_text(
                "✏️ Начни редактировать профиль в личных сообщениях с ботом!"
            )
        return

    await msg.reply_text(
        "✏️ Редактирование профиля\n\n"
        "Выбери, что хочешь изменить.\n"
        "Для фото — просто отправь изображение следующим сообщением "
        "(можно до 3 штук, старые заменяются).",
        reply_markup=edit_menu_kb(),
    )


async def edit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""

    # Кнопка под профилем в ЛС
    if data == "edit_menu":
        await q.message.reply_text(
            "✏️ Редактирование профиля\n\n"
            "Выбери, что хочешь изменить.\n"
            "Для фото — просто отправь изображение следующим сообщением.",
            reply_markup=edit_menu_kb(),
        )
        await q.answer()
        return

    if not data.startswith("edit:"):
        await q.answer()
        return

    # Редактирование только в ЛС
    if q.message.chat.type != "private":
        bot_username = get_bot_username()
        if bot_username:
            url = f"https://t.me/{bot_username}?start=edit"
            await q.answer(
                "Начни редактировать профиль в личных сообщениях!",
                show_alert=True,
            )
            try:
                kb = InlineKeyboardMarkup(
                    [[InlineKeyboardButton("✏️ Перейти в ЛС", url=url)]]
                )
                await q.message.reply_text(
                    "✏️ Начни редактировать профиль в личных сообщениях!",
                    reply_markup=kb,
                )
            except Exception:
                pass
        else:
            await q.answer(
                "Начни редактировать профиль в личных сообщениях!",
                show_alert=True,
            )
        return

    action = data.split(":", 1)[1]

    # Удаление фото
    if action == "delfoto":
        row = get_user_by_id(q.from_user.id)
        if not row:
            await q.answer("Профиль не найден.", show_alert=True)
            return
        slots = []
        for i, col in enumerate(("photo1", "photo2", "photo3"), 1):
            if row[col]:
                slots.append(i)
        if not slots:
            await q.answer("У тебя нет фото в профиле.", show_alert=True)
            return
        buttons = [
            [InlineKeyboardButton(f"Удалить фото {i}", callback_data=f"edit:delfoto:{i}")]
            for i in slots
        ]
        buttons.append([InlineKeyboardButton("↩️ Назад", callback_data="edit_menu")])
        await q.message.reply_text(
            "🗑️ Выбери, какое фото удалить:",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        await q.answer()
        return

    if action.startswith("delfoto:"):
        try:
            slot = int(action.split(":", 1)[1])
        except ValueError:
            await q.answer("Ошибка.", show_alert=True)
            return
        if slot not in (1, 2, 3):
            await q.answer("Ошибка.", show_alert=True)
            return
        col = f"photo{slot}"
        db.execute(
            f"UPDATE users SET {col} = NULL WHERE user_id = ?",
            (q.from_user.id,),
        )
        db.commit()
        await q.answer("Фото удалено!")
        try:
            await q.message.edit_text(f"✅ Фото {slot} удалено из профиля.")
        except Exception:
            pass
        return

    if action == "close":
        try:
            await q.message.delete()
        except Exception:
            pass
        await q.answer()
        return

    if action == "photo":
        context.user_data["awaiting_photo"] = True
        context.user_data["editing_field"] = None
        await q.answer()
        await q.message.reply_text(
            "🖼️ Отправь изображение (до 3 штук). "
            "Старые фото будут заменены по порядку."
        )
        return

    if action in EDIT_FIELDS:
        context.user_data["editing_field"] = action
        context.user_data["awaiting_photo"] = False
        await q.answer()
        await q.message.reply_text(
            f"✏️ Отправь новое значение для поля «{EDIT_FIELDS[action]}».\n"
            "Чтобы очистить — отправь «-»."
        )
        return

    await q.answer()


async def edit_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    field = context.user_data.get("editing_field")
    if not field:
        return False

    if update.effective_chat.type != "private":
        context.user_data["editing_field"] = None
        return False

    text = (update.effective_message.text or "").strip()
    if not text:
        return False

    value = None if text == "-" else text[:200]

    db.execute(
        f"UPDATE users SET {field} = ? WHERE user_id = ?",
        (value, update.effective_user.id),
    )
    db.commit()

    context.user_data["editing_field"] = None
    label = EDIT_FIELDS.get(field, field)

    await update.effective_message.reply_text(
        f"✅ Поле «{label}» обновлено!\n\nПосмотреть профиль: мой профиль"
    )
    return True


async def edit_photo_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("awaiting_photo"):
        return

    if update.effective_chat.type != "private":
        context.user_data["awaiting_photo"] = False
        return

    msg = update.effective_message
    if not msg.photo:
        return

    file_id = msg.photo[-1].file_id

    row = get_user_by_id(update.effective_user.id)
    if row is None:
        register_user(update.effective_user)
        row = get_user_by_id(update.effective_user.id)

    photos = [p for p in (row["photo1"], row["photo2"], row["photo3"]) if p]
    if len(photos) >= 3:
        photos = photos[1:]

    photos.append(file_id)
    while len(photos) < 3:
        photos.append(None)

    db.execute(
        "UPDATE users SET photo1 = ?, photo2 = ?, photo3 = ? WHERE user_id = ?",
        (photos[0], photos[1], photos[2], update.effective_user.id),
    )
    db.commit()

    context.user_data["awaiting_photo"] = False
    await msg.reply_text("✅ Фото добавлено в профиль!")
    await msg.reply_text("Посмотреть профиль: мой профиль")


# ==========================================
# PUNISHMENTS
# ==========================================

PUNISHMENT_KEYWORDS = {"бан", "мут", "кик", "варн"}
PUNISHMENT_MAP = {"бан": "ban", "мут": "mute", "кик": "kick", "варн": "warn"}


async def punishment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    sender = update.effective_user

    if not is_admin(sender.id):
        return

    text = (msg.text or msg.caption or "").strip()
    if not text:
        return

    first = text.split()[0].lower()
    if first not in PUNISHMENT_KEYWORDS:
        return

    if not msg.reply_to_message or not msg.reply_to_message.from_user:
        await msg.reply_text(
            "❌ Наказание нужно выдавать ответом на сообщение участника.\n\n"
            "Формат: бан/мут/кик/варн 3м/ч/д [причина]"
        )
        return

    target_user = msg.reply_to_message.from_user
    if target_user.is_bot:
        return

    register_user(target_user)
    target_row = get_user(target_user)

    parts = text.split(maxsplit=2)
    action_word = parts[0].lower()
    action = PUNISHMENT_MAP[action_word]

    duration = 0
    reason = None

    if action != "kick":
        if len(parts) < 2:
            await msg.reply_text(
                f"❌ Укажи срок: {action_word} 3м/ч/д [причина]"
            )
            return
        duration = parse_duration(parts[1])
        if duration is None:
            await msg.reply_text(
                "❌ Неверный формат срока. Пример: 3м, 2ч, 1д"
            )
            return
        if len(parts) >= 3 and parts[2].strip():
            reason = parts[2].strip()
    else:
        if len(parts) >= 2 and parts[1].strip():
            reason = " ".join(parts[1:]).strip()

    now = int(time.time())
    expires_at = now + duration if duration else 0

    if action == "warn":
        new_warns = (target_row["warns"] or 0) + 1
        if new_warns >= 3:
            new_warns = 0
            new_rep = max(0, (target_row["reputation"] or 0) - 25)
            db.execute(
                "UPDATE users SET warns = ?, reputation = ? WHERE user_id = ?",
                (new_warns, new_rep, target_user.id),
            )
            db.commit()
            await msg.reply_text(
                f"⚠️ {display_name(target_user)} получил 3-й варн!\n"
                f"⭐ Репутация снижена на 25 (теперь {new_rep}/{REP_MAX})."
            )
        else:
            db.execute(
                "UPDATE users SET warns = ? WHERE user_id = ?",
                (new_warns, target_user.id),
            )
            db.commit()
            await msg.reply_text(
                f"⚠️ {display_name(target_user)} получил варн ({new_warns}/3)."
            )

        db.execute(
            """
            INSERT INTO punishments (user_id, admin_id, type, duration, reason, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (target_user.id, sender.id, action, duration, reason, now, expires_at),
        )
        db.commit()
        return

    db.execute(
        """
        INSERT INTO punishments (user_id, admin_id, type, duration, reason, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (target_user.id, sender.id, action, duration, reason, now, expires_at),
    )
    db.commit()

    label = {"ban": "🔨 Бан", "mute": "🔇 Мут", "kick": "👢 Кик"}[action]
    reason_text = f"\n📝 Причина: {reason}" if reason else ""
    duration_text = f"\n⏳ Срок: {fmt_duration(duration)}" if duration else ""

    try:
        if action == "kick":
            await update.effective_chat.ban_member(target_user.id)
            await update.effective_chat.unban_member(target_user.id)
        elif action == "ban":
            await update.effective_chat.ban_member(target_user.id)
        elif action == "mute":
            await update.effective_chat.restrict_member(
                target_user.id,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=expires_at,
            )
    except Exception as e:
        logger.warning(f"Не удалось применить наказание: {e}")
        await msg.reply_text(
            "⚠️ Не удалось применить наказание (нет прав у бота?). Запись сохранена."
        )
        return

    await msg.reply_text(
        f"{label} для {display_name(target_user)}{duration_text}{reason_text}"
    )


# ==========================================
# GIVEAWAY
# ==========================================

BUTTON_COLORS = ["⚪", "🟢", "🔴", "🔵", "🟡", "🟣", "🟠"]


def gw_get(gw_id):
    return db.execute("SELECT * FROM giveaways WHERE id = ?", (gw_id,)).fetchone()


def gw_draft_text(draft):
    lines = ["🎉 Настройка розыгрыша", ""]
    lines.append(f"📌 Название: {draft.get('title') or '—'}")
    lines.append(f"📝 Описание: {draft.get('description') or '—'}")
    lines.append(f"🖼️ Баннер: {'есть' if draft.get('banner_file_id') else '—'}")
    lines.append(
        f"🔘 Кнопка: {draft.get('button_color', '⚪')} {draft.get('button_text', 'УЧАСТВУЮ')}"
    )

    et = draft.get("end_type")
    if et == "time":
        lines.append(f"⏰ Итоги: по времени ({fmt_duration(draft.get('end_time', 0))})")
    elif et == "count":
        lines.append(f"👥 Итоги: по количеству ({draft.get('end_count', 0)} участников)")
    else:
        lines.append("⏰ Итоги: —")

    if draft.get("entry_type") == "ticket":
        lines.append(
            f"🎟️ Участие: по билетам (цена {draft.get('ticket_price', 0)}, "
            f"макс {draft.get('ticket_max', 0)} на человека)"
        )
    else:
        lines.append("🆓 Участие: просто кнопка")

    return "\n".join(lines)


async def gw_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда «розыгрыш» — только OWNER_ID, только в ЛС."""
    user = update.effective_user
    if not is_admin(user.id):
        return
    if update.effective_chat.type != "private":
        await update.effective_message.reply_text(
            "❌ Создавать розыгрыш можно только в личных сообщениях с ботом."
        )
        return

    context.user_data["gw_draft"] = {
        "creator_id": user.id,
        "button_text": "УЧАСТВУЮ",
        "button_color": "⚪",
    }
    context.user_data["gw_state"] = "title"

    await update.effective_message.reply_text(
        "🎉 Создание розыгрыша\n\n"
        "Шаг 1/6 — отправь НАЗВАНИЕ розыгрыша.\n\n"
        "В любой момент: /cancel — отменить."
    )


async def gw_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if context.user_data.get("gw_state") or context.user_data.get("gw_draft"):
        context.user_data.pop("gw_state", None)
        context.user_data.pop("gw_draft", None)
        await update.effective_message.reply_text("❌ Создание розыгрыша отменено.")
    else:
        await update.effective_message.reply_text("Нечего отменять.")


async def gw_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Обрабатывает текстовый ввод при создании розыгрыша. Возвращает True, если обработано."""
    state = context.user_data.get("gw_state")
    if not state:
        return False

    if update.effective_chat.type != "private":
        return False
    if not is_admin(update.effective_user.id):
        return False

    msg = update.effective_message
    text = (msg.text or "").strip()
    if not text:
        return False

    draft = context.user_data.get("gw_draft")
    if not draft:
        context.user_data.pop("gw_state", None)
        return False

    if state == "title":
        draft["title"] = text[:100]
        context.user_data["gw_state"] = "description"
        await msg.reply_text(
            "✅ Название сохранено.\n\n"
            "Шаг 2/6 — отправь ОПИСАНИЕ розыгрыша."
        )
        return True

    if state == "description":
        draft["description"] = text[:1500]
        context.user_data["gw_state"] = "banner"
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("⏭️ Пропустить", callback_data="gw:skip_banner")]]
        )
        await msg.reply_text(
            "✅ Описание сохранено.\n\n"
            "Шаг 3/6 — отправь БАННЕР (фото) или пропусти.",
            reply_markup=kb,
        )
        return True

    if state == "end_time":
        seconds = parse_duration(text)
        if seconds is None:
            await msg.reply_text("❌ Формат: 30м, 2ч, 1д. Попробуй снова.")
            return True
        draft["end_type"] = "time"
        draft["end_time"] = seconds
        context.user_data["gw_state"] = "entry_type"
        await gw_ask_entry_type(msg)
        return True

    if state == "end_count":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ Отправь число больше 0.")
            return True
        draft["end_type"] = "count"
        draft["end_count"] = int(text)
        context.user_data["gw_state"] = "entry_type"
        await gw_ask_entry_type(msg)
        return True

    if state == "ticket_price":
        if not text.isdigit() or int(text) < 1:
            await msg.reply_text("❌ Отправь цену числом больше 0.")
            return True
        draft["entry_type"] = "ticket"
        draft["ticket_price"] = int(text)
        context.user_data["gw_state"] = "ticket_max"
        await msg.reply_text(
            "🎟️ Шаг 5/6 — макс. билетов на человека.\n"
            "Отправь число (0 = без ограничения)."
        )
        return True

    if state == "ticket_max":
        if not text.isdigit():
            await msg.reply_text("❌ Отправь число (0 = без ограничения).")
            return True
        draft["ticket_max"] = int(text)
        context.user_data["gw_state"] = "button_text"
        await msg.reply_text(
            "🔘 Шаг 6/6 — настрой кнопку.\n\n"
            "Отправь НАДПИСЬ кнопки (например «УЧАСТВУЮ»).\n"
            "Или /skip — оставить стандартную."
        )
        return True

    if state == "button_text":
        draft["button_text"] = text[:32]
        context.user_data["gw_state"] = "button_color"
        await gw_ask_button_color(msg)
        return True

    if state == "publish":
        target = text.lstrip("@")
        try:
            if target.lstrip("-").isdigit():
                chat = await context.bot.get_chat(int(target))
            else:
                chat = await context.bot.get_chat(f"@{target}")
        except Exception as e:
            await msg.reply_text(
                f"❌ Не удалось найти чат: {e}\n"
                "Убедись, что бот в чате и это @username или ID."
            )
            return True

        await gw_publish(context, msg, chat.id)
        return True

    return False


async def gw_ask_entry_type(msg):
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🆓 Просто кнопка (1 шанс)", callback_data="gw:entry_free")],
            [InlineKeyboardButton("🎟️ По билетам", callback_data="gw:entry_ticket")],
        ]
    )
    await msg.reply_text(
        "🎟️ Условия участия:\n\n"
        "• Просто кнопка — каждый участник = 1 шанс.\n"
        "• По билетам — участник покупает билеты за кассеты, "
        "каждый билет = 1 шанс.",
        reply_markup=kb,
    )


async def gw_ask_button_color(msg):
    rows = []
    row = []
    for c in BUTTON_COLORS:
        row.append(InlineKeyboardButton(c, callback_data=f"gw:btncolor:{c}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    await msg.reply_text(
        "🎨 Выбери цвет-эмодзи для кнопки:",
        reply_markup=InlineKeyboardMarkup(rows),
    )


async def gw_ask_end_type(msg):
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("⏰ По времени", callback_data="gw:end_time")],
            [InlineKeyboardButton("👥 По кол-ву участников", callback_data="gw:end_count")],
        ]
    )
    await msg.reply_text("⏰ Условия итогов:", reply_markup=kb)


async def gw_finish_setup(msg, context):
    draft = context.user_data.get("gw_draft")
    context.user_data["gw_state"] = "publish"
    await msg.reply_text(
        gw_draft_text(draft)
        + "\n\n📤 Отправь @username или ID чата, куда опубликовать розыгрыш.\n"
        "Бот должен быть в этом чате."
    )


async def gw_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""

    if not is_admin(q.from_user.id):
        await q.answer()
        return

    if q.message.chat.type != "private":
        await q.answer("Только в ЛС.", show_alert=True)
        return

    draft = context.user_data.get("gw_draft")
    state = context.user_data.get("gw_state")

    if data == "gw:skip_banner":
        if not draft:
            await q.answer()
            return
        draft["banner_file_id"] = None
        await q.answer("Пропущено")
        await gw_ask_end_type(q.message)
        context.user_data["gw_state"] = "end_type"
        return

    if data == "gw:end_time":
        context.user_data["gw_state"] = "end_time"
        await q.answer()
        await q.message.reply_text(
            "⏰ Через сколько завершить? Формат: 30м, 2ч, 1д."
        )
        return

    if data == "gw:end_count":
        context.user_data["gw_state"] = "end_count"
        await q.answer()
        await q.message.reply_text(
            "👥 Сколько участников должно быть для итогов?"
        )
        return

    if data == "gw:entry_free":
        draft["entry_type"] = "free"
        draft["ticket_price"] = 0
        draft["ticket_max"] = 0
        context.user_data["gw_state"] = "button_text"
        await q.answer()
        await q.message.reply_text(
            "🔘 Настройка кнопки.\n\n"
            "Отправь НАДПИСЬ кнопки (например «УЧАСТВУЮ»)."
        )
        return

    if data == "gw:entry_ticket":
        context.user_data["gw_state"] = "ticket_price"
        await q.answer()
        await q.message.reply_text(
            "🎟️ Цена билета (в кассетах):"
        )
        return

    if data.startswith("gw:btncolor:"):
        color = data.split(":", 2)[2]
        if color in BUTTON_COLORS and draft:
            draft["button_color"] = color
        await q.answer(f"Цвет: {color}")
        await gw_finish_setup(q.message, context)
        return

    await q.answer()


async def gw_photo_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Фото как баннер розыгрыша."""
    if context.user_data.get("gw_state") != "banner":
        return
    if update.effective_chat.type != "private":
        return
    if not is_admin(update.effective_user.id):
        return

    msg = update.effective_message
    if not msg.photo:
        return

    draft = context.user_data.get("gw_draft")
    if not draft:
        return

    draft["banner_file_id"] = msg.photo[-1].file_id
    context.user_data["gw_state"] = "end_type"
    await msg.reply_text("✅ Баннер сохранён.")
    await gw_ask_end_type(msg)


async def gw_publish(context: ContextTypes.DEFAULT_TYPE, msg, chat_id: int):
    draft = context.user_data.get("gw_draft")
    if not draft:
        return

    title = draft.get("title", "Розыгрыш")
    description = draft.get("description", "")
    banner = draft.get("banner_file_id")
    btn_text = f"{draft.get('button_color', '⚪')} {draft.get('button_text', 'УЧАСТВУЮ')}".strip()
    end_type = draft.get("end_type")
    end_time = draft.get("end_time", 0)
    end_count = draft.get("end_count", 0)
    entry_type = draft.get("entry_type", "free")
    ticket_price = draft.get("ticket_price", 0)
    ticket_max = draft.get("ticket_max", 0)

    now = int(time.time())
    end_ts = now + end_time if end_type == "time" else 0

    db.execute(
        """
        INSERT INTO giveaways
        (creator_id, title, description, banner_file_id, button_text, button_color,
         end_type, end_time, end_count, entry_type, ticket_price, ticket_max,
         status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (
            draft.get("creator_id"),
            title,
            description,
            banner,
            draft.get("button_text", "УЧАСТВУЮ"),
            draft.get("button_color", "⚪"),
            end_type,
            end_ts,
            end_count,
            entry_type,
            ticket_price,
            ticket_max,
            now,
        ),
    )
    db.commit()
    gw_id = db.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]

    text = f"🎉 <b>{title}</b>\n\n{description}\n\n"
    if entry_type == "ticket":
        text += f"🎟️ Билет: {ticket_price} кассет (макс {ticket_max or '∞'} на человека)"
    else:
        text += "🆓 Участие бесплатное (1 шанс)"

    if end_type == "time":
        text += f"\n⏰ Итоги через: {fmt_duration(end_time)}"
    elif end_type == "count":
        text += f"\n👥 Итоги при {end_count} участниках"

    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(btn_text, callback_data=f"gw_join:{gw_id}")]]
    )

    try:
        if banner:
            sent = await context.bot.send_photo(
                chat_id=chat_id,
                photo=banner,
                caption=text,
                parse_mode="HTML",
                reply_markup=kb,
            )
        else:
            sent = await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode="HTML",
                reply_markup=kb,
            )
    except Exception as e:
        await msg.reply_text(f"❌ Не удалось опубликовать: {e}")
        return

    db.execute(
        "UPDATE giveaways SET chat_id = ?, message_id = ? WHERE id = ?",
        (sent.chat_id, sent.message_id, gw_id),
    )
    db.commit()

    context.user_data.pop("gw_state", None)
    context.user_data.pop("gw_draft", None)

    await msg.reply_text(
        f"✅ Розыгрыш #{gw_id} опубликован!\n\n"
        f"Чат: {sent.chat_id}\nСообщение: {sent.message_id}"
    )

    if end_type == "time" and end_ts > now:
        asyncio.create_task(
            delayed_finish(context.bot, gw_id, end_ts - now)
        )


async def gw_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""
    if not data.startswith("gw_join:"):
        return

    try:
        gw_id = int(data.split(":", 1)[1])
    except ValueError:
        await q.answer("Ошибка.", show_alert=True)
        return

    gw = gw_get(gw_id)
    if not gw or gw["status"] != "active":
        await q.answer("Розыгрыш завершён или неактивен.", show_alert=True)
        return

    user = q.from_user
    register_user(user)

    existing = db.execute(
        "SELECT * FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
        (gw_id, user.id),
    ).fetchone()

    if gw["entry_type"] == "free":
        if existing:
            await q.answer("Ты уже участвуешь!", show_alert=True)
            return
        db.execute(
            "INSERT INTO giveaway_entries (giveaway_id, user_id, tickets, created_at) "
            "VALUES (?, ?, 1, ?)",
            (gw_id, user.id, int(time.time())),
        )
        db.commit()
        await q.answer("✅ Ты участвуешь! Удачи!", show_alert=True)
        await maybe_finish_by_count(context.bot, gw_id)
        return

    # ticket
    price = gw["ticket_price"] or 0
    max_tickets = gw["ticket_max"] or 0
    current = existing["tickets"] if existing else 0
    if max_tickets and current >= max_tickets:
        await q.answer(f"❌ Максимум {max_tickets} билетов на человека.", show_alert=True)
        return

    row = get_user(user)
    if (row["tapes"] or 0) < price:
        await q.answer(
            f"❌ Нужно {price} кассет, у тебя {row['tapes'] or 0}.",
            show_alert=True,
        )
        return

    db.execute(
        "UPDATE users SET tapes = tapes - ? WHERE user_id = ?",
        (price, user.id),
    )
    if existing:
        db.execute(
            "UPDATE giveaway_entries SET tickets = tickets + 1 WHERE id = ?",
            (existing["id"],),
        )
    else:
        db.execute(
            "INSERT INTO giveaway_entries (giveaway_id, user_id, tickets, created_at) "
            "VALUES (?, ?, 1, ?)",
            (gw_id, user.id, int(time.time())),
        )
    db.commit()

    new_count = current + 1
    await q.answer(
        f"🎟️ Куплен билет #{new_count}! Осталось кассет: {(row['tapes'] or 0) - price}",
        show_alert=True,
    )
    await maybe_finish_by_count(context.bot, gw_id)


async def maybe_finish_by_count(bot, gw_id):
    gw = gw_get(gw_id)
    if not gw or gw["status"] != "active":
        return
    if gw["end_type"] != "count":
        return
    entries = db.execute(
        "SELECT * FROM giveaway_entries WHERE giveaway_id = ?", (gw_id,)
    ).fetchall()
    total_people = len(entries)
    if total_people >= (gw["end_count"] or 0):
        await finish_giveaway(bot, gw_id)


async def delayed_finish(bot, gw_id, delay):
    try:
        await asyncio.sleep(delay)
        await finish_giveaway(bot, gw_id)
    except Exception as e:
        logger.warning(f"delayed_finish error: {e}")


async def finish_giveaway(bot, gw_id):
    gw = gw_get(gw_id)
    if not gw or gw["status"] != "active":
        return

    entries = db.execute(
        "SELECT * FROM giveaway_entries WHERE giveaway_id = ?", (gw_id,)
    ).fetchall()

    if not entries:
        db.execute(
            "UPDATE giveaways SET status = 'finished', winner_id = 0 WHERE id = ?",
            (gw_id,),
        )
        db.commit()
        try:
            await bot.send_message(
                gw["chat_id"],
                f"🎉 Розыгрыш «{gw['title']}» завершён!\n\n"
                "😔 Участников не было — победителя нет.",
                reply_to_message_id=gw["message_id"] or None,
            )
        except Exception:
            pass
        return

    total_tickets = sum(e["tickets"] for e in entries)
    r = random.randint(1, total_tickets)
    cum = 0
    winner = None
    for e in entries:
        cum += e["tickets"]
        if r <= cum:
            winner = e
            break

    db.execute(
        "UPDATE giveaways SET status = 'finished', winner_id = ? WHERE id = ?",
        (winner["user_id"], gw_id),
    )
    db.commit()

    winner_row = get_user_by_id(winner["user_id"])
    winner_name = display_name(winner_row) if winner_row else f"ID {winner['user_id']}"

    text = (
        f"🎉 Розыгрыш «{gw['title']}» завершён!\n\n"
        f"🏆 Победитель: {winner_name}\n"
        f"🎟️ Билетов у победителя: {winner['tickets']}\n"
        f"👥 Всего участников: {len(entries)}, билетов: {total_tickets}"
    )

    try:
        if gw["message_id"]:
            await bot.edit_message_reply_markup(
                chat_id=gw["chat_id"],
                message_id=gw["message_id"],
                reply_markup=None,
            )
    except Exception:
        pass

    try:
        await bot.send_message(
            gw["chat_id"],
            text,
            reply_to_message_id=gw["message_id"] or None,
        )
    except Exception as e:
        logger.warning(f"finish_giveaway send error: {e}")


# ==========================================
# TEXT ROUTER
# ==========================================

TEXT_COMMANDS = {
    "ферма": "tapes",
    "фарм": "tapes",
    "кассеты": "tapes",

    "мой профиль": "my_profile",
    "профиль": "profile",

    "правила": "rules",
    "старт": "start",
    "начать": "start",
    "редактировать профиль": "edit_profile",
    "изменить профиль": "edit_profile",
    "отношения": "relationships",
    "развод": "breakup",
    "расстаться": "breakup",
    "завершить отношения": "breakup",
    "разорвать отношения": "breakup",
    "+реп": "reputation",
    "реп": "reputation",
    "розыгрыш": "giveaway",
}

HANDLERS = {
    "tapes": tapes,
    "my_profile": my_profile,
    "profile": profile_cmd,
    "rules": rules,
    "start": start,
    "edit_profile": edit_profile_command,
    "relationships": relationships,
    "breakup": breakup,
    "reputation": reputation,
    "giveaway": gw_start,
}


async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.text:
        return

    user = update.effective_user
    if user:
        register_user(user)

    # 0) Розыгрыш: текстовый ввод (только ЛС, только OWNER_ID)
    if context.user_data.get("gw_state"):
        handled = await gw_text_input(update, context)
        if handled:
            return

    # 1) Ввод поля редактирования профиля
    if context.user_data.get("editing_field"):
        handled = await edit_text_input(update, context)
        if handled:
            return

    raw = msg.text.strip()
    lower = raw.lower()
    first_word = lower.split()[0] if lower.split() else ""

    # 2) Наказания (админ)
    if is_admin(user.id) and first_word in PUNISHMENT_KEYWORDS:
        await punishment_handler(update, context)
        return

    # 3) Роль РОЛЬ (ответом) / /setrole
    if is_admin(user.id) and (lower.startswith("роль") or lower.startswith("/setrole")):
        await setrole(update, context)
        return

    # 4) РП-команды
    for action in RP_ACTIONS:
        if lower == action or lower.startswith(action + " "):
            await rp_handler(update, context, action)
            return

    # 5) «профиль @username»
    if lower.startswith("профиль ") and len(raw.split()) >= 2:
        second = raw.split(maxsplit=1)[1].strip()
        if second.startswith("@"):
            await profile_cmd(update, context)
            return

    # 6) Точные текстовые команды
    handler_name = TEXT_COMMANDS.get(lower)
    if handler_name:
        await HANDLERS[handler_name](update, context)


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await gw_cancel(update, context)


# ==========================================
# PHOTO ROUTER
# ==========================================

async def photo_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("gw_state") == "banner":
        await gw_photo_input(update, context)
        return
    if context.user_data.get("awaiting_photo"):
        await edit_photo_input(update, context)
        return


# ==========================================
# ERROR HANDLER
# ==========================================

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Handler error:", exc_info=context.error)


# ==========================================
# POST INIT
# ==========================================

async def post_init(app: Application):
    await cache_bot_username(app)

    # Восстановление розыгрышей по времени
    now = int(time.time())
    rows = db.execute(
        "SELECT * FROM giveaways WHERE status='active' AND end_type='time'"
    ).fetchall()
    for row in rows:
        if row["end_time"] <= now:
            try:
                await finish_giveaway(app.bot, row["id"])
            except Exception as e:
                logger.warning(f"restore finish error: {e}")
        else:
            asyncio.create_task(
                delayed_finish(app.bot, row["id"], row["end_time"] - now)
            )


# ==========================================
# MAIN
# ==========================================

def main():
    if not TOKEN:
        raise RuntimeError("TOKEN environment variable is missing!")

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    # Команды со слэшем
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("rules", rules))
    app.add_handler(CommandHandler("tapes", tapes))
    app.add_handler(CommandHandler("me", my_profile))
    app.add_handler(CommandHandler("profile", profile_cmd))
    app.add_handler(CommandHandler("setrules", setrules))
    app.add_handler(CommandHandler("setrole", setrole))
    app.add_handler(CommandHandler("cancel", cancel_cmd))

    # Callback-кнопки
    app.add_handler(CallbackQueryHandler(edit_callback, pattern=r"^edit"))
    app.add_handler(CallbackQueryHandler(relationship_callback, pattern=r"^rel_"))
    app.add_handler(CallbackQueryHandler(gw_callback, pattern=r"^gw:"))
    app.add_handler(CallbackQueryHandler(gw_join_callback, pattern=r"^gw_join:"))

    # Новые участники
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome))

    # Фото (баннер розыгрыша или фото профиля)
    app.add_handler(MessageHandler(filters.PHOTO, photo_router))

    # Текстовые команды без слэша
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    app.add_error_handler(error_handler)

    logger.info("Gardenview Roleplay Bot is starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
