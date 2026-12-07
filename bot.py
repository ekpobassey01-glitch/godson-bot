import os, threading, time, asyncio, json
from http.server import BaseHTTPRequestHandler, HTTPServer
import websocket
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes

TOKEN = os.environ.get("TOKEN")
DERIV_TOKEN = os.environ.get("DERIV_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")

# % Risk Rules
RISK_PCT = 0.01  # 1% of balance
MAX_OPEN = 2
open_trades = 0

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
        def log_message(self, *a): pass
    threading.Thread(target=HTTPServer(("0.0.0.0", port), H).serve_forever, daemon=True).start()

# ============ YOUR OLD COPY BOT - KEEP THIS ============
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("About Me 👤", callback_data="about")],
        [InlineKeyboardButton("My Services 🛠️", callback_data="services")],
        [InlineKeyboardButton("Signals 📊", callback_data="signals")],
        [InlineKeyboardButton("Contact Me 📩", callback_data="contact")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "Welcome to Godson Bot 👇\nChoose an option:",
        reply_markup=reply_markup
    )

async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "about":
        await query.edit_message_text(
            "👤 About Me\n\nI'm Godson — I build Telegram Bots, Websites & Copywriting that help businesses grow.\n\nTap /start to go back.",
        )
    elif query.data == "services":
        await query.edit_message_text(
            "🛠️ My Services\n\n1. Telegram Bots\n2. Websites\n3. Copywriting\n4. Trading Signals - 1% risk per trade\n\nTap /start to go back.",
        )
    elif query.data == "signals":
        await query.edit_message_text(
            "📊 Trading Signals\n\nYou will receive signals here for:\nV75, Boom 1000, Crash 1000, BTC/USD, ETH/USD\n\nRisk: 1% of YOUR balance\n- $100 → risk $1 → 0.01 lot\n- $500 → risk $5 → 0.05 lot\n- $1,000 → risk $10 → 0.10 lot\n\nHold: 1-3 days. Max 2 trades open.\n\nTap /start to go back.",
        )
    elif query.data == "contact":
        await query.edit_message_text(
            "📩 Contact Me\n\nTelegram: @GodsonBas\n\nTap /start to go back.",
        )

# ============ NEW SIGNAL PART ============
def get_candles(symbol):
    ws = websocket.create_connection("wss://ws.derivws.com/websockets/v3?app_id=1089")
    if DERIV_TOKEN:
        ws.send(json.dumps({"authorize": DERIV_TOKEN}))
        ws.recv()
    ws.send(json.dumps({"ticks_history": symbol, "end": "latest", "count": 100, "style": "candles", "granularity": 300}))
    data = json.loads(ws.recv())
    ws.close()
    return data.get("candles", [])

def ema(prices, period):
    k = 2 / (period + 1)
    e = prices[0]
    for p in prices[1:]:
        e = p * k + e * (1 - k)
    return e

def rsi(prices, period=14):
    gains, losses = [], []
    for i in range(1, len(prices)):
        d = prices[i] - prices[i-1]
        gains.append(max(d, 0)); losses.append(max(-d, 0))
    if len(gains) < period: return 50
    avg_g = sum(gains[-period:]) / period
    avg_l = sum(losses[-period:]) / period
    if avg_l == 0: return 100
    rs = avg_g / avg_l
    return 100 - (100 / (1 + rs))

SYMBOLS = {
    "V75": "R_75",
    "BOOM 1000": "BOOM1000",
    "CRASH 1000": "CRASH1000",
    "BTC/USD": "BTCUSD",
    "ETH/USD": "ETHUSD",
}

async def send_signal(app, symbol, direction, entry, sl, tp, reason):
    global open_trades
    if open_trades >= MAX_OPEN:
        return
    open_trades += 1
    msg = f"""📊 {symbol} - {direction} (SWING)

Entry: {entry}
SL: {sl} | TP: {tp}

Risk: 1% of YOUR balance
- $100 → risk $1 → 0.01 lot
- $500 → risk $5 → 0.05 lot
- $1,000 → risk $10 → 0.10 lot
- $5,000 → risk $50 → 0.50 lot

Reason: {reason}
Hold: 1-3 days. Max 2 trades open."""
    # Send to CHAT_ID if you set it, else skip
    if CHAT_ID:
        try:
            await app.bot.send_message(chat_id=CHAT_ID, text=msg)
        except Exception as e:
            print(f"Send failed: {e}")

def check_all(app):
    for name, deriv_symbol in SYMBOLS.items():
        try:
            candles = get_candles(deriv_symbol)
            if len(candles) < 50: continue
            closes = [c["close"] for c in candles]
            entry = closes[-1]
            e50 = ema(closes, 50)
            r = rsi(closes)

            if name in ["V75", "BTC/USD", "ETH/USD"]:
                if entry > e50 and 40 < r < 60:
                    sl = min(closes[-20:]) * 0.999
                    risk = entry - sl
                    tp = entry + (risk * 3)
                    asyncio.run(send_signal(app, name, "BUY", round(entry, 2), round(sl, 2), round(tp, 2), f"Uptrend + Pullback, RSI {round(r,1)}"))
                elif entry < e50 and 40 < r < 60:
                    sl = max(closes[-20:]) * 1.001
                    risk = sl - entry
                    tp = entry - (risk * 3)
                    asyncio.run(send_signal(app, name, "SELL", round(entry, 2), round(sl, 2), round(tp, 2), f"Downtrend + Pullback, RSI {round(r,1)}"))

            if "BOOM" in name:
                last_range = candles[-1]["high"] - candles[-1]["low"]
                avg_range = sum([c["high"]-c["low"] for c in candles[-20:]]) / 20
                if last_range > avg_range * 3:
                    asyncio.run(send_signal(app, name, "BUY", round(entry, 2), round(entry*0.998, 2), round(entry*1.006, 2), "Spike happened, trading pullback AFTER spike"))
            if "CRASH" in name:
                last_range = candles[-1]["high"] - candles[-1]["low"]
                avg_range = sum([c["high"]-c["low"] for c in candles[-20:]]) / 20
                if last_range > avg_range * 3:
                    asyncio.run(send_signal(app, name, "SELL", round(entry, 2), round(entry*1.002, 2), round(entry*0.994, 2), "Spike happened, trading pullback AFTER spike"))
        except Exception as e:
            print(f"Error {name}: {e}")

async def signal_loop(app):
    while True:
        await asyncio.to_thread(check_all, app)
        await asyncio.sleep(300)  # every 5 mins

async def main():
    keep_alive()
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button))
    # Start signal loop in background
    asyncio.create_task(signal_loop(app))
    print("Bot running - Copy + Signals, % risk...")
    await app.run_polling()

if __name__ == "__main__":
    asyncio.run(main())
