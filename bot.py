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
    raise SystemExit("TELEGRAM_BOT_TOKEN missing!")

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"Godson Bot Live")
    def log_message(self, *args): pass

def _run_health():
    port = int(os.environ.get("PORT", 10000))
    try: HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()
    except Exception as e: logger.error(f"Health: {e}")
threading.Thread(target=_run_health, daemon=True).start()

ASSETS = {
    "R_100": "Volatility 100",
    "R_75": "Volatility 75",
    "R_50": "Volatility 50",
    "BOOM1000": "Boom 1000",
    "CRASH1000": "Crash 1000",
}
prices = {k: round(1000.0 + random.uniform(100, 500), 2) for k in ASSETS}
sources = {k: "fallback" for k in ASSETS}
chat_ids = set()
app_ref = None

# PROXY FIRST - Cloudflare -> Deriv, then direct as backup
DERIV_URLS = [
    "wss://godson-deriv-proxy.dleobassey.workers.dev",
    "wss://ws.derivws.com/websockets/v3?app_id=1089",
    "wss://ws.binaryws.com/websockets/v3?app_id=1089",
]

def deriv_thread():
    idx = 0
    while True:
        url = DERIV_URLS[idx % len(DERIV_URLS)]
        idx += 1
        try:
            logger.info(f"Trying Deriv via: {url}")
            ws = websocket.create_connection(
                url, timeout=15,
                header=["User-Agent: Mozilla/5.0", "Origin: https://app.deriv.com"]
            )
            if DERIV_TOKEN:
                ws.send(json.dumps({"authorize": DERIV_TOKEN}))
                logger.info(f"Deriv auth: {ws.recv()[:120]}")
            for sym in ASSETS:
                ws.send(json.dumps({"ticks": sym}))
            logger.info("Deriv connected - all assets")
            while True:
                data = json.loads(ws.recv())
                if "tick" in data:
                    sym = data["tick"]["symbol"]
                    if sym in prices:
                        prices[sym] = round(float(data["tick"]["quote"]), 2)
                        sources[sym] = "deriv-live"
        except Exception as e:
            logger.error(f"Deriv {url} failed: {e}")
            time.sleep(8)

threading.Thread(target=deriv_thread, daemon=True).start()

def make_signal(symbol):
    p = round(float(prices[symbol]), 2)
    if sources[symbol] == "fallback":
        p = round(p + random.uniform(-2, 2), 2)
        prices[symbol] = p
    direction = "CALL UP" if int(p) % 2 == 0 else "PUT DOWN"
    return (
        f"🎯 GODSON SIGNAL\n\n"
        f"Asset: {ASSETS[symbol]} ({symbol})\n"
        f"Price: {p}\n"
        f"Direction: {direction}\n"
        f"Duration: 1 min\n"
        f"Source: {sources[symbol]}"
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_ids.add(update.effective_chat.id)
    await update.message.reply_text(
        "👋 Welcome to Godson Signals Bot\n\n"
        "Commands:\n"
        "/start - Menu + turn ON auto-signals\n"
        "/price - All live prices\n"
        "/signal - Signal for R_100\n"
        "/signal75 - Signal for R_75\n"
        "/signal50 - Signal for R_50\n"
        "/boom - Signal for Boom 1000\n"
        "/crash - Signal for Crash 1000\n"
        "/assets - List assets\n"
        "/stopauto - Stop auto-signals\n\n"
        "✅ Auto-signals ON - signal every 5 mins"
    )

async def price_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = ["📊 LIVE PRICES\n"]
    for sym, name in ASSETS.items():
        lines.append(f"{name} ({sym}): {round(float(prices[sym]), 2)} - {sources[sym]}")
    await update.message.reply_text("\n".join(lines))

async def assets_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📋 ASSETS:\n" + "\n".join([f"- {n} ({s})" for s, n in ASSETS.items()])
    )

async def signal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try: await update.message.reply_text(make_signal("R_100"))
    except Exception as e: await update.message.reply_text(f"Signal error: {e}")

def make_handler(symbol):
    async def h(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(make_signal(symbol))
    return h

async def stopauto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_ids.discard(update.effective_chat.id)
    await update.message.reply_text("🛑 Auto-signals OFF. Use /start to turn back on.")

async def auto_loop():
    await asyncio.sleep(60)
    counter = 0
    symbols = list(ASSETS.keys())
    while True:
        try:
            if chat_ids and app_ref:
                sym = symbols[counter % len(symbols)]
                counter += 1
                msg = "⏰ AUTO SIGNAL (5 min)\n\n" + make_signal(sym)
                for cid in list(chat_ids):
                    try: await app_ref.bot.send_message(chat_id=cid, text=msg)
                    except Exception as e: logger.error(f"Auto fail {cid}: {e}")
        except Exception as e:
            logger.error(f"Auto loop error: {e}")
        await asyncio.sleep(300)

async def main():
    global app_ref
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app_ref = app
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price_cmd))
    app.add_handler(CommandHandler("assets", assets_cmd))
    app.add_handler(CommandHandler("signal", signal_cmd))
    app.add_handler(CommandHandler("signal75", make_handler("R_75")))
    app.add_handler(CommandHandler("signal50", make_handler("R_50")))
    app.add_handler(CommandHandler("boom", make_handler("BOOM1000")))
    app.add_handler(CommandHandler("crash", make_handler("CRASH1000")))
    app.add_handler(CommandHandler("stopauto", stopauto))
    logger.info("Godson Bot v2 Started - All features ON")
    await app.initialize(); await app.start()
    asyncio.create_task(auto_loop())
    try: await app.bot.delete_webhook(drop_pending_updates=True)
    except Exception: pass
    await app.updater.start_polling(drop_pending_updates=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
