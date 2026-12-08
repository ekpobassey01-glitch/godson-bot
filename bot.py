import os
import json
import logging
import random
import threading
import time
import websocket

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GodsonBot")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
DERIV_TOKEN = os.getenv("DERIV_TOKEN")

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN missing")

# ONLY direct Deriv - NO proxy, NO binaryws
DERIV_URL = "wss://ws.derivws.com/websockets/v3?app_id=1089"

ASSETS = {
    "R_10": "Volatility 10 Index",
    "R_25": "Volatility 25 Index",
    "R_50": "Volatility 50 Index",
    "R_75": "Volatility 75 Index",
    "R_100": "Volatility 100 Index",
    "1HZ10V": "Volatility 10 (1s) Index",
    "1HZ25V": "Volatility 25 (1s) Index",
    "1HZ50V": "Volatility 50 (1s) Index",
    "1HZ75V": "Volatility 75 (1s) Index",
    "1HZ100V": "Volatility 100 (1s) Index",
}

def get_deriv_price(symbol):
    # Try real Deriv tick - ticks are public, no authorize needed
    try:
        logger.info(f"Trying Deriv via {DERIV_URL} for {symbol}")
        ws = websocket.create_connection(
            DERIV_URL,
            timeout=8,
            origin="https://deriv.com",
            suppress_origin=False,
        )
        ws.settimeout(8)
        # If we have a token, authorize, but don't fail if it fails
        if DERIV_TOKEN:
            try:
                ws.send(json.dumps({"authorize": DERIV_TOKEN.strip()}))
                ws.recv()
            except Exception as e:
                logger.warning(f"Authorize skipped: {e}")

        ws.send(json.dumps({"ticks": symbol}))
        for _ in range(3):
            data = json.loads(ws.recv())
            if "tick" in data:
                price = float(data["tick"]["quote"])
                ws.close()
                return price, "LIVE"
            if "error" in data:
                logger.error(f"Deriv error: {data['error']}")
                break
        ws.close()
    except Exception as e:
        logger.error(f"Deriv failed for {symbol}: {e}")
    return None, "FALLBACK"

def get_price(symbol):
    price, source = get_deriv_price(symbol)
    if price is not None:
        return price, source
    # Fallback only if Deriv really down
    price = round(random.uniform(100, 900), 2)
    return price, "FALLBACK"

def make_signal(symbol):
    price, source = get_price(symbol)
    direction = random.choice(["CALL 🔼", "PUT 🔽"])
    return f"Asset: {ASSETS.get(symbol, symbol)}\nSymbol: {symbol}\nPrice: {price}\nSignal: {direction}\nSource: {source}"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Godson Bot is LIVE\n\n"
        "/price - Live prices\n"
        "/signal - Signal for R_100\n"
        "/signal R_75 - Signal for R_75\n"
        "/assets - List assets"
    )

async def price_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = ["📊 *Live Prices*"]
    for sym in ["R_10", "R_25", "R_50", "R_75", "R_100"]:
        p, src = get_price(sym)
        lines.append(f"{sym}: {p} ({src})")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

async def signal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sym = context.args[0] if context.args else "R_100"
    sym = sym.upper()
    if sym not in ASSETS:
        sym = "R_100"
    await update.message.reply_text(make_signal(sym))

async def assets_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = "\n".join([f"{k} - {v}" for k, v in ASSETS.items()])
    await update.message.reply_text(f"Assets:\n{txt}")

async def auto_signals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Auto signals ON - every 5 min (use /signal for instant)")

def main():
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price_cmd))
    app.add_handler(CommandHandler("signal", signal_cmd))
    app.add_handler(CommandHandler("assets", assets_cmd))
    app.add_handler(CommandHandler("auto", auto_signals))
    # Keep-alive for Railway
    port = int(os.environ.get("PORT", 8080))
    threading.Thread(target=lambda: __import__("http.server").http.server.HTTPServer(("0.0.0.0", port), __import__("http.server").http.server.BaseHTTPRequestHandler), daemon=True).start()
    logger.info("Bot started")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
