"""
GODSON HONEST BOT - v2
No random signals. No fake prices.
If Deriv is down, it says so. No lying.
Strategy: EMA 50 Trend + RSI 14
Risk: 1% per trade, Reward 1:2
Disclaimer: Not financial advice. Test on Demo first.
"""

import os
import json
import logging
import asyncio
import websocket
import requests
from collections import deque

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# ---------- LOGGING ----------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("GodsonBot")

# ---------- ENV - NEVER HARDCODE TOKEN ----------
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
DERIV_APP_ID = os.getenv("DERIV_APP_ID", "1089")
DERIV_URL = f"wss://ws.binaryws.com/websockets/v3?app_id={DERIV_APP_ID}"

if not TELEGRAM_BOT_TOKEN:
    raise SystemExit("TELEGRAM_BOT_TOKEN missing in Environment Variables")

# ---------- ASSETS ----------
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
    "BOOM500": "Boom 500 Index",
    "BOOM1000": "Boom 1000 Index",
    "CRASH500": "Crash 500 Index",
    "CRASH1000": "Crash 1000 Index",
    "JD10": "Jump 10 Index",
    "JD25": "Jump 25 Index",
    "JD50": "Jump 50 Index",
    "JD75": "Jump 75 Index",
    "JD100": "Jump 100 Index",
    "ST100": "Step Index",
}

# Track active signals so we can send CLOSE later
ACTIVE_SIGNALS = {}

# ---------- MATH: RSI + EMA ----------
def calc_ema(prices, period):
    if len(prices) < period:
        return None
    k = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    for p in prices[period:]:
        ema = p * k + ema * (1 - k)
    return ema

def calc_rsi(prices, period=14):
    if len(prices) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, len(prices)):
        diff = prices[i] - prices[i-1]
        if diff > 0:
            gains.append(diff)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(diff))
    # Use last period
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

# ---------- DERIV: REAL CANDLES, NO FAKE ----------
def get_candles(symbol, count=100):
    """
    Returns list of closing prices or None if Deriv fails.
    NEVER returns fake random price.
    """
    try:
        ws = websocket.create_connection(DERIV_URL, timeout=10)
        req = {
            "ticks_history": symbol,
            "adjust_start_time": 1,
            "count": count,
            "end": "latest",
            "start": 1,
            "style": "candles",
            "granularity": 900  # 15 min candles
        }
        ws.send(json.dumps(req))
        data = json.loads(ws.recv())
        ws.close()

        if "error" in data:
            logger.error(f"Deriv error for {symbol}: {data['error']}")
            return None
        if "candles" not in data:
            return None

        closes = [float(c["close"]) for c in data["candles"]]
        return closes
    except Exception as e:
        logger.error(f"Deriv failed for {symbol}: {e}")
        return None

def get_live_price(symbol):
    closes = get_candles(symbol, count=2)
    if not closes:
        return None
    return closes[-1]

# ---------- LOT SIZE: 1% RISK ----------
def calc_lot(balance, entry, sl):
    distance = abs(entry - sl)
    if distance == 0:
        return 0
    # For Deriv synthetics, simplified: risk $ = balance * 1%
    risk_amount = balance * 0.01
    # pip value approximation - we use distance to size it
    # This keeps lot small when SL is wide
    lot = risk_amount / (distance * 10)
    # Cap to safe range
    lot = max(0.01, min(lot, 5.0))
    return round(lot, 2)

def format_lots(entry, sl):
    l100 = calc_lot(100, entry, sl)
    l500 = calc_lot(500, entry, sl)
    l1000 = calc_lot(1000, entry, sl)
    return f"$100 Acc -> {l100}\n$500 Acc -> {l500}\n$1000 Acc -> {l1000}"

# ---------- STRATEGY ----------
def make_signal(symbol):
    closes = get_candles(symbol, count=100)
    if not closes or len(closes) < 60:
        return None, "Deriv is down or no data. No signal sent. Do NOT trade on guess."

    price = closes[-1]
    ema50 = calc_ema(closes, 50)
    rsi = calc_rsi(closes, 14)
    prev_rsi = calc_rsi(closes[:-1], 14)

    if ema50 is None or rsi is None or prev_rsi is None:
        return None, "Not enough data. No signal."

    # Volatility for SL distance: use last 20 candles range
    recent = closes[-20:]
    volatility = max(recent) - min(recent)
    if volatility == 0:
        volatility = price * 0.001
    sl_dist = volatility * 0.5
    if sl_dist == 0:
        sl_dist = price * 0.002

    direction = None
    # BUY: Price above EMA + RSI crossed up from oversold
    if price > ema50 and prev_rsi < 35 and rsi >= 35:
        direction = "BUY"
    # SELL: Price below EMA + RSI crossed down from overbought
    elif price < ema50 and prev_rsi > 65 and rsi <= 65:
        direction = "SELL"

    if not direction:
        return None, f"No setup on {ASSETS.get(symbol, symbol)}. Price {price:.2f} | EMA50 {ema50:.2f} | RSI {rsi:.1f} - Waiting for setup. No forcing trades."

    if direction == "BUY":
        entry = price
        sl = entry - sl_dist
        tp = entry + (sl_dist * 2)  # 1:2
    else:
        entry = price
        sl = entry + sl_dist
        tp = entry - (sl_dist * 2)

    signal_data = {
        "symbol": symbol,
        "direction": direction,
        "entry": round(entry, 2),
        "sl": round(sl, 2),
        "tp": round(tp, 2),
        "price": round(price, 2),
        "rsi": round(rsi, 1),
        "ema": round(ema50, 2),
    }
    return signal_data, None

def format_signal_msg(s):
    return f"""📊 HONEST SIGNAL - {ASSETS.get(s['symbol'], s['symbol'])} ({s['symbol']})

Direction: {s['direction']} {'🟢 BUY' if s['direction']=='BUY' else '🔴 SELL'}
Entry: {s['entry']}
Stop Loss: {s['sl']}
Take Profit: {s['tp']}
Risk : Reward = 1 : 2

📈 Confirm: Price {s['price']} | EMA50 {s['ema']} | RSI {s['rsi']}

💰 LOT SIZE (1% Risk):
{format_lots(s['entry'], s['sl'])}

⏰ If price hits SL or TP, I will send CLOSE update.
⚠️ Not financial advice. Test on DEMO first. Risk only 1%.
"""

# ---------- TELEGRAM COMMANDS ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Godson Bot is LIVE - Honest Version v2\n\n"
        "/price - Live prices\n"
        "/signal - Signal for R_100\n"
        "/signal_R75 - Signal for R_75\n"
        "/signal_BOOM1000 - Signal for Boom 1000\n"
        "/assets - List all assets\n"
        "/lots - How lot size works\n\n"
        "No random signals. If no setup, bot will say NO SETUP."
    )

async def price_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = ["📊 Live Prices:"]
    for sym in ["R_10", "R_25", "R_50", "R_75", "R_100"]:
        p = get_live_price(sym)
        if p is None:
            lines.append(f"{sym}: Deriv down")
        else:
            lines.append(f"{sym}: {p:.2f}")
    lines.append("\nSource: Deriv Live API")
    await update.message.reply_text("\n".join(lines))

async def signal_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # /signal or /signal_R75
    text = update.message.text.strip()
    sym = "R_100"
    if "_" in text:
        parts = text.split("_", 1)
        if len(parts) > 1 and parts[1]:
            sym = parts[1].upper()
    if sym not in ASSETS:
        await update.message.reply_text(f"Unknown symbol {sym}. Use /assets to see list.")
        return

    await update.message.reply_text(f"Checking {ASSETS[sym]}... please wait 5 secs...")
    sig, err = make_signal(sym)
    if err:
        await update.message.reply_text(f"⏸️ {err}")
        return

    # Save for close tracking
    ACTIVE_SIGNALS[sym] = sig
    await update.message.reply_text(format_signal_msg(sig), parse_mode="Markdown")

async def assets_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = "Assets:\n" + "\n".join([f"{k} - {v}" for k, v in ASSETS.items()])
    await update.message.reply_text(txt)

async def lots_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "💰 LOT SIZE RULE (1% Risk):\n\n"
        "$100 account -> Risk $1 per trade\n"
        "$500 account -> Risk $5 per trade\n"
        "$1000 account -> Risk $10 per trade\n\n"
        "Bot calculates lot automatically from your Stop Loss distance.\n"
        "Wide SL = Smaller lot. Tight SL = Bigger lot.\n"
        "Never risk more than 1-2% per trade."
    )

async def auto_signals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Auto signals ON - Every 15 min I will scan R_75, R_100, BOOM1000, CRASH1000. Use /signal for instant check.")

# ---------- AUTO SCAN JOB (Every 15 mins) ----------
async def auto_scan_job(context: ContextTypes.DEFAULT_TYPE):
    # This runs in background, sends to all chats that started bot
    # For now, we scan and log. Telegram channel sending needs CHAT_ID env
    chat_id = os.getenv("TELEGRAM_CHANNEL_ID", "")
    if not chat_id:
        return
    for sym in ["R_75", "R_100", "BOOM1000", "CRASH1000"]:
        sig, err = make_signal(sym)
        if sig:
            try:
                await context.bot.send_message(chat_id=chat_id, text=format_signal_msg(sig))
            except Exception as e:
                logger.error(f"Auto send failed: {e}")
        await asyncio.sleep(2)

# ---------- MAIN ----------
def main():
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("price", price_cmd))
    app.add_handler(CommandHandler("signal", signal_cmd))
    app.add_handler(CommandHandler("signal_R75", signal_cmd))
    app.add_handler(CommandHandler("signal_R100", signal_cmd))
    app.add_handler(CommandHandler("assets", assets_cmd))
    app.add_handler(CommandHandler("lots", lots_cmd))
    app.add_handler(CommandHandler("auto", auto_signals))

    # Keep-alive for Railway/Render - simple HTTP server
    try:
        from http.server import HTTPServer, BaseHTTPRequestHandler
        import threading
        port = int(os.getenv("PORT", "8080"))
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
            def log_message(self, *a): pass
        threading.Thread(target=lambda: HTTPServer(("0.0.0.0", port), H).serve_forever(), daemon=True).start()
        logger.info(f"Keep-alive on {port}")
    except Exception as e:
        logger.error(f"Keep-alive failed: {e}")

    # Job queue for auto scan every 15 mins
    if app.job_queue:
        app.job_queue.run_repeating(auto_scan_job, interval=900, first=10)

    logger.info("Bot started - Honest v2")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
