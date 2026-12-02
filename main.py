import os
import sqlite3
import logging
import random
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = "ucf.db"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

def connect():
    return sqlite3.connect(DB)

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS fighters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            division TEXT NOT NULL,
            wins INTEGER DEFAULT 0,
            losses INTEGER DEFAULT 0,
            draws INTEGER DEFAULT 0
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS tactics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT,
            fighter TEXT,
            opponent TEXT,
            tactic TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")

def menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🥊 Симуляция боя", callback_data="fight"),
         InlineKeyboardButton("📋 Отправить тактику", callback_data="tactic")],
        [InlineKeyboardButton("🏆 Рейтинги", callback_data="rank"),
         InlineKeyboardButton("👥 Бойцы", callback_data="fighters")],
        [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")]
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🥊 BOT (UCF)\nУправление виртуальной бойцовской лигой.\n\nВыбери действие:",
        reply_markup=menu()
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start — главное меню\n"
        "/rankings — рейтинги\n"
        "/fighters — список бойцов\n"
        "/addfighter ИМЯ | ВЕСОВАЯ — добавить бойца (админ)\n"
        "/record ИМЯ | W/L/D — обновить рекорд (админ)\n"
        "/simulate БОЕЦ 1 | БОЕЦ 2 — симуляция (админ)\n"
    )

async def show_rankings(chat, division=None):
    with connect() as con:
        if division:
            rows = con.execute(
                "SELECT name,wins,losses,draws FROM fighters WHERE division=? ORDER BY wins DESC, losses ASC",
                (division,)
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT name,division,wins,losses,draws FROM fighters ORDER BY division,wins DESC,losses ASC"
            ).fetchall()
    if not rows:
        await chat.reply_text("Рейтинг пока пуст. Администратор может добавить бойцов командой /addfighter.")
        return
    lines = ["🏆 РЕЙТИНГИ UCF"]
    current = None
    for row in rows:
        name, div, w, l, d = row
        if div != current:
            current = div
            lines.append(f"\n⚖️ {div}")
        lines.append(f"{len([x for x in lines if x.startswith('  ')])+1}. {name} [{w}-{l}-{d}]")
    await chat.reply_text("\n".join(lines))

async def rankings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_rankings(update.effective_chat)

async def fighters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with connect() as con:
        rows = con.execute("SELECT name,division,wins,losses,draws FROM fighters ORDER BY division,name").fetchall()
    if not rows:
        await update.effective_message.reply_text("Пока нет бойцов в базе.")
        return
    await update.effective_message.reply_text(
        "👥 БОЙЦЫ UCF\n" + "\n".join(
            f"• {n} — {d} [{w}-{l}-{dr}]" for n,d,w,l,dr in rows
        )
    )

async def addfighter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Эта команда доступна только администратору.")
        return
    raw = " ".join(context.args)
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) != 2 or not all(parts):
        await update.message.reply_text("Формат: /addfighter Имя бойца | Весовая категория")
        return
    try:
        with connect() as con:
            con.execute("INSERT INTO fighters(name,division) VALUES(?,?)", tuple(parts))
        await update.message.reply_text(f"✅ Боец {parts[0]} добавлен в категорию {parts[1]}.")
    except sqlite3.IntegrityError:
        await update.message.reply_text("Такой боец уже есть в базе.")

async def record(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Эта команда доступна только администратору.")
        return
    raw = " ".join(context.args)
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) != 2 or parts[1].upper() not in ("W", "L", "D"):
        await update.message.reply_text("Формат: /record Имя бойца | W или L или D")
        return
    col = {"W":"wins", "L":"losses", "D":"draws"}[parts[1].upper()]
    with connect() as con:
        cur = con.execute(f"UPDATE fighters SET {col}={col}+1 WHERE name=?", (parts[0],))
        changed = cur.rowcount
    await update.message.reply_text("✅ Рекорд обновлён." if changed else "Боец не найден.")

async def simulate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("Эта команда доступна только администратору.")
        return
    raw = " ".join(context.args)
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) != 2 or not all(parts):
        await update.message.reply_text("Формат: /simulate Боец 1 | Боец 2")
        return
    a, b = parts
    with connect() as con:
        names = {r[0] for r in con.execute("SELECT name FROM fighters").fetchall()}
    if a not in names or b not in names:
        await update.message.reply_text("Оба бойца должны быть добавлены в базу.")
        return
    # Preliminary demo engine: clearly labels the outcome as a generated simulation.
    winner = random.choice([a, b, "DRAW"])
    lines = [f"🥊 UCF — {a} vs {b}", "Формат: 3 раунда по 5 минут", "Демо-симуляция; результат сгенерирован автоматически."]
    for rnd in range(1, 4):
        lines += [f"\n📋 РАУНД {rnd}", f"Оба бойца начинают раунд с работы на дистанции.",
                  "Один повышает темп, второй отвечает контратаками и борьбой."]
    if winner == "DRAW":
        lines.append("\n⚖️ Итог: НИЧЬЯ")
        result = "D"
    else:
        lines.append(f"\n🏆 Победитель: {winner}")
        result = "W"
    await update.message.reply_text("\n".join(lines))
    # Results are not automatically added to records; admin confirms them separately.

async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "fight":
        await q.message.reply_text("Для запуска администратором: /simulate Боец 1 | Боец 2")
    elif q.data == "tactic":
        context.user_data["awaiting_tactic"] = True
        await q.message.reply_text("Отправь тактику одним сообщением в формате:\nБоец: ...\nСоперник: ...\nТактика: ...")
    elif q.data == "rank":
        await show_rankings(q.message)
    elif q.data == "fighters":
        await fighters_from_message(q.message)
    elif q.data == "help":
        await q.message.reply_text("/start — меню\n/rankings — рейтинги\n/fighters — бойцы\n/help — помощь")

async def fighters_from_message(message):
    with connect() as con:
        rows = con.execute("SELECT name,division,wins,losses,draws FROM fighters ORDER BY division,name").fetchall()
    if not rows:
        await message.reply_text("Пока нет бойцов в базе.")
    else:
        await message.reply_text("👥 БОЙЦЫ UCF\n" + "\n".join(
            f"• {n} — {d} [{w}-{l}-{dr}]" for n,d,w,l,dr in rows
        ))

async def receive_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("awaiting_tactic"):
        return
    msg = update.message.text.strip()
    if len(msg) < 10:
        await update.message.reply_text("Добавь больше деталей и отправь тактику ещё раз.")
        return
    with connect() as con:
        con.execute(
            "INSERT INTO tactics(user_id,username,tactic) VALUES(?,?,?)",
            (update.effective_user.id, update.effective_user.username or "", msg)
        )
    context.user_data["awaiting_tactic"] = False
    await update.message.reply_text("✅ Тактика принята и сохранена для UCF.")

def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("rankings", rankings))
    app.add_handler(CommandHandler("fighters", fighters))
    app.add_handler(CommandHandler("addfighter", addfighter))
    app.add_handler(CommandHandler("record", record))
    app.add_handler(CommandHandler("simulate", simulate))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, receive_text))
    app.run_polling()

if __name__ == "__main__":
    main()
