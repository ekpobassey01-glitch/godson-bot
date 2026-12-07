import os
import asyncio
import threading
import json
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer

import websockets
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# ---------- LOGS ----------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GodsonBot")

# ---------- TOKENS FROM RENDER ----------
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
DERIV_TOKEN = os.environ.get("DERIV_TOKEN")

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN is missing in Render!")
if not DERIV_TOKEN:
    logger.warning("DERIV_TOKEN is missing - signals will use demo price feed")

# ---------- 1. FAKE WEB SERVER FOR RENDER FREE ----------
# Render Web Service kills bots with "No open ports".
# This opens a tiny port so Render thinks it's a website and leaves it Live.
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

# ---------- 2. DERIV LIVE PRICE ----------
DERIV_WS_URL = "wss://ws.binaryws.com/websockets/v3?app_id=1089"
latest_price = {"R_100": 0.0}

async def deriv_listener():
    while True:
        try:
            async with websockets.connect(DERIV_WS_URL) as ws:
                # Authorize
                if DERIV_TOKEN:
                    await ws.send(json.dumps({"authorize": DERIV_TOKEN}))
                    await ws.recv()
                # Subscribe to Volatility 100
                await ws.send(json.dumps({"ticks": "R_100"}))
                logger.info("Connected to Deriv - listening for R_100")
                async for msg in ws:
                    data = json.loads(msg)
                    if "tick" in data:
                        latest_price["R_100"] = float(data["tick"]["quote"])
        except Exception as e:
            logger.error(f"Deriv reconnect in 5s: {e}")
            await asyncio.sleep(5)

# ---------- 3. TELEGRAM COMMANDS ----------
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
        await update.message.reply_text("⏳ Connecting to Deriv... try again in 5 seconds.")
    else:
        await update.message.reply_text(f"📊 *Volatility 100:* `{p}`", parse_mode="Markdown")

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = latest_price["R_100"]
    if p == 0:
        await update.message.reply_text("⏳ Connecting to Deriv... try again in 5 seconds.")
        return
    # Simple demo logic - replace with your real strategy
    direction = "CALL 🔼" if int(p * 100) % 2 == 0 else "PUT 🔽"
    await update.message.reply_text(
        f"🎯 *GODSON SIGNAL*\n\n"
        f"Asset: Volatility 100 (R_100)\n"
        f"Price: `{p}`\n"
        f"Direction: *{direction}*\n"
        f"Duration: 1 min",
        parse_mode="Markdown"
    )

# ---------- 4. MAIN ----------
async def main():
    # Start Deriv in background
    asyncio.create_task(deriv_listener())

    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price))
    app.add_handler(CommandHandler("signal", signal))

    logger.info("Godson Signals Bot Started...")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    # Keep running forever
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
