import os
import time
import requests
import pandas as pd
from datetime import datetime, timezone

# --- AYARLAR ---
OKX_BASE = "https://www.okx.com"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

# --- YARDIMCILAR ---
def ts():
    return datetime.now(timezone.utc).strftime("%H:%M:%S")

def send_telegram(text: str):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print(f"[UYARI] Telegram bilgileri eksik!\n{text}")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        requests.post(url, data={'chat_id': CHAT_ID, 'text': text, 'parse_mode': 'Markdown'}, timeout=10)
    except Exception as e:
        print(f"Telegram Hatası: {e}")

def jget_okx(path, params=None):
    url = f"{OKX_BASE}{path}"
    try:
        r = requests.get(url, params=params, timeout=10)
        if r.status_code == 200:
            data = r.json()
            return data.get("data", [])
    except:
        return []

# --- SEMBOL LİSTESİ (Hacme Göre İlk 100) ---
def get_top_100():
    tickers = jget_okx("/api/v5/market/tickers", {"instType": "SPOT"})
    valid = []
    for t in tickers:
        if t['instId'].endswith("-USDT"):
            valid.append({"id": t['instId'], "vol": float(t['volCcy24h'])})
    sorted_list = sorted(valid, key=lambda x: x['vol'], reverse=True)
    return [x['id'] for x in sorted_list[:100]]

# --- TEKNİK ANALİZ (Senin Mevcut Fonksiyonların) ---
# (Buraya daha önce paylaştığın get_candles, add_indicators, detect_swings, 
# get_structure, trend_decision ve analyze fonksiyonlarını eksiksiz ekle)

# --- ANA DÖNGÜ ---
def run_scanner():
    print(f"[{ts()}] Tarama başladı...")
    symbols = get_top_100()
    report = [f"📊 *4H Trend Raporu ({ts()} UTC)*", "---"]
    found = False

    for s in symbols:
        try:
            time.sleep(0.1) # Rate limit koruması
            d = analyze(s)
            now = d["now"]["confirmed"]
            prev = d["prev"]["confirmed"]

            # Sadece Yeni Trend Değişimi Varsa
            if now and (prev is None or prev != now):
                found = True
                side = "🟢 LONG" if now == "UP" else "🔴 SHORT"
                conf = "🔥 Güçlü" if now == d["day"] else "⚠️ Zayıf"
                report.append(f"{side} #{s.split('-')[0]} ({conf})")
        except:
            continue

    if found:
        send_telegram("\n".join(report))
    else:
        print("Yeni sinyal yok.")

if __name__ == "__main__":
    # Test için bir kez çalıştır
    run_scanner()
