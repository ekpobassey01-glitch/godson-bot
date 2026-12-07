import os
import asyncio
import threading
import json
import logging
import time
import random
from http.server import BaseHTTPRequestHandler, HTTPServer

import websocket
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GodsonBot")

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
DERIV_TOKEN = os.environ.get("DERIV_TOKEN")

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN is missing in Render!")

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

latest_price = {"R_100": 1250.0, "source": "fallback"}
DERIV_URL = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

def deriv_thread():
    while True:
        try:
            logger.info("Trying Deriv plain connection...")
            ws = websocket.create_connection(DERIV_URL, timeout=15)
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
            logger.error(f"Deriv failed, using fallback: {e}")
            time.sleep(10)

threading.Thread(target=deriv_thread, daemon=True).start()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Welcome to Godson Signals Bot\n\n"
        "Commands:\n"
        "/start - Show this menu\n"
        "/price - Get live Volatility 100 price\n"
        "/signal - Get a signal\n\n"
        "Bot is Live ✅"
    )

async def price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = latest_price["R_100"]
    src = latest_price["source"]
    await update.message.reply_text(f"📊 Volatility 100: {p}\nSource: {src}")

async def signal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        logger.info("SIGNAL command received")
        p = float(latest_price["R_100"])
        if latest_price["source"] == "fallback":
            p = round(p + random.uniform(-2, 2), 2)
            latest_price["R_100"] = p
        # Simple logic: even = CALL, odd = PUT
        direction = "CALL UP" if int(p) % 2 == 0 else "PUT DOWN"
        msg = (
            "🎯 GODSON SIGNAL\n\n"
            f"Asset: Volatility 100 (R_100)\n"
            f"Price: {p}\n"
            f"Direction: {direction}\n"
            f"Duration: 1 min"
        )
        await update.message.reply_text(msg)
        logger.info(f"Signal sent: {direction} at {p}")
    except Exception as e:
        logger.error(f"Signal handler crashed: {e}")
        await update.message.reply_text("⚠️ Signal error, try again. Error logged.")

async def main():
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price))
    app.add_handler(CommandHandler("signal", signal_cmd))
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
