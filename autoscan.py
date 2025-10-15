import time
import requests

# your local or Render URL
API_URL = "http://127.0.0.1:8000/scan"

# Telegram credentials
BOT_TOKEN = "8334105612:AAGgWu9asW896bMLtpP4Hq7kWs19p8_tdmc"
CHAT_ID = "6216215692"

def send_message(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, data={"chat_id": CHAT_ID, "text": text}, timeout=5)
    except Exception:
        pass

last_symbols = set()

while True:
    try:
        r = requests.get(API_URL, timeout=30)
        if r.status_code == 200:
            data = r.json()
            if data:
                current = {d["symbol"] for d in data}
                new = current - last_symbols
                if new:
                    msg = "🕒 Auto-scan found new setups:\n" + "\n".join(sorted(new))
                    send_message(msg)
                last_symbols = current
        else:
            send_message(f"⚠️ Scan error: {r.status_code}")
    except Exception as e:
        send_message(f"⚠️ Auto-scan exception: {type(e).__name__}")

    # wait 15 minutes
    time.sleep(900)
