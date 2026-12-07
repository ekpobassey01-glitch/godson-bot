import os
import asyncio
import threading
import json
import logging
import time
import random
from http.server import BaseHTTPRequestHandler, HTTPServer

import websocket  # websocket-client - Deriv accepts this, not 'websockets'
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

# ---------- DERIV WITH websocket-client ----------
latest_price = {"R_100": 0.0, "source": "waiting"}
DERIV_URL = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

def deriv_thread():
    while True:
        try:
            logger.info(f"Trying Deriv with websocket-client: {DERIV_URL}")
            ws = websocket.create_connection(
                DERIV_URL,
                header=[
                    "Origin: https://app.deriv.com",
                    "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                ],
                timeout=15,
            )
            if DERIV_TOKEN:
                ws.send(json.dumps({"authorize": DERIV_TOKEN}))
                auth = ws.recv()
                logger.info(f"Deriv auth OK: {auth[:150]}")
            ws.send(json.dumps({"ticks": "R_100"}))
            logger.info("Connected to Deriv - listening for R_100")
            while True:
                msg = ws.recv()
                data = json.loads(msg)
                if "tick" in data:
                    latest_price["R_100"] = float(data["tick"]["quote"])
                    latest_price["source"] = "deriv-live"
        except Exception as e:
            logger.error(f"Deriv failed: {e} - retry in 5s, using fallback price")
            # Fallback so /signal still works even if Deriv blocks Render
            if latest_price["R_100"] == 0:
                latest_price["R_100"] = 1250.0
                latest_price["source"] = "fallback"
            time.sleep(5)

threading.Thread(target=deriv_thread, daemon=True).start()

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
    src = latest_price["source"]
    await update.message.reply_text(f"📊 *Volatility 100:* `{p}`\nSource: {src}", parse_mode="Markdown")

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = latest_price["R_100"]
    # Small random walk for fallback so signals change
    if latest_price["source"] == "fallback":
        p = p + random.uniform(-2, 2)
        latest_price["R_100"] = round(p, 2)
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
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price))
    app.add_handler(CommandHandler("signal", signal))
    logger.info("Godson Signals Bot Started...")
    await app.initialize()
    await app.start()
    try:
        await app.bot.delete_webhook(drop_pending_updates=True)
    except Exception:
        pass
    await app.updater.start_polling(drop_pending_updates=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
