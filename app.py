from fastapi import FastAPI
from fastapi.responses import JSONResponse
import ccxt

app = FastAPI()

# Try exchanges in order until one works
EXCHANGES = ["binance", "bybit", "kucoin"]

def get_exchange():
    for name in EXCHANGES:
        try:
            ex = getattr(ccxt, name)({"enableRateLimit": True, "options": {"defaultType": "spot"}})
            ex.load_markets()
            return ex, name
        except Exception:
            continue
    return None, None

ex, ex_name = get_exchange()

def atr_percent(ohlcv):
    if not ohlcv or len(ohlcv) < 30:
        return None, None
    trs = []
    for i in range(1, len(ohlcv)):
        high = float(ohlcv[i][2])
        low  = float(ohlcv[i][3])
        prev_close = float(ohlcv[i-1][4])
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    atr = sum(trs[-24:]) / 24.0
    price = float(ohlcv[-1][4])
    return (atr / price) * 100.0, price

@app.get("/")
def root():
    return {"ok": True, "exchange": ex_name, "msg": "Volatility Scout up. Try /scan"}

@app.get("/scan")
def scan(min_volume_usd: float = 5e7):
    if ex is None:
        return JSONResponse(status_code=503, content={"error": "No exchange available (Binance/Bybit/KuCoin all failed). Check internet/VPN/region."})

    try:
        markets = ex.load_markets(True)
        # Some exchanges lack a single 'fetch_tickers', handle both cases
        tickers = ex.fetch_tickers() if hasattr(ex, "fetch_tickers") else {}
    except Exception as e:
        return JSONResponse(status_code=503, content={"error": f"{ex_name} fetch failed: {type(e).__name__}: {str(e)}"})

    picks = []
    for sym, m in markets.items():
        try:
            # Only USDT spot symbols (skip margin/linear/futures suffixes)
            if not m.get("active"):
                continue
            if "/USDT" not in sym:
                continue

            # Get ticker either from bulk or per-symbol
            t = tickers.get(sym) if tickers else ex.fetch_ticker(sym)
            vol_quote = float(t.get("quoteVolume") or 0.0)
            if vol_quote < min_volume_usd:
                continue

            hi = t.get("high")
            lo = t.get("low")
            if not hi or not lo:
                continue

            # 5m candles for ATR
            ohlcv = ex.fetch_ohlcv(sym, timeframe="5m", limit=300)
            atrp, price = atr_percent(ohlcv)
            if atrp is None or price is None or price <= 0:
                continue

            rng = (float(hi) - float(lo)) / float(price) * 100.0

            # Mid-volatility band
            if 4.0 <= rng <= 12.0 and 0.12 <= atrp <= 0.40:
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
    return picks[:3] if picks else JSONResponse(status_code=204, content=[])

