import os
import time
import requests
import pandas as pd
from datetime import datetime, timezone, timedelta

# --- AYARLAR ---
OKX_BASE = "https://www.okx.com"
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
SYMBOLS = [] # get_top_100 fonksiyonu ile dolacak

# --- YARDIMCILAR ---
def ts():
    return (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")

def send_telegram(text: str):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print(f"[UYARI] Telegram eksik!\n{text}")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    try:
        requests.post(url, data={'chat_id': CHAT_ID, 'text': text, 'parse_mode': 'Markdown'}, timeout=10)
    except Exception as e:
        print(f"Telegram Hatası: {e}")

# --- OKX VERİ ÇEKME ---
def jget_okx(path, params=None):
    url = f"{OKX_BASE}{path}"
    try:
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        if data.get("code") == "0": return data.get("data", [])
    except: return []
    return []

def get_top_100():
    tickers = jget_okx("/api/v5/market/tickers", {"instType": "SPOT"})
    valid = []
    for t in tickers:
        if t['instId'].endswith("-USDT"):
            valid.append({"id": t['instId'], "vol": float(t['volCcy24h'])})
    sorted_list = sorted(valid, key=lambda x: x['vol'], reverse=True)
    return [x['id'] for x in sorted_list[:100]]

def get_candles(inst, bar, limit=100):
    raw = jget_okx("/api/v5/market/candles", {"instId": inst, "bar": bar, "limit": limit})
    if not raw or len(raw) < 30: return None
    raw = list(reversed(raw))
    df = pd.DataFrame(raw, columns=['ts', 'o', 'h', 'l', 'c', 'v', 'volCcy', 'volCcyQuote', 'confirm'])
    df['close'] = df['c'].astype(float)
    df['high'] = df['h'].astype(float)
    df['low'] = df['l'].astype(float)
    df['volume'] = df['v'].astype(float)
    return df

# --- İNDİKATÖRLER ---
def add_indicators(df):
    close = df["close"]
    df["ema_fast"] = close.ewm(span=14, adjust=False).mean()
    df["ema_slow"] = close.ewm(span=28, adjust=False).mean()
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["vol_sma20"] = df["volume"].rolling(20).mean()
    df["v_ratio"] = df["volume"] / df["vol_sma20"]
    return df

def detect_swings(df, look=2):
    df["swing_high"] = False
    df["swing_low"] = False
    for i in range(look, len(df) - look):
        h, l = df["high"].iloc[i], df["low"].iloc[i]
        if all(h > df["high"].iloc[i-k] for k in range(1, look+1)) and all(h > df["high"].iloc[i+k] for k in range(1, look+1)):
            df.at[i, "swing_high"] = True
        if all(l < df["low"].iloc[i-k] for k in range(1, look+1)) and all(l < df["low"].iloc[i+k] for k in range(1, look+1)):
            df.at[i, "swing_low"] = True
    return df

def get_structure(df, idx):
    highs = [i for i in range(idx+1) if df.at[i, "swing_high"]]
    lows  = [i for i in range(idx+1) if df.at[i, "swing_low"]]
    ht = lt = None
    if len(highs) >= 2:
        ht = "HH" if df.at[highs[-1], "high"] > df.at[highs[-2], "high"] else "LH"
    if len(lows) >= 2:
        lt = "HL" if df.at[lows[-1], "low"] > df.at[lows[-2], "low"] else "LL"
    
    s_dir = "UP" if (ht == "HH" or lt == "HL") else "DOWN" if (ht == "LH" or lt == "LL") else "NEUTRAL"
    return {"dir": s_dir, "high": ht, "low": lt}

# --- KARAR MEKANİZMASI ---
def analyze(inst):
    df4 = get_candles(inst, "4H")
    df1 = get_candles(inst, "1D")
    if df4 is None or df1 is None: return None

    df4 = detect_swings(add_indicators(df4))
    df1 = add_indicators(df1)

    idx4 = len(df4) - 1
    st4 = get_structure(df4, idx4)
    
    ema4_dir = "UP" if df4.at[idx4, "ema_fast"] > df4.at[idx4, "ema_slow"] else "DOWN"
    macd4_dir = "UP" if df4.at[idx4, "macd"] > df4.at[idx4, "macd_signal"] else "DOWN"
    
    # 1D Trend Durumu (Bilgi için)
    day_trend = "UP" if df1["ema_fast"].iloc[-1] > df1["ema_slow"].iloc[-1] else "DOWN"

    # ANA ŞART: Yapı (Structure) ve EMA aynı yöndeyse sinyal VARDIR
    confirmed = st4["dir"] if st4["dir"] == ema4_dir else None
    
    # Önceki mum sinyali (Değişim kontrolü için)
    st4_prev = get_structure(df4, idx4 - 1)
    ema4_prev = "UP" if df4.at[idx4-1, "ema_fast"] > df4.at[idx4-1, "ema_slow"] else "DOWN"
    prev_confirmed = st4_prev["dir"] if st4_prev["dir"] == ema4_prev else None

    return {
        "inst": inst, "now": confirmed, "prev": prev_confirmed,
        "day": day_trend, "close": df4["close"].iloc[-1],
        "st": st4, "macd": macd4_dir, "v_ratio": df4["v_ratio"].iloc[-1]
    }

# --- TARAMA VE RAPOR ---
def run_scanner():
    print(f"[{ts()}] 4H Tarama Başladı...")
    symbols = get_top_100()
    
    for s in symbols:
        try:
            time.sleep(0.2)
            d = analyze(s)
            if not d: continue

            now, prev = d["now"], d["prev"]

            # TREND DEĞİŞİMİ KONTROLÜ (4H odaklı)
            if now and (prev != now):
                status_1d = "✅ UYUMLU" if d["day"] == now else "❌ TERS (Riskli)"
                macd_status = "✅ DESTEKLİYOR" if d["macd"] == now else "❌ DESTEKLEMİYOR"
                
                msg = (
                    f"⚠️ **YENİ SİNYAL TESPİT EDİLDİ**\n"
                    f"Sembol: #{s.split('-')[0]}\n"
                    f"Yön: {'🟢 LONG' if now == 'UP' else '🔴 SHORT'}\n"
                    f"Fiyat: {d['close']:,.4f}\n"
                    f"----------------------------\n"
                    f"📍 **ANALİZ ÖZETİ (4H)**\n"
                    f"• Yapı: {d['st']['high'] or '-'}/{d['st']['low'] or '-'}\n"
                    f"• MACD: {macd_status}\n"
                    f"• Hacim (vRatio): {d['v_ratio']:.2f}\n\n"
                    f"📅 **1D TREND DURUMU**\n"
                    f"• Günlük Trend: {status_1d}\n"
                    f"----------------------------\n"
                    f"💡 _4H trend değiştiği için bildirim gönderilmiştir._"
                )
                send_telegram(msg)
                print(f"[BİLGİ] {s} için sinyal gönderildi.")
        except Exception as e:
            continue

if __name__ == "__main__":
    run_scanner()
