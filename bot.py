import os
import asyncio
import threading
import json
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer

import websockets
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GodsonBot")

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
DERIV_TOKEN = os.environ.get("DERIV_TOKEN")

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN is missing in Render!")

# ---------- FAKE WEB SERVER FOR RENDER FREE ----------
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Godson Bot is Live")
    def log_message(self, *args):
        pass

def _run_health_server():
    port = int(os.environ.get("PORT", 10000))
    try:
        HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()
    except Exception as e:
        logger.error(f"Health server error: {e}")

threading.Thread(target=_run_health_server, daemon=True).start()

# ---------- DERIV - TRY 3 URLS + PROPER HEADERS ----------
DERIV_URLS = [
    "wss://ws.binaryws.com/websockets/v3?app_id=1089",
    "wss://ws.derivws.com/websockets/v3?app_id=1089",
    "wss://ws.deriv.com/websockets/v3?app_id=1089",
]
latest_price = {"R_100": 0.0}

async def deriv_listener():
    url_index = 0
    while True:
        url = DERIV_URLS[url_index % len(DERIV_URLS)]
        try:
            logger.info(f"Trying Deriv: {url}")
            async with websockets.connect(
                url,
                extra_headers={
                    "Origin": "https://app.deriv.com",
                    "User-Agent": "Mozilla/5.0",
                },
                ping_interval=20,
                ping_timeout=20,
            ) as ws:
                if DERIV_TOKEN:
                    await ws.send(json.dumps({"authorize": DERIV_TOKEN}))
                    auth = await ws.recv()
                    logger.info(f"Deriv auth: {auth[:200]}")
                await ws.send(json.dumps({"ticks": "R_100"}))
                logger.info("Connected to Deriv - listening for R_100")
                async for msg in ws:
                    data = json.loads(msg)
                    if "tick" in data:
                        latest_price["R_100"] = float(data["tick"]["quote"])
        except Exception as e:
            logger.error(f"Deriv failed on {url}: {e} - trying next in 5s")
            url_index += 1
            await asyncio.sleep(5)

# ---------- TELEGRAM ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Welcome to *Godson Signals Bot*\n\n"
        "Commands:\n"
        "/start - Show this menu\n"
        "/price - Get live Volatility 100 price\n"
        "/signal - Get a signal\n\n"
        "Bot is Live ✅",
        parse_mode="Markdown"
    )

async def price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = latest_price["R_100"]
    if p == 0:
        await update.message.reply_text("⏳ Connecting to Deriv... try again in 10 seconds.")
    else:
        await update.message.reply_text(f"📊 *Volatility 100:* `{p}`", parse_mode="Markdown")

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = latest_price["R_100"]
    if p == 0:
        await update.message.reply_text("⏳ Connecting to Deriv... try again in 10 seconds.")
        return
    direction = "CALL 🔼" if int(p * 100) % 2 == 0 else "PUT 🔽"
    await update.message.reply_text(
        f"🎯 *GODSON SIGNAL*\n\n"
        f"Asset: Volatility 100 (R_100)\n"
        f"Price: `{p}`\n"
        f"Direction: *{direction}*\n"
        f"Duration: 1 min",
        parse_mode="Markdown"
    )

async def main():
    asyncio.create_task(deriv_listener())
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price))
    app.add_handler(CommandHandler("signal", signal))
    logger.info("Godson Signals Bot Started...")
    await app.initialize()
    await app.start()
    # Kill any old webhook / pending updates that cause Conflict
    try:
        await app.bot.delete_webhook(drop_pending_updates=True)
    except Exception as e:
        logger.warning(f"delete_webhook: {e}")
    await app.updater.start_polling(drop_pending_updates=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
