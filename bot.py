from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
import os

TOKEN = os.environ.get("TOKEN")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("About Me 👤", callback_data="about")],
        [InlineKeyboardButton("My Services 💼", callback_data="services")],
        [InlineKeyboardButton("Contact Me 📞", callback_data="contact")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Hello! I am GodsonCopyBot ✅\nChoose one below:", reply_markup=reply_markup)

async def button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("Loading...")
    if query.data == "about":
        await query.message.reply_text("I am Godson. I build Telegram bots and websites. 🚀")
    elif query.data == "services":
        await query.message.reply_text("My Services:\n1. Telegram Bots\n2. Websites\n3. Copywriting")
    elif query.data == "contact":
        await query.message.reply_text("Contact me on WhatsApp or Telegram @GodsonBas")

async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"You said: {update.message.text}")

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(button_click))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
print("Bot is running...")
app.run_polling()
