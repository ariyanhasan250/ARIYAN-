# -*- coding: utf-8 -*-
"""
Group Join & File Share Bot  (python-telegram-bot v21+)

ইনস্টল:   pip install "python-telegram-bot==21.6"
চালান:    python bot.py
"""

import asyncio
import html
import logging
import sqlite3
from datetime import datetime

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonCommands,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# =====================================================================
#                         ⚙️  কনফিগারেশন
# =====================================================================
BOT_TOKEN = "9041587758:AAGAKVq6M4pj5jvdVhjnGrSsd-H4-PJJ7yY"   # @BotFather থেকে পাওয়া টোকেন (সংখ্যা:অক্ষর ফরম্যাটে)
ADMIN_IDS = [8755728861]                           # এডমিনের Telegram ID (একাধিক হলে কমা দিয়ে)

# ডিফল্ট গ্রুপ (বটের ভিতর Admin Dashboard থেকেও পরিবর্তন করা যাবে)
# পাবলিক গ্রুপ হলে @username চলবে, নাহলে -100... আইডি দিন। (0 দিলে জয়েন চেক বন্ধ)
GROUP_ID = "@admariyan2026"
GROUP_LINK = "https://t.me/admariyan2026"          # গ্রুপের জয়েন লিংক

DB_FILE = "botdata.db"
# =====================================================================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("bot")

# ----------------------------- বাটন টেক্সট -----------------------------
BTN_FILES = "📁 ফাইল নিন"
BTN_JOINED = "✅ জয়েন করেছি"
BTN_HELP = "ℹ️ সাহায্য"
BTN_ADMIN = "🛠 Admin Dashboard"
BTN_HOME = "🏠 মেইন মেনু"

A_ADD = "📤 ফাইল/অ্যাপ যোগ করুন"
A_DEL = "🗑 ফাইল ডিলিট"
A_LIST = "📋 ফাইল তালিকা"
A_MEMBERS = "👥 মেম্বার লিস্ট"
A_BAN = "🚫 Ban Member"
A_UNBAN = "✅ Unban Member"
A_BANLIST = "📛 Banned তালিকা"
A_BROADCAST = "📢 Broadcast"
A_STATS = "📊 Statistics"
A_GROUP = "🔗 গ্রুপ সেটিং"
A_CANCEL = "❌ বাতিল"

ADMIN_BUTTONS = {
    A_ADD, A_DEL, A_LIST, A_MEMBERS, A_BAN, A_UNBAN,
    A_BANLIST, A_BROADCAST, A_STATS, A_GROUP,
}


# ----------------------------- ডাটাবেস -----------------------------
def db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS users(
                user_id INTEGER PRIMARY KEY,
                name TEXT, username TEXT,
                joined_at TEXT,
                banned INTEGER DEFAULT 0)"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS files(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT UNIQUE,
                file_id TEXT,
                file_type TEXT,
                caption TEXT,
                downloads INTEGER DEFAULT 0,
                added_at TEXT)"""
        )
        c.execute(
            "CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)"
        )


def get_setting(key, default=None):
    with db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(key, value):
    with db() as c:
        c.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )


def group_id():
    v = str(get_setting("group_id", GROUP_ID)).strip()
    return int(v) if v.lstrip("-").isdigit() else v


def group_link():
    return get_setting("group_link", GROUP_LINK)


def register_user(u):
    with db() as c:
        c.execute(
            "INSERT OR IGNORE INTO users(user_id,name,username,joined_at) VALUES(?,?,?,?)",
            (u.id, u.full_name, u.username or "", datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        c.execute(
            "UPDATE users SET name=?, username=? WHERE user_id=?",
            (u.full_name, u.username or "", u.id),
        )


def is_banned(uid):
    with db() as c:
        r = c.execute("SELECT banned FROM users WHERE user_id=?", (uid,)).fetchone()
    return bool(r and r["banned"])


def set_ban(uid, value):
    with db() as c:
        cur = c.execute("UPDATE users SET banned=? WHERE user_id=?", (value, uid))
        return cur.rowcount > 0


def is_admin(uid):
    return uid in ADMIN_IDS


# ----------------------------- কিবোর্ড -----------------------------
def main_kb(uid):
    rows = [[BTN_FILES], [BTN_HELP]]
    if is_admin(uid):
        rows.append([BTN_ADMIN])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def admin_kb():
    return ReplyKeyboardMarkup(
        [
            [A_ADD, A_DEL],
            [A_LIST, A_MEMBERS],
            [A_BAN, A_UNBAN],
            [A_BANLIST, A_BROADCAST],
            [A_STATS, A_GROUP],
            [BTN_HOME],
        ],
        resize_keyboard=True,
    )


def cancel_kb():
    return ReplyKeyboardMarkup([[A_CANCEL]], resize_keyboard=True)


def join_kb():
    return ReplyKeyboardMarkup([[BTN_JOINED], [BTN_HOME]], resize_keyboard=True)


def files_kb(prefix="📦 "):
    with db() as c:
        files = c.execute("SELECT title FROM files ORDER BY id DESC").fetchall()
    rows, row = [], []
    for f in files:
        row.append(prefix + f["title"])
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([BTN_HOME])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True), len(files)


# ----------------------------- জয়েন চেক -----------------------------
async def has_joined(context, uid):
    gid = group_id()
    if gid == 0:
        return True
    try:
        m = await context.bot.get_chat_member(gid, uid)
        if m.status in ("member", "administrator", "creator"):
            return True
        if m.status == "restricted" and getattr(m, "is_member", False):
            return True
        return False
    except TelegramError as e:
        logger.warning("Membership check failed: %s", e)
        return False


async def ask_to_join(update: Update):
    inline = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔗 গ্রুপে জয়েন করুন", url=group_link())]]
    )
    await update.message.reply_text(
        "⚠️ <b>ফাইল নিতে জয়েন করুন।</b>\n\n"
        "আমাদের গ্রুপে জয়েন না করলে কোনো ফাইল বা অ্যাপ দেওয়া হবে না।\n"
        "👇 নিচের বাটনে চাপ দিয়ে জয়েন করুন, তারপর <b>“✅ জয়েন করেছি”</b> চাপুন।",
        parse_mode=ParseMode.HTML,
        reply_markup=inline,
    )
    await update.message.reply_text("জয়েন করার পর নিচের বাটন চাপুন 👇", reply_markup=join_kb())


# ----------------------------- /start -----------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    register_user(u)
    context.user_data.clear()
    if is_banned(u.id) and not is_admin(u.id):
        await update.message.reply_text("🚫 আপনাকে এই বট থেকে ব্যান করা হয়েছে।")
        return
    await update.message.reply_text(
        f"👋 স্বাগতম <b>{html.escape(u.first_name)}</b>!\n\n"
        "ফাইল ও অ্যাপ পেতে নিচের বাটন ব্যবহার করুন।\n"
        "⚠️ ফাইল নিতে আমাদের গ্রুপে জয়েন থাকতে হবে।",
        parse_mode=ParseMode.HTML,
        reply_markup=main_kb(u.id),
    )


# ----------------------------- ফাইল পাঠানো -----------------------------
async def show_file_list(update: Update, context):
    uid = update.effective_user.id
    if not await has_joined(context, uid):
        await ask_to_join(update)
        return
    kb, n = files_kb()
    if n == 0:
        await update.message.reply_text("😕 এখনো কোনো ফাইল যোগ করা হয়নি।", reply_markup=main_kb(uid))
        return
    await update.message.reply_text("📂 যে ফাইলটি দরকার সেটি বেছে নিন 👇", reply_markup=kb)


async def send_file(update: Update, context, title):
    uid = update.effective_user.id
    if not await has_joined(context, uid):
        await ask_to_join(update)
        return
    with db() as c:
        f = c.execute("SELECT * FROM files WHERE title=?", (title,)).fetchone()
    if not f:
        await update.message.reply_text("❌ ফাইলটি পাওয়া যায়নি।")
        return
    cap = f"📦 <b>{html.escape(f['title'])}</b>"
    if f["caption"]:
        cap += "\n\n" + html.escape(f["caption"])
    chat = update.effective_chat.id
    try:
        t = f["file_type"]
        if t == "video":
            await context.bot.send_video(chat, f["file_id"], caption=cap, parse_mode=ParseMode.HTML)
        elif t == "photo":
            await context.bot.send_photo(chat, f["file_id"], caption=cap, parse_mode=ParseMode.HTML)
        elif t == "audio":
            await context.bot.send_audio(chat, f["file_id"], caption=cap, parse_mode=ParseMode.HTML)
        else:
            await context.bot.send_document(chat, f["file_id"], caption=cap, parse_mode=ParseMode.HTML)
        with db() as c:
            c.execute("UPDATE files SET downloads=downloads+1 WHERE id=?", (f["id"],))
    except TelegramError as e:
        logger.error("send_file error: %s", e)
        await update.message.reply_text("❌ ফাইল পাঠাতে সমস্যা হয়েছে।")


# ----------------------------- এডমিন স্টেট হ্যান্ডলার -----------------------------
def extract_media(msg):
    if msg.document:
        return "document", msg.document.file_id
    if msg.video:
        return "video", msg.video.file_id
    if msg.photo:
        return "photo", msg.photo[-1].file_id
    if msg.audio:
        return "audio", msg.audio.file_id
    return None, None


async def admin_state(update: Update, context: ContextTypes.DEFAULT_TYPE, state):
    msg = update.message
    text = (msg.text or "").strip()
    ud = context.user_data

    if text == A_CANCEL or text == BTN_HOME:
        ud.clear()
        await msg.reply_text("❎ বাতিল করা হয়েছে।", reply_markup=admin_kb())
        return

    if state == "add_file":
        ftype, fid = extract_media(msg)
        if not fid:
            await msg.reply_text("⚠️ দয়া করে একটি ফাইল (APK/ডকুমেন্ট/ভিডিও/ছবি/অডিও) পাঠান।")
            return
        ud.update(state="add_title", ftype=ftype, fid=fid, fcap=msg.caption or "")
        await msg.reply_text("✏️ এখন ফাইলের <b>নাম (Title)</b> লিখুন:", parse_mode=ParseMode.HTML, reply_markup=cancel_kb())

    elif state == "add_title":
        if not text:
            await msg.reply_text("⚠️ টেক্সটে নাম লিখুন।")
            return
        try:
            with db() as c:
                c.execute(
                    "INSERT INTO files(title,file_id,file_type,caption,added_at) VALUES(?,?,?,?,?)",
                    (text, ud["fid"], ud["ftype"], ud.get("fcap", ""), datetime.now().strftime("%Y-%m-%d %H:%M")),
                )
        except sqlite3.IntegrityError:
            await msg.reply_text("⚠️ এই নামে ফাইল আগেই আছে, অন্য নাম দিন।")
            return
        ud.clear()
        await msg.reply_text(f"✅ ফাইল যোগ হয়েছে: <b>{html.escape(text)}</b>", parse_mode=ParseMode.HTML, reply_markup=admin_kb())

    elif state == "del_file":
        title = text.replace("📦 ", "", 1)
        with db() as c:
            cur = c.execute("DELETE FROM files WHERE title=?", (title,))
        ud.clear()
        if cur.rowcount:
            await msg.reply_text(f"🗑 ডিলিট হয়েছে: {html.escape(title)}", parse_mode=ParseMode.HTML, reply_markup=admin_kb())
        else:
            await msg.reply_text("❌ ফাইল পাওয়া যায়নি।", reply_markup=admin_kb())

    elif state in ("ban", "unban"):
        if not text.lstrip("-").isdigit():
            await msg.reply_text("⚠️ শুধু সংখ্যার User ID দিন।")
            return
        uid = int(text)
        if state == "ban" and is_admin(uid):
            await msg.reply_text("⚠️ এডমিনকে ব্যান করা যাবে না।")
            return
        ok = set_ban(uid, 1 if state == "ban" else 0)
        ud.clear()
        if not ok:
            await msg.reply_text("❌ এই ID বটের ইউজার তালিকায় নেই।", reply_markup=admin_kb())
        elif state == "ban":
            await msg.reply_text(f"🚫 {uid} কে ব্যান করা হয়েছে।", reply_markup=admin_kb())
            try:
                await context.bot.send_message(uid, "🚫 আপনাকে এই বট থেকে ব্যান করা হয়েছে।")
            except TelegramError:
                pass
        else:
            await msg.reply_text(f"✅ {uid} কে আনব্যান করা হয়েছে।", reply_markup=admin_kb())
            try:
                await context.bot.send_message(uid, "✅ আপনাকে আনব্যান করা হয়েছে। /start দিন।")
            except TelegramError:
                pass

    elif state == "broadcast":
        ud.clear()
        with db() as c:
            ids = [r["user_id"] for r in c.execute("SELECT user_id FROM users WHERE banned=0")]
        await msg.reply_text(f"📢 {len(ids)} জনকে পাঠানো শুরু হচ্ছে...", reply_markup=admin_kb())
        ok = fail = 0
        for i in ids:
            try:
                await msg.copy(chat_id=i)
                ok += 1
            except TelegramError:
                fail += 1
            await asyncio.sleep(0.05)
        await msg.reply_text(f"✅ সফল: {ok}\n❌ ব্যর্থ: {fail}", reply_markup=admin_kb())

    elif state == "set_gid":
        if not (text.lstrip("-").isdigit() or text.startswith("@")):
            await msg.reply_text("⚠️ গ্রুপ ID (যেমন -1001234567890) বা @username দিন। বন্ধ করতে 0 দিন।")
            return
        set_setting("group_id", text)
        ud["state"] = "set_glink"
        await msg.reply_text("🔗 এখন গ্রুপের জয়েন লিংক দিন (https://t.me/...):")

    elif state == "set_glink":
        if not text.startswith("http"):
            await msg.reply_text("⚠️ সঠিক লিংক দিন (https://t.me/...)")
            return
        set_setting("group_link", text)
        ud.clear()
        await msg.reply_text("✅ গ্রুপ সেটিং আপডেট হয়েছে।", reply_markup=admin_kb())


# ----------------------------- এডমিন কমান্ড বাটন -----------------------------
async def admin_action(update: Update, context, text):
    msg = update.message
    ud = context.user_data

    if text == A_ADD:
        ud["state"] = "add_file"
        await msg.reply_text("📤 ফাইল/অ্যাপ (APK, ZIP, PDF, ভিডিও ইত্যাদি) পাঠান:", reply_markup=cancel_kb())

    elif text == A_DEL:
        kb, n = files_kb()
        if n == 0:
            await msg.reply_text("কোনো ফাইল নেই।", reply_markup=admin_kb())
            return
        ud["state"] = "del_file"
        rows = list(kb.keyboard)[:-1] + [[A_CANCEL]]
        await msg.reply_text("🗑 যেটি ডিলিট করবেন সেটি বেছে নিন:", reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True))

    elif text == A_LIST:
        with db() as c:
            files = c.execute("SELECT * FROM files ORDER BY id DESC").fetchall()
        if not files:
            await msg.reply_text("কোনো ফাইল নেই।")
            return
        out = "📋 <b>ফাইল তালিকা</b>\n\n"
        for f in files:
            out += f"• {html.escape(f['title'])} — ⬇️ {f['downloads']} ({f['file_type']})\n"
        await msg.reply_text(out[:4000], parse_mode=ParseMode.HTML)

    elif text == A_MEMBERS:
        with db() as c:
            total = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            rows = c.execute("SELECT * FROM users ORDER BY joined_at DESC LIMIT 30").fetchall()
        out = f"👥 <b>মোট মেম্বার: {total}</b> (শেষ ৩০ জন)\n\n"
        for r in rows:
            un = f"@{r['username']}" if r["username"] else "-"
            flag = " 🚫" if r["banned"] else ""
            out += f"• <code>{r['user_id']}</code> {html.escape(r['name'] or '')} {un}{flag}\n"
        await msg.reply_text(out[:4000], parse_mode=ParseMode.HTML)

    elif text == A_BAN:
        ud["state"] = "ban"
        await msg.reply_text("🚫 যাকে ব্যান করবেন তার User ID দিন:", reply_markup=cancel_kb())

    elif text == A_UNBAN:
        ud["state"] = "unban"
        await msg.reply_text("✅ যাকে আনব্যান করবেন তার User ID দিন:", reply_markup=cancel_kb())

    elif text == A_BANLIST:
        with db() as c:
            rows = c.execute("SELECT * FROM users WHERE banned=1").fetchall()
        if not rows:
            await msg.reply_text("✅ কেউ ব্যান নেই।")
            return
        out = "📛 <b>Banned তালিকা</b>\n\n"
        for r in rows:
            out += f"• <code>{r['user_id']}</code> {html.escape(r['name'] or '')}\n"
        await msg.reply_text(out[:4000], parse_mode=ParseMode.HTML)

    elif text == A_BROADCAST:
        ud["state"] = "broadcast"
        await msg.reply_text("📢 যে মেসেজটি সবাইকে পাঠাবেন সেটি দিন (টেক্সট/ছবি/ভিডিও যেকোনো):", reply_markup=cancel_kb())

    elif text == A_STATS:
        with db() as c:
            users = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            banned = c.execute("SELECT COUNT(*) n FROM users WHERE banned=1").fetchone()["n"]
            files = c.execute("SELECT COUNT(*) n FROM files").fetchone()["n"]
            dl = c.execute("SELECT COALESCE(SUM(downloads),0) n FROM files").fetchone()["n"]
        await msg.reply_text(
            "📊 <b>Statistics</b>\n\n"
            f"👥 মোট ইউজার: {users}\n🚫 ব্যান: {banned}\n"
            f"📁 ফাইল: {files}\n⬇️ মোট ডাউনলোড: {dl}",
            parse_mode=ParseMode.HTML,
        )

    elif text == A_GROUP:
        ud["state"] = "set_gid"
        await msg.reply_text(
            f"🔗 <b>বর্তমান গ্রুপ</b>\nID: <code>{group_id()}</code>\nLink: {html.escape(group_link())}\n\n"
            "নতুন <b>গ্রুপ ID</b> দিন (জয়েন চেক বন্ধ করতে 0):\n"
            "⚠️ বটকে অবশ্যই গ্রুপে Admin বানাতে হবে।",
            parse_mode=ParseMode.HTML,
            reply_markup=cancel_kb(),
        )


# ----------------------------- মূল রাউটার -----------------------------
async def router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg:
        return
    u = update.effective_user
    register_user(u)
    admin = is_admin(u.id)

    if is_banned(u.id) and not admin:
        await msg.reply_text("🚫 আপনাকে এই বট থেকে ব্যান করা হয়েছে।")
        return

    state = context.user_data.get("state")
    if admin and state:
        await admin_state(update, context, state)
        return

    text = (msg.text or "").strip()
    if not text:
        return

    if text == BTN_HOME:
        context.user_data.clear()
        await msg.reply_text("🏠 মেইন মেনু", reply_markup=main_kb(u.id))
    elif text == BTN_FILES:
        await show_file_list(update, context)
    elif text == BTN_JOINED:
        if await has_joined(context, u.id):
            await msg.reply_text("✅ ধন্যবাদ! আপনি জয়েন আছেন।")
            await show_file_list(update, context)
        else:
            await ask_to_join(update)
    elif text == BTN_HELP:
        await msg.reply_text(
            "ℹ️ <b>সাহায্য</b>\n\n"
            "1️⃣ “📁 ফাইল নিন” চাপুন\n"
            "2️⃣ গ্রুপে জয়েন করুন\n"
            "3️⃣ পছন্দের ফাইল বেছে নিন\n\n"
            "কমান্ড দেখতে মেসেজ বক্সের বামে ☰ চাপুন।",
            parse_mode=ParseMode.HTML,
        )
    elif text == BTN_ADMIN and admin:
        await msg.reply_text("🛠 <b>Admin Dashboard</b>", parse_mode=ParseMode.HTML, reply_markup=admin_kb())
    elif admin and text in ADMIN_BUTTONS:
        await admin_action(update, context, text)
    elif text.startswith("📦 "):
        await send_file(update, context, text[2:].strip())


# ----------------------------- স্টার্টআপ -----------------------------
async def post_init(app: Application):
    # মেসেজ বক্সের বামে ☰ (মেনু) বাটনে /start দেখাবে
    await app.bot.set_my_commands([BotCommand("start", "🚀 বট চালু করুন")])
    # Bot Menu Button (Commands)
    await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    logger.info("Bot started ✅")


def main():
    if ":" not in BOT_TOKEN:
        raise SystemExit("❌ BOT_TOKEN ভুল! টোকেন হবে 123456789:AAxxxx... ফরম্যাটে (কোলনের আগের সংখ্যাসহ পুরোটা বসান)।")
    init_db()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start, filters=filters.ChatType.PRIVATE))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & ~filters.COMMAND, router))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
