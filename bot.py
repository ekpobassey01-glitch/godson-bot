import os
import asyncio
import json
import logging
import websockets
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
DERIV_TOKEN = os.getenv("DERIV_TOKEN")

# Deriv WebSocket
DERIV_WS = "wss://ws.derivws.com/websockets/v3?app_id=1089"

async def get_balance():
    try:
        async with websockets.connect(DERIV_WS) as ws:
            await ws.send(json.dumps({"authorize": DERIV_TOKEN}))
            await ws.recv()
            await ws.send(json.dumps({"balance": 1, "subscribe": 0}))
            data = json.loads(await ws.recv())
            return data.get("balance", {}).get("balance", "Unknown")
    except Exception as e:
        logger.error(f"Balance error: {e}")
        return "Error - check DERIV_TOKEN"

async def get_signal():
    try:
        async with websockets.connect(DERIV_WS) as ws:
            await ws.send(json.dumps({"authorize": DERIV_TOKEN}))
            await ws.recv()
            await ws.send(json.dumps({"ticks": "R_100", "count": 10}))
            data = json.loads(await ws.recv())
            ticks = [t["quote"] for t in data.get("tick", {}).get("history", {}).get("prices", [])] if "history" in str(data) else []
            # Fallback: get one tick
            await ws.send(json.dumps({"ticks": "R_100"}))
            data2 = json.loads(await ws.recv())
            price = data2.get("tick", {}).get("quote", 0)
            last_digit = int(str(price).split(".")[-1][-1]) if "." in str(price) else 0
            if last_digit >= 5:
                return f"📈 SIGNAL: OVER 4\nPrice: {price}\nLast Digit: {last_digit}\nMarket: Volatility 100"
            else:
                return f"📉 SIGNAL: UNDER 5\nPrice: {price}\nLast Digit: {last_digit}\nMarket: Volatility 100"
    except Exception as e:
        logger.error(f"Signal error: {e}")
        return "Error getting signal. Check DERIV_TOKEN in Render."

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Welcome to Godson Signals Bot!\n\n"
        "Commands:\n"
        "/start - Show this menu\n"
        "/signal - Get latest signal\n"
        "/balance - Check Deriv balance\n\n"
        "Bot is LIVE ✅"
    )

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔍 Analyzing market... please wait")
    result = await get_signal()
    await update.message.reply_text(result)

async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("💰 Checking balance...")
    bal = await get_balance()
    await update.message.reply_text(f"💰 Your Deriv Balance: {bal}")

def main():
    if not TELEGRAM_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN is missing in Render!")
        return
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("signal", signal))
    app.add_handler(CommandHandler("balance", balance))
    logger.info("Godson Signals Bot Started...")
    # FIX: Use run_polling directly, no asyncio.run - this fixes the 'event loop already running' crash
    app.run_polling()

if __name__ == "__main__":
    main()
