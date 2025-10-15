from fastapi import FastAPI
from fastapi.responses import JSONResponse
import ccxt
import requests

from fastapi.openapi.utils import get_openapi

app = FastAPI()

@app.get("/")
def root():
    return {"ok": True, "exchange": "kucoin", "msg": "Volatility Scout up. Try /scan"}

@app.get("/scan", summary="Scan", description="Find moderate-volatility coins for 0.5-1 % daily grid targets.")
def scan(min_volume_usd: float = 20000000):
    # your logic here
    return {"result": "test"}  # placeholder

# 👇 ADD THIS to inject the servers block
def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title="Volatility Scout",
        version="1.0.0",
        description="Scans crypto pairs for grid bot conditions",
        routes=app.routes,
    )
    openapi_schema["servers"] = [
        {"url": "https://your-render-url.onrender.com"}  # replace with your actual deployed URL
    ]
    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi




# Telegram alert setup
BOT_TOKEN = "8334105612:AAGgWu9asW896bMLtpP4Hq7kWs19p8_tdmc"
CHAT_ID = "6216215692"  # your Telegram chat ID

def alert(message: str):
    """Send a Telegram message"""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": message}
    try:
        requests.post(url, data=payload, timeout=5)
    except Exception:
        pass


# --- Exchange setup ---
EXCHANGES = ["binance", "bybit", "kucoin"]

def get_exchange():
    """Try several exchanges until one works"""
    for name in EXCHANGES:
        try:
            ex = getattr(ccxt, name)({"enableRateLimit": True, "options": {"defaultType": "spot"}})
            ex.load_markets()
            return ex, name
        except Exception:
            continue
    return None, None

ex, ex_name = get_exchange()


# --- Utility: ATR percentage ---
def atr_percent(ohlcv):
    if not ohlcv or len(ohlcv) < 30:
        return None, None
    trs = []
    for i in range(1, len(ohlcv)):
        high = float(ohlcv[i][2])
        low = float(ohlcv[i][3])
        prev_close = float(ohlcv[i - 1][4])
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    atr = sum(trs[-24:]) / 24.0
    price = float(ohlcv[-1][4])
    return (atr / price) * 100.0, price


@app.get("/")
def root():
    return {"ok": True, "exchange": ex_name, "msg": "Volatility Scout up. Try /scan"}


@app.get("/scan")
def scan(min_volume_usd: float = 2e7):
    """Find moderate-volatility coins for 0.5-1 % daily grid targets."""
    if ex is None:
        return JSONResponse(status_code=503, content={"error": "No exchange available"})

    try:
        markets = ex.load_markets(True)
        tickers = ex.fetch_tickers() if hasattr(ex, "fetch_tickers") else {}
    except Exception as e:
        return JSONResponse(status_code=503, content={"error": f"{ex_name} fetch failed: {type(e).__name__}: {str(e)}"})

    picks = []
    for sym, m in markets.items():
        try:
            if not m.get("active") or "/USDT" not in sym:
                continue
            t = tickers.get(sym) if tickers else ex.fetch_ticker(sym)
            vol_quote = float(t.get("quoteVolume") or 0.0)
            if vol_quote < min_volume_usd:
                continue

            hi = t.get("high")
            lo = t.get("low")
            if not hi or not lo:
                continue

            ohlcv = ex.fetch_ohlcv(sym, timeframe="5m", limit=300)
            atrp, price = atr_percent(ohlcv)
            if atrp is None or price is None or price <= 0:
                continue

            rng = (float(hi) - float(lo)) / float(price) * 100.0

            # Moderate “1 %-target” filters
            if 2.0 <= rng <= 8.0 and 0.08 <= atrp <= 0.35:
                score = 0.6 * atrp + 0.4 * rng
                picks.append({
                    "symbol": sym,
                    "exchange": ex_name,
                    "price": round(float(price), 6),
                    "atrp": round(float(atrp), 3),
                    "range": round(float(rng), 2),
                    "volume_usd": round(float(vol_quote), 0),
                    "score": round(float(score), 3)
                })
        except ccxt.NetworkError:
            continue
        except Exception:
            continue

    picks.sort(key=lambda x: (x["score"], x["volume_usd"]), reverse=True)

    # --- Telegram alert ---
    if picks:
        top = picks[0]
        alert(
            f"📊 {top['symbol']} on {top['exchange']} | Range {top['range']}% | "
            f"ATR {top['atrp']}% | Price {top['price']}"
        )

    return picks[:3]
