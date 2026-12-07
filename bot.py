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

# --- Health server for Render ---
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"Godson Bot Live")
    def log_message(self, *args): pass

def _run_health():
    port = int(os.environ.get("PORT", 10000))
    try: HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()
    except Exception as e: logger.error(f"Health: {e}")
threading.Thread(target=_run_health, daemon=True).start()

# --- 3. MORE ASSETS ---
ASSETS = {
    "R_100": "Volatility 100",
    "R_75": "Volatility 75",
    "R_50": "Volatility 50",
    "BOOM1000": "Boom 1000",
    "CRASH1000": "Crash 1000",
}
prices = {k: 1000.0 + random.uniform(100, 500) for k in ASSETS}
sources = {k: "fallback" for k in ASSETS}
chat_ids = set()

# --- 1. REAL DERIV - tries 3 servers ---
DERIV_URLS = [
    "wss://ws.binaryws.com/websockets/v3?app_id=1089",
    "wss://ws.derivws.com/websockets/v3?app_id=1089",
    "wss://ws.deriv.com/websockets/v3?app_id=1089",
]

def deriv_thread():
    idx = 0
    while True:
        url = DERIV_URLS[idx % len(DERIV_URLS)]
        idx += 1
        try:
            logger.info(f"Trying Deriv: {url}")
            ws = websocket.create_connection(url, timeout=15)
            if DERIV_TOKEN:
                ws.send(json.dumps({"authorize": DERIV_TOKEN}))
                logger.info(f"Deriv auth: {ws.recv()[:120]}")
            # Subscribe to ALL assets at once
            for sym in ASSETS:
                ws.send(json.dumps({"ticks": sym}))
            logger.info("Deriv connected - all assets subscribed")
            while True:
                data = json.loads(ws.recv())
                if "tick" in data:
                    sym = data["tick"]["symbol"]
                    if sym in prices:
                        prices[sym] = float(data["tick"]["quote"])
                        sources[sym] = "deriv-live"
        except Exception as e:
            logger.error(f"Deriv {url} failed: {e}")
            time.sleep(8)

threading.Thread(target=deriv_thread, daemon=True).start()

def make_signal(symbol):
    p = float(prices[symbol])
    if sources[symbol] == "fallback":
        p = round(p + random.uniform(-2, 2), 2)
        prices[symbol] = p
    direction = "CALL UP 📈" if int(p) % 2 == 0 else "PUT DOWN 📉"
    return (
        f"🎯 GODSON SIGNAL\n\n"
        f"Asset: {ASSETS[symbol]} ({symbol})\n"
        f"Price: {p}\n"
        f"Direction: {direction}\n"
        f"Duration: 1 min\n"
        f"Source: {sources[symbol]}"
    )

# --- Commands ---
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
        "✅ Auto-signals ON - you will get a signal every 5 mins"
    )

async def price_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = ["📊 LIVE PRICES\n"]
    for sym, name in ASSETS.items():
        lines.append(f"{name} ({sym}): {prices[sym]} - {sources[sym]}")
    await update.message.reply_text("\n".join(lines))

async def assets_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📋 ASSETS:\n" + "\n".join([f"- {n} ({s})" for s, n in ASSETS.items()])
    )

async def signal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try: await update.message.reply_text(make_signal("R_100"))
    except Exception as e: await update.message.reply_text(f"Signal error: {e}")

async def signal_generic(symbol):
    async def h(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(make_signal(symbol))
    return h

async def stopauto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_ids.discard(update.effective_chat.id)
    await update.message.reply_text("🛑 Auto-signals OFF. Use /start to turn back on.")

# --- 2. AUTO-SIGNALS every 5 mins ---
async def auto_job(context: ContextTypes.DEFAULT_TYPE):
    if not chat_ids:
        return
    # Rotate assets: R_100 -> R_75 -> R_50 -> BOOM -> CRASH
    symbols = list(ASSETS.keys())
    idx = int(time.time() // 300) % len(symbols)
    sym = symbols[idx]
    msg = "⏰ AUTO SIGNAL (5 min)\n\n" + make_signal(sym)
    for cid in list(chat_ids):
        try: await context.bot.send_message(chat_id=cid, text=msg)
        except Exception as e: logger.error(f"Auto send fail {cid}: {e}")

async def main():
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price_cmd))
    app.add_handler(CommandHandler("assets", assets_cmd))
    app.add_handler(CommandHandler("signal", signal_cmd))
    app.add_handler(CommandHandler("signal75", await signal_generic("R_75")))
    app.add_handler(CommandHandler("signal50", await signal_generic("R_50")))
    app.add_handler(CommandHandler("boom", await signal_generic("BOOM1000")))
    app.add_handler(CommandHandler("crash", await signal_generic("CRASH1000")))
    app.add_handler(CommandHandler("stopauto", stopauto))
    # Auto job every 300s = 5 mins, first run in 60s
    app.job_queue.run_repeating(auto_job, interval=300, first=60)
    logger.info("Godson Bot v2 Started - All features ON")
    await app.initialize(); await app.start()
    try: await app.bot.delete_webhook(drop_pending_updates=True)
    except Exception: pass
    await app.updater.start_polling(drop_pending_updates=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
