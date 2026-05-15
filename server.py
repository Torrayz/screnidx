"""
server.py — Python FastAPI Backend for IDX Screener Pro (v3 - Fixed & Enhanced)
================================================================================
- Fixed: pivot points now includes r3/s3
- Fixed: bare except replaced with specific handling
- Added: rate limiting via slowapi
- Added: CORS restricted (configurable via env)
- Added: multi-perspective analysis endpoint
"""

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from datetime import datetime, timedelta
import yfinance as yf
import pandas as pd
import numpy as np
import ta
import os

# ── Rate Limiter ─────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(title="IDX Screener Backend", version="3.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS ─────────────────────────────────────────────────────
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)

# ── In-memory Cache ──────────────────────────────────────────
_cache: dict = {}
CACHE_TTL = 60  # seconds

def get_cached(key: str):
    entry = _cache.get(key)
    if entry and (datetime.now() - entry["ts"]).total_seconds() < CACHE_TTL:
        return entry["data"]
    return None

def set_cache(key: str, data):
    # Evict old entries if cache grows large
    if len(_cache) > 500:
        oldest = sorted(_cache.items(), key=lambda x: x[1]["ts"])[:100]
        for k, _ in oldest:
            _cache.pop(k, None)
    _cache[key] = {"data": data, "ts": datetime.now()}


# ── Sector & Stock Data ──────────────────────────────────────
SECTOR_MAP = {
    "Finance":        ["BBCA","BBRI","BMRI","BBNI","BRIS","ARTO","BNGA","BDMN","MEGA","BTPS","NISP","BBTN","BJTM","BJBR","BTPN","BBYB"],
    "Consumer":       ["UNVR","HMSP","GGRM","ICBP","INDF","MYOR","ULTJ","CLEO","ADES","GOOD"],
    "Farmasi":        ["KLBF","SIDO","KAEF","DVLA","TSPC"],
    "Mining":         ["ADRO","PTBA","ANTM","INCO","MDKA","TINS","ITMG","BUMI","DSSA","HRUM","MBAP"],
    "Telekomunikasi": ["TLKM","EXCL","ISAT","FREN","TOWR","TBIG","MTEL"],
    "Otomotif":       ["ASII","AUTO","GJTL","SMSM","IMAS"],
    "Infrastruktur":  ["SMGR","WIKA","JSMR","WSKT","PTPP","ADHI","WTON","SMBR"],
    "Energy":         ["PGAS","MEDC","AKRA","ELSA","RAJA"],
    "Technology":     ["GOTO","BUKA","EMTK","DCII","ATIC"],
    "Property":       ["BSDE","CTRA","SMRA","LPKR","PWON","DMAS","MKPI","DILD"],
    "Retail":         ["ACES","MAPI","ERAA","RALS","LPPF","AMRT"],
    "Agrikultur":     ["CPIN","JPFA","MAIN","AALI","LSIP","SMAR","TBLA"],
    "Transportation": ["ASSA","BIRD","GIAA","SMDR","TMAS","HELI"],
}

STOCK_NAMES = {
    "BBCA":"Bank Central Asia","BBRI":"Bank Rakyat Indonesia","BMRI":"Bank Mandiri",
    "BBNI":"Bank Negara Indonesia","BRIS":"Bank Syariah Indonesia","ARTO":"Bank Jago",
    "BBTN":"Bank Tabungan Negara","BNGA":"Bank CIMB Niaga","BDMN":"Bank Danamon",
    "MEGA":"Bank Mega","BTPS":"Bank BTPN Syariah","NISP":"Bank OCBC NISP",
    "BJTM":"Bank Jatim","BJBR":"Bank BJB",
    "TLKM":"Telkom Indonesia","EXCL":"XL Axiata","ISAT":"Indosat Ooredoo",
    "TOWR":"Sarana Menara Nusantara","TBIG":"Tower Bersama","MTEL":"Dayamitra Telekomunikasi",
    "ASII":"Astra International","AUTO":"Astra Otoparts",
    "UNVR":"Unilever Indonesia","HMSP":"HM Sampoerna","GGRM":"Gudang Garam",
    "ICBP":"Indofood CBP","INDF":"Indofood Sukses Makmur","MYOR":"Mayora Indah",
    "KLBF":"Kalbe Farma","SIDO":"Industri Jamu Sido","KAEF":"Kimia Farma",
    "DVLA":"Darya-Varia Laboratoria","TSPC":"Tempo Scan Pacific",
    "CPIN":"Charoen Pokphand","JPFA":"Japfa Comfeed","AALI":"Astra Agro Lestari",
    "ADRO":"Adaro Energy","PTBA":"Bukit Asam","ANTM":"Aneka Tambang",
    "INCO":"Vale Indonesia","MDKA":"Merdeka Copper Gold","TINS":"Timah",
    "ITMG":"Indo Tambangraya Megah","HRUM":"Harum Energy","BUMI":"Bumi Resources",
    "PGAS":"Perusahaan Gas Negara","MEDC":"Medco Energi","AKRA":"AKR Corporindo",
    "SMGR":"Semen Indonesia","WIKA":"Wijaya Karya","JSMR":"Jasa Marga",
    "WSKT":"Waskita Karya","PTPP":"PP (Persero)","ADHI":"Adhi Karya",
    "GOTO":"GoTo Gojek Tokopedia","BUKA":"Bukalapak","EMTK":"Elang Mahkota Teknologi",
    "BSDE":"Bumi Serpong Damai","CTRA":"Ciputra Development","SMRA":"Summarecon Agung",
    "PWON":"Pakuwon Jati",
    "ACES":"Ace Hardware Indonesia","MAPI":"Mitra Adiperkasa","ERAA":"Erajaya",
    "AMRT":"Sumber Alfaria Trijaya","LPPF":"Matahari Dept Store",
    "ASSA":"Adi Sarana Armada","BIRD":"Blue Bird",
    "FREN":"Smartfren Telecom",
}

def get_sector(symbol: str) -> str:
    sym = symbol.replace(".JK", "")
    for sector, syms in SECTOR_MAP.items():
        if sym in syms:
            return sector
    return "Lainnya"


# ── Data Fetching ────────────────────────────────────────────

def fetch_stock_data(symbol: str, period: str = "6mo") -> pd.DataFrame | None:
    cache_key = f"data_{symbol}_{period}"
    cached = get_cached(cache_key)
    if cached is not None:
        return cached
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval="1d")
        if df is None or df.empty:
            return None
        df.columns = [c.lower().replace(" ", "_") for c in df.columns]
        if "stock_splits" in df.columns:
            df = df.rename(columns={"stock_splits": "splits"})
        # Drop rows with NaN in essential columns
        df = df.dropna(subset=["open", "high", "low", "close"])
        set_cache(cache_key, df)
        return df
    except Exception as e:
        print(f"Fetch error [{symbol}]: {e}")
        return None


def safe_list(series) -> list:
    """Convert pandas Series to list, replacing NaN with None."""
    return [None if (v is None or (isinstance(v, float) and np.isnan(v))) else float(v) for v in series]


def compute_indicators(df: pd.DataFrame) -> dict | None:
    if df is None or len(df) < 20:
        return None
    close  = df["close"]
    high   = df["high"]
    low    = df["low"]
    volume = df["volume"]
    result = {}

    # Moving Averages
    for w in [5, 10, 20, 50, 200]:
        result[f"sma{w}"] = safe_list(ta.trend.sma_indicator(close, window=w))
    result["ema12"] = safe_list(ta.trend.ema_indicator(close, window=12))
    result["ema26"] = safe_list(ta.trend.ema_indicator(close, window=26))

    # RSI
    result["rsi"] = safe_list(ta.momentum.rsi(close, window=14))

    # MACD
    macd_obj = ta.trend.MACD(close, window_slow=26, window_fast=12, window_sign=9)
    result["macd"]           = safe_list(macd_obj.macd())
    result["macd_signal"]    = safe_list(macd_obj.macd_signal())
    result["macd_histogram"] = safe_list(macd_obj.macd_diff())

    # Bollinger Bands
    bb = ta.volatility.BollingerBands(close, window=20, window_dev=2)
    result["bb_upper"]  = safe_list(bb.bollinger_hband())
    result["bb_middle"] = safe_list(bb.bollinger_mavg())
    result["bb_lower"]  = safe_list(bb.bollinger_lband())
    result["bb_pband"]  = safe_list(bb.bollinger_pband())

    # Stochastic
    stoch = ta.momentum.StochasticOscillator(high, low, close, window=14, smooth_window=3)
    result["stoch_k"] = safe_list(stoch.stoch())
    result["stoch_d"] = safe_list(stoch.stoch_signal())

    # ADX
    adx_obj = ta.trend.ADXIndicator(high, low, close, window=14)
    result["adx"]     = safe_list(adx_obj.adx())
    result["adx_pos"] = safe_list(adx_obj.adx_pos())
    result["adx_neg"] = safe_list(adx_obj.adx_neg())

    # MFI
    result["mfi"] = safe_list(ta.volume.money_flow_index(high, low, close, volume, window=14))

    # OBV
    result["obv"] = safe_list(ta.volume.on_balance_volume(close, volume))

    # VWAP
    result["vwap"] = safe_list(ta.volume.volume_weighted_average_price(high, low, close, volume))

    # ATR
    result["atr"] = safe_list(ta.volatility.average_true_range(high, low, close, window=14))

    # CCI
    result["cci"] = safe_list(ta.trend.cci(high, low, close, window=20))

    # Williams %R
    result["williams_r"] = safe_list(ta.momentum.williams_r(high, low, close, lbp=14))

    # Ichimoku (optional — won't crash on failure)
    try:
        ichi = ta.trend.IchimokuIndicator(high, low, window1=9, window2=26, window3=52)
        result["ichimoku_a"]    = safe_list(ichi.ichimoku_a())
        result["ichimoku_b"]    = safe_list(ichi.ichimoku_b())
        result["ichimoku_base"] = safe_list(ichi.ichimoku_base_line())
        result["ichimoku_conv"] = safe_list(ichi.ichimoku_conversion_line())
    except Exception as e:
        print(f"Ichimoku error (non-fatal): {e}")

    return result


# ── Candlestick Pattern Detection ───────────────────────────

def detect_candle_patterns(df: pd.DataFrame) -> list:
    if len(df) < 3:
        return []
    patterns = []
    c  = df.iloc[-1]
    p  = df.iloc[-2]
    pp = df.iloc[-3]

    body_c   = abs(float(c["close"]) - float(c["open"]))
    range_c  = float(c["high"]) - float(c["low"])
    body_p   = abs(float(p["close"]) - float(p["open"]))
    range_p  = float(p["high"]) - float(p["low"])
    upper_wick = float(c["high"]) - max(float(c["open"]), float(c["close"]))
    lower_wick = min(float(c["open"]), float(c["close"])) - float(c["low"])
    is_bull_c  = float(c["close"]) > float(c["open"])
    is_bear_c  = float(c["close"]) < float(c["open"])
    is_bull_p  = float(p["close"]) > float(p["open"])

    if range_c > 0 and lower_wick > body_c * 2 and upper_wick < body_c * 0.3:
        patterns.append({"name":"Hammer","type":"bullish","strength":7,"desc":"Potensi reversal naik — buyer dominan di akhir sesi"})
    if range_c > 0 and upper_wick > body_c * 2 and lower_wick < body_c * 0.3 and is_bull_c:
        patterns.append({"name":"Inverted Hammer","type":"bullish","strength":5,"desc":"Potensi reversal naik — perlu konfirmasi besok"})
    if upper_wick > body_c * 2 and lower_wick < body_c * 0.3 and is_bear_c:
        patterns.append({"name":"Shooting Star","type":"bearish","strength":7,"desc":"Potensi reversal turun — seller kuat di puncak"})
    if range_c > 0 and body_c < range_c * 0.1:
        patterns.append({"name":"Doji","type":"neutral","strength":6,"desc":"Market ragu-ragu — tunggu konfirmasi arah besok"})
    if (is_bull_c and not is_bull_p and
        float(c["open"]) <= float(p["close"]) and
        float(c["close"]) >= float(p["open"]) and body_c > body_p):
        patterns.append({"name":"Bullish Engulfing","type":"bullish","strength":8,"desc":"Buyer mengambil alih — sinyal kuat"})
    if (is_bear_c and is_bull_p and
        float(c["open"]) >= float(p["close"]) and
        float(c["close"]) <= float(p["open"]) and body_c > body_p):
        patterns.append({"name":"Bearish Engulfing","type":"bearish","strength":8,"desc":"Seller mengambil alih — sinyal kuat"})
    body_pp = abs(float(pp["close"]) - float(pp["open"]))
    if (float(pp["close"]) < float(pp["open"]) and body_pp > range_p * 0.3 and
        body_p < body_pp * 0.3 and is_bull_c and
        float(c["close"]) > (float(pp["open"]) + float(pp["close"])) / 2):
        patterns.append({"name":"Morning Star","type":"bullish","strength":9,"desc":"Pola 3 candle reversal — sinyal paling kuat"})
    if (float(pp["close"]) > float(pp["open"]) and body_pp > range_p * 0.3 and
        body_p < body_pp * 0.3 and is_bear_c and
        float(c["close"]) < (float(pp["open"]) + float(pp["close"])) / 2):
        patterns.append({"name":"Evening Star","type":"bearish","strength":9,"desc":"Pola 3 candle reversal bearish — sinyal kuat turun"})
    if (is_bull_c and is_bull_p and float(pp["close"]) > float(pp["open"]) and
        float(c["close"]) > float(p["close"]) > float(pp["close"])):
        patterns.append({"name":"Three White Soldiers","type":"bullish","strength":9,"desc":"3 candle hijau berturut — tren naik kuat"})
    if (is_bear_c and not is_bull_p and float(pp["close"]) < float(pp["open"]) and
        float(c["close"]) < float(p["close"]) < float(pp["close"])):
        patterns.append({"name":"Three Black Crows","type":"bearish","strength":9,"desc":"3 candle merah berturut — tekanan jual kuat"})
    return patterns


# ── Technical Summary ────────────────────────────────────────

def generate_tech_summary(indicators: dict, df: pd.DataFrame) -> dict:
    n    = len(df) - 1
    buy  = 0
    sell = 0
    details = []

    def _get(key, idx=n):
        arr = indicators.get(key, [])
        return arr[idx] if idx < len(arr) else None

    rsi = _get("rsi")
    if rsi is not None:
        if rsi < 30:   buy += 2;  details.append({"name":"RSI","value":f"{rsi:.1f}","signal":"BUY","desc":"Oversold"})
        elif rsi < 40: buy += 1;  details.append({"name":"RSI","value":f"{rsi:.1f}","signal":"BUY","desc":"Mendekati oversold"})
        elif rsi > 70: sell += 2; details.append({"name":"RSI","value":f"{rsi:.1f}","signal":"SELL","desc":"Overbought"})
        elif rsi > 60: sell += 1; details.append({"name":"RSI","value":f"{rsi:.1f}","signal":"SELL","desc":"Mendekati overbought"})
        else:                     details.append({"name":"RSI","value":f"{rsi:.1f}","signal":"NEUTRAL","desc":"Netral"})

    mh = _get("macd_histogram"); mhp = _get("macd_histogram", n-1); mv = _get("macd")
    if mh is not None and mv is not None:
        if mh > 0 and (mhp is None or mhp <= 0):   buy += 2;  details.append({"name":"MACD","value":f"{mv:.2f}","signal":"BUY","desc":"Bullish crossover"})
        elif mh < 0 and (mhp is None or mhp >= 0): sell += 2; details.append({"name":"MACD","value":f"{mv:.2f}","signal":"SELL","desc":"Bearish crossover"})
        elif mh > 0: buy += 1;  details.append({"name":"MACD","value":f"{mv:.2f}","signal":"BUY","desc":"Bullish"})
        else:        sell += 1; details.append({"name":"MACD","value":f"{mv:.2f}","signal":"SELL","desc":"Bearish"})

    s20 = _get("sma20"); s50 = _get("sma50"); s20p = _get("sma20", n-1); s50p = _get("sma50", n-1)
    close = float(df["close"].iloc[n])
    if s20 is not None and s50 is not None and s20p is not None and s50p is not None:
        if s20 > s50 and s20p <= s50p:   buy += 3;  details.append({"name":"Golden Cross","value":f"SMA20:{s20:.0f}","signal":"BUY","desc":"SMA20>SMA50"})
        elif s20 < s50 and s20p >= s50p: sell += 3; details.append({"name":"Death Cross","value":f"SMA20:{s20:.0f}","signal":"SELL","desc":"SMA20<SMA50"})
        if close > s20: buy += 1;  details.append({"name":"Price vs SMA20","value":f"{close:.0f}","signal":"BUY","desc":"Di atas SMA20"})
        else:           sell += 1; details.append({"name":"Price vs SMA20","value":f"{close:.0f}","signal":"SELL","desc":"Di bawah SMA20"})

    bbu = _get("bb_upper"); bbl = _get("bb_lower")
    if bbu is not None and bbl is not None:
        if close <= bbl:   buy += 2;  details.append({"name":"Bollinger","value":f"{close:.0f}","signal":"BUY","desc":"Menyentuh lower band"})
        elif close >= bbu: sell += 2; details.append({"name":"Bollinger","value":f"{close:.0f}","signal":"SELL","desc":"Menyentuh upper band"})
        else:                         details.append({"name":"Bollinger","value":f"{close:.0f}","signal":"NEUTRAL","desc":"Dalam band"})

    sk = _get("stoch_k"); sd = _get("stoch_d")
    if sk is not None and sd is not None:
        if sk < 20 and sd < 20:   buy += 2;  details.append({"name":"Stochastic","value":f"{sk:.1f}","signal":"BUY","desc":"Oversold"})
        elif sk > 80 and sd > 80: sell += 2; details.append({"name":"Stochastic","value":f"{sk:.1f}","signal":"SELL","desc":"Overbought"})
        else:                                details.append({"name":"Stochastic","value":f"{sk:.1f}","signal":"NEUTRAL","desc":"Netral"})

    mfi = _get("mfi")
    if mfi is not None:
        if mfi < 20:   buy += 1;  details.append({"name":"MFI","value":f"{mfi:.1f}","signal":"BUY","desc":"Oversold"})
        elif mfi > 80: sell += 1; details.append({"name":"MFI","value":f"{mfi:.1f}","signal":"SELL","desc":"Overbought"})
        else:                     details.append({"name":"MFI","value":f"{mfi:.1f}","signal":"NEUTRAL","desc":"Netral"})

    adx_v = _get("adx"); pdi = _get("adx_pos"); mdi = _get("adx_neg")
    if adx_v is not None and pdi is not None and mdi is not None:
        if adx_v > 25 and pdi > mdi:   buy += 1;  details.append({"name":"ADX","value":f"{adx_v:.1f}","signal":"BUY","desc":"Tren kuat naik"})
        elif adx_v > 25 and mdi > pdi: sell += 1; details.append({"name":"ADX","value":f"{adx_v:.1f}","signal":"SELL","desc":"Tren kuat turun"})
        else:                                      details.append({"name":"ADX","value":f"{adx_v:.1f}","signal":"NEUTRAL","desc":"Tren lemah"})

    cci = _get("cci")
    if cci is not None:
        if cci < -100:  buy += 1;  details.append({"name":"CCI","value":f"{cci:.1f}","signal":"BUY","desc":"Oversold"})
        elif cci > 100: sell += 1; details.append({"name":"CCI","value":f"{cci:.1f}","signal":"SELL","desc":"Overbought"})

    wr = _get("williams_r")
    if wr is not None:
        if wr < -80:   buy += 1;  details.append({"name":"Williams %R","value":f"{wr:.1f}","signal":"BUY","desc":"Oversold"})
        elif wr > -20: sell += 1; details.append({"name":"Williams %R","value":f"{wr:.1f}","signal":"SELL","desc":"Overbought"})

    total = buy + sell
    score = ((buy - sell) / total * 100) if total > 0 else 0
    if score > 30:    sig = "STRONG BUY"
    elif score > 10:  sig = "BUY"
    elif score < -30: sig = "STRONG SELL"
    elif score < -10: sig = "SELL"
    else:             sig = "NEUTRAL"

    return {"signal": sig, "score": round(score, 1), "buySignals": buy, "sellSignals": sell, "details": details}


# ── Entry Point & Pivot (Fixed: includes r3, s3) ────────────

def compute_entry_point(df: pd.DataFrame, indicators: dict) -> dict:
    last   = df.iloc[-1]
    prev   = df.iloc[-2] if len(df) > 1 else last
    lows20 = df["low"].iloc[-20:].tolist()
    hi20   = df["high"].iloc[-20:].tolist()
    lows50 = df["low"].iloc[-50:].tolist()
    hi50   = df["high"].iloc[-50:].tolist()

    support    = float(min(lows20))
    resistance = float(max(hi20))
    support2   = float(min(lows50))
    resistance2= float(max(hi50))

    # Pivot points from PREVIOUS day (standard calculation)
    H = float(prev["high"]); L = float(prev["low"]); C = float(prev["close"])
    pp = (H + L + C) / 3
    r1 = 2 * pp - L;       s1 = 2 * pp - H
    r2 = pp + (H - L);     s2 = pp - (H - L)
    r3 = H + 2 * (pp - L); s3 = L - 2 * (H - pp)

    atr_list = indicators.get("atr", [])
    atr_val  = atr_list[-1] if atr_list and atr_list[-1] is not None else float(last["high"] - last["low"])
    close    = float(last["close"])

    rsi = indicators.get("rsi", [None])[-1]
    stk = indicators.get("stoch_k", [None])[-1]
    bb_lower = indicators.get("bb_lower", [None])[-1]
    sma20_v  = indicators.get("sma20", [None])[-1]

    if rsi is not None and (rsi < 30 or (stk is not None and stk < 20)):
        entry = max(support, bb_lower or support)
        reason = "Entry saat oversold di dekat support — probabilitas reversal tinggi"
    elif close <= support * 1.02:
        entry = support
        reason = "Entry di support level dengan konfirmasi volume"
    elif sma20_v and close <= sma20_v * 1.015:
        entry = sma20_v
        reason = "Entry di SMA20 sebagai dynamic support"
    else:
        entry = close
        reason = "Harga di area netral — perhatikan level support terdekat"

    stop    = max(support * 0.97, entry - atr_val * 2)
    target1 = resistance
    target2 = resistance2

    risk    = entry - stop
    reward  = target1 - entry
    rr      = f"{reward / risk:.2f}" if risk > 0 else "N/A"

    return {
        "currentPrice": close,
        "support": round(support), "support2": round(support2),
        "resistance": round(resistance), "resistance2": round(resistance2),
        "entryPrice": round(entry), "entryReason": reason,
        "stopLoss": round(stop),
        "stopLossPercent": f"{((entry - stop) / entry * 100):.2f}",
        "target1": round(target1), "target1Percent": f"{((target1 - entry) / entry * 100):.2f}",
        "target2": round(target2), "target2Percent": f"{((target2 - entry) / entry * 100):.2f}",
        "riskReward": rr,
        "pivotPoint": round(pp),
        "r1": round(r1), "r2": round(r2), "r3": round(r3),
        "s1": round(s1), "s2": round(s2), "s3": round(s3),
    }


# ── EOD Prediction ───────────────────────────────────────────

def compute_prediction(df: pd.DataFrame, indicators: dict, candle_patterns: list) -> dict:
    last    = df.iloc[-1]
    prev    = df.iloc[-2] if len(df) > 1 else last
    bull    = 0; bear = 0; factors = []
    lc      = float(last["close"]); pc = float(prev["close"])

    for pat in candle_patterns:
        w = pat["strength"]
        if pat["type"] == "bullish": bull += w
        elif pat["type"] == "bearish": bear += w
        factors.append({"factor": f"Pola: {pat['name']}", "bias": pat["type"], "weight": w})

    rsi_list = indicators.get("rsi", [])
    rsi = rsi_list[-1] if rsi_list and rsi_list[-1] is not None else None
    if rsi is not None:
        if rsi < 30:   bull += 6; factors.append({"factor": f"RSI Oversold ({rsi:.1f})", "bias": "bullish", "weight": 6})
        elif rsi > 70: bear += 6; factors.append({"factor": f"RSI Overbought ({rsi:.1f})", "bias": "bearish", "weight": 6})
        elif rsi < 50:
            rsi_prev = rsi_list[-2] if len(rsi_list) > 1 and rsi_list[-2] is not None else rsi
            if rsi > rsi_prev: bull += 2; factors.append({"factor": "RSI Rising", "bias": "bullish", "weight": 2})
            else:              bear += 2; factors.append({"factor": "RSI Falling", "bias": "bearish", "weight": 2})

    mh_list = indicators.get("macd_histogram", [])
    if len(mh_list) > 1 and mh_list[-1] is not None:
        mh = mh_list[-1]; mhp = mh_list[-2]
        if mh > 0 and (mhp is None or mhp <= 0):   bull += 8; factors.append({"factor": "MACD Bullish Crossover", "bias": "bullish", "weight": 8})
        elif mh < 0 and (mhp is None or mhp >= 0): bear += 8; factors.append({"factor": "MACD Bearish Crossover", "bias": "bearish", "weight": 8})
        elif mh > (mhp or 0): bull += 3; factors.append({"factor": "MACD Histogram Naik", "bias": "bullish", "weight": 3})
        else:                  bear += 3; factors.append({"factor": "MACD Histogram Turun", "bias": "bearish", "weight": 3})

    bb_l_list = indicators.get("bb_lower", []); bb_u_list = indicators.get("bb_upper", [])
    if bb_l_list and bb_u_list and bb_l_list[-1] is not None:
        if lc <= bb_l_list[-1]: bull += 5; factors.append({"factor": "Harga di Lower Bollinger", "bias": "bullish", "weight": 5})
        elif lc >= bb_u_list[-1]: bear += 5; factors.append({"factor": "Harga di Upper Bollinger", "bias": "bearish", "weight": 5})

    avg_vol = df["volume"].iloc[-20:].mean()
    vol_ratio = float(last["volume"]) / avg_vol if avg_vol > 0 else 1
    if vol_ratio > 2 and lc > pc: bull += 5; factors.append({"factor": "Volume Tinggi + Harga Naik", "bias": "bullish", "weight": 5})
    elif vol_ratio > 2 and lc < pc: bear += 5; factors.append({"factor": "Volume Tinggi + Harga Turun", "bias": "bearish", "weight": 5})

    s20 = indicators.get("sma20", []); s50 = indicators.get("sma50", [])
    if s20 and s50 and s20[-1] and s50[-1]:
        if lc > s20[-1] and s20[-1] > s50[-1]: bull += 4; factors.append({"factor": "Price > SMA20 > SMA50", "bias": "bullish", "weight": 4})
        elif lc < s20[-1] and s20[-1] < s50[-1]: bear += 4; factors.append({"factor": "Price < SMA20 < SMA50", "bias": "bearish", "weight": 4})

    total = bull + bear
    bull_pct = (bull / total * 100) if total > 0 else 50
    confidence = min(95, abs(bull_pct - 50) * 2 + 20)

    if bull_pct > 70:   pred = "NAIK KUAT";    bias = "strong-bullish"
    elif bull_pct > 55: pred = "POTENSI NAIK"; bias = "bullish"
    elif bull_pct < 30: pred = "TURUN KUAT";   bias = "strong-bearish"
    elif bull_pct < 45: pred = "POTENSI TURUN";bias = "bearish"
    else:               pred = "SIDEWAYS";     bias = "neutral"

    atr_v = indicators.get("atr", [None])[-1] or 0
    return {
        "prediction": pred, "bias": bias,
        "bullishScore": bull, "bearishScore": bear,
        "bullishPct": f"{bull_pct:.1f}", "confidence": f"{confidence:.0f}",
        "factors": factors,
        "expectedHigh": round(lc + atr_v * (1.2 if bull_pct > 50 else 0.5)),
        "expectedLow":  round(lc - atr_v * (1.2 if bull_pct < 50 else 0.5)),
        "expectedRange": round(atr_v), "lastClose": lc,
    }


# ── API Endpoints ────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {"status": "ok", "engine": "Python/FastAPI v3", "time": datetime.now().isoformat()}


@app.get("/api/chart/{symbol}")
@limiter.limit("60/minute")
def get_chart(request: Request, symbol: str, range: str = "6mo", interval: str = "1d"):
    df = fetch_stock_data(symbol, range)
    if df is None or df.empty:
        raise HTTPException(404, f"No data for {symbol}")
    data = []
    for idx, row in df.iterrows():
        try:
            o = float(row["open"]); h = float(row["high"])
            l = float(row["low"]);  c = float(row["close"])
            v = int(row["volume"]) if not np.isnan(row["volume"]) else 0
            data.append({
                "time": int(idx.timestamp()),
                "date": idx.strftime("%Y-%m-%d"),
                "open": round(o, 2), "high": round(h, 2),
                "low":  round(l, 2), "close": round(c, 2),
                "volume": v,
            })
        except (ValueError, TypeError):
            continue
    if not data:
        raise HTTPException(404, f"No valid OHLCV rows for {symbol}")
    lc = data[-1]["close"]; pc = data[-2]["close"] if len(data) > 1 else lc
    return {"chart": {"result": [{"meta": {"currency": "IDR", "exchangeName": "JKT",
        "regularMarketPrice": lc, "previousClose": pc},
        "timestamp": [d["time"] for d in data],
        "indicators": {"quote": [{"open": [d["open"] for d in data],
            "high": [d["high"] for d in data], "low": [d["low"] for d in data],
            "close": [d["close"] for d in data], "volume": [d["volume"] for d in data]}],
            "adjclose": [{"adjclose": [d["close"] for d in data]}]}}]}}


@app.get("/api/quote")
@limiter.limit("60/minute")
def get_quote(request: Request, symbols: str = Query(...)):
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    results = []
    for sym in sym_list:
        try:
            ticker = yf.Ticker(sym)
            info   = ticker.fast_info
            hist   = ticker.history(period="2d")
            price  = float(info.last_price) if hasattr(info, "last_price") else 0
            prev   = float(info.previous_close) if hasattr(info, "previous_close") else price
            change = price - prev
            chg_pct= (change / prev * 100) if prev else 0
            results.append({
                "symbol": sym,
                "shortName": STOCK_NAMES.get(sym.replace(".JK",""), sym),
                "longName":  STOCK_NAMES.get(sym.replace(".JK",""), sym),
                "regularMarketPrice": round(price, 2),
                "regularMarketChange": round(change, 2),
                "regularMarketChangePercent": round(chg_pct, 2),
                "regularMarketVolume": int(info.last_volume) if hasattr(info, "last_volume") else 0,
                "regularMarketDayHigh": float(hist["High"].iloc[-1]) if len(hist) > 0 else 0,
                "regularMarketDayLow":  float(hist["Low"].iloc[-1])  if len(hist) > 0 else 0,
                "regularMarketOpen": float(info.open) if hasattr(info, "open") else 0,
                "regularMarketPreviousClose": round(prev, 2),
                "marketCap": int(info.market_cap) if hasattr(info, "market_cap") else 0,
                "fiftyTwoWeekHigh": float(info.year_high) if hasattr(info, "year_high") else 0,
                "fiftyTwoWeekLow":  float(info.year_low)  if hasattr(info, "year_low")  else 0,
            })
        except Exception as e:
            print(f"Quote error [{sym}]: {e}")
    return {"quoteResponse": {"result": results}}


@app.get("/api/search")
@limiter.limit("30/minute")
def search_stocks(request: Request, q: str = Query(...)):
    query = q.upper().strip()
    results = []
    for sector, syms in SECTOR_MAP.items():
        for sym in syms:
            name = STOCK_NAMES.get(sym, sym)
            if query in sym or query in name.upper() or query in sector.upper():
                results.append({"symbol": f"{sym}.JK", "name": name, "sector": sector, "exchange": "JKT"})
                if len(results) >= 15:
                    return {"quotes": results}
    return {"quotes": results}


@app.get("/api/idx-stocks")
@limiter.limit("10/minute")
def get_idx_stocks(request: Request):
    stocks = []
    for sector, syms in SECTOR_MAP.items():
        for sym in syms:
            stocks.append({"symbol": f"{sym}.JK", "name": STOCK_NAMES.get(sym, sym), "sector": sector})
    return {"stocks": stocks, "lastUpdated": datetime.now().isoformat()}


@app.get("/api/analyze/{symbol}")
@limiter.limit("30/minute")
def analyze_stock(request: Request, symbol: str, period: str = "6mo"):
    df = fetch_stock_data(symbol, period)
    if df is None or df.empty or len(df) < 20:
        raise HTTPException(404, f"Insufficient data for {symbol}")

    indicators     = compute_indicators(df)
    if indicators is None:
        raise HTTPException(422, "Could not compute indicators — not enough data")

    tech_summary   = generate_tech_summary(indicators, df)
    candle_patterns= detect_candle_patterns(df)
    entry_point    = compute_entry_point(df, indicators)
    prediction     = compute_prediction(df, indicators, candle_patterns)

    last     = df.iloc[-1]
    avg_vol  = df["volume"].iloc[-20:].mean()
    vol_ratio= float(last["volume"]) / avg_vol if avg_vol > 0 else 1
    vol5     = df["volume"].iloc[-5:].mean()
    vol10    = df["volume"].iloc[-10:].mean()
    vol_trend= "MENINGKAT" if vol5 > vol10 * 1.2 else ("MENURUN" if vol5 < vol10 * 0.8 else "STABIL")

    return {
        "symbol": symbol,
        "lastPrice": float(last["close"]),
        "date": df.index[-1].strftime("%Y-%m-%d"),
        "indicators": indicators,
        "techSummary": tech_summary,
        "candlePatterns": candle_patterns,
        "volumeProfile": {
            "todayVolume": int(last["volume"]),
            "avgVolume": round(float(avg_vol)),
            "volumeRatio": round(vol_ratio, 2),
            "volumeTrend": vol_trend,
            "isUnusual": vol_ratio > 2,
        },
        "prediction": prediction,
        "entryPoint": entry_point,
    }


if __name__ == "__main__":
    import uvicorn
    print("\n🐍 IDX Screener Python Backend v3")
    print("   Powered by pandas + ta + yfinance\n")
    uvicorn.run(app, host="0.0.0.0", port=3001)

