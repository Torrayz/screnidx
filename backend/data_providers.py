"""
backend/data_providers.py — Multi-Market Live Data, Derivatives, Liquidity, Macro & News
========================================================================================
100% live verified sources with resilient fallbacks & thread-safe TTL caching:
- Binance Market Data Vision (Spot OHLCV + Exact Taker Buy/Sell Orderflow)
- Binance Perpetual Futures API (Funding Rate, Open Interest, Whale vs Retail L/S Ratio)
- DefiLlama Stablecoins API (Circulating Supply, 1d/7d/30d Mint/Burn Flows, Live Pegs)
- Yahoo Finance (IDX Equities, Global Macro Indices, FX Rates, Ticker News)
- Alternative.me (Crypto Fear & Greed Index) & CoinGecko Global Metrics
- CNBC Indonesia Market + CoinTelegraph + CoinDesk Live RSS Feeds + NLP Catalyst Tagger
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import html
import re
import threading
from typing import Any

import feedparser
import httpx
import numpy as np
import pandas as pd
import yfinance as yf

from backend.universes import (
    CRYPTO_ASSETS,
    MACRO_BENCHMARKS,
    SECTOR_MAP,
    STABLECOIN_ASSETS,
    STOCK_NAMES,
    classify_symbol,
)

_cache_lock = threading.Lock()
_cache: dict[str, dict[str, Any]] = {}


def get_cached(key: str, ttl_seconds: int = 60):
    now = datetime.now(timezone.utc)
    with _cache_lock:
        entry = _cache.get(key)
        if entry and (now - entry["ts"]).total_seconds() < ttl_seconds:
            return entry["data"]
    return None


def set_cache(key: str, data: Any):
    now = datetime.now(timezone.utc)
    with _cache_lock:
        if len(_cache) > 800:
            oldest = sorted(_cache.items(), key=lambda x: x[1]["ts"])[:150]
            for k, _ in oldest:
                _cache.pop(k, None)
        _cache[key] = {"data": data, "ts": now}


HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) MarketIntelPro/4.0",
    "Accept": "application/json, application/xml, text/xml, */*",
}


def get_usd_idr_rate() -> float:
    """Fetch live USD/IDR exchange rate (cached 5 min, fallback 16250)."""
    cached = get_cached("fx_usdidr", ttl_seconds=300)
    if cached is not None:
        return cached
    rate = 16250.0
    try:
        t = yf.Ticker("USDIDR=X")
        fi = t.fast_info
        lp = getattr(fi, "last_price", None)
        if lp and 10000 < float(lp) < 30000:
            rate = float(lp)
        else:
            h = t.history(period="5d")
            if h is not None and not h.empty:
                rate = float(h["Close"].iloc[-1])
    except Exception:
        pass
    set_cache("fx_usdidr", round(rate, 2))
    return round(rate, 2)


# ── OHLCV Multi-Market Fetcher ──────────────────────────────────────────────

PERIOD_TO_DAYS = {
    "1mo": 35,
    "3mo": 95,
    "6mo": 185,
    "1y": 365,
    "2y": 730,
    "5y": 1000,
}


def _fetch_binance_klines(binance_sym: str, period: str = "6mo") -> pd.DataFrame | None:
    limit = min(1000, PERIOD_TO_DAYS.get(period, 185))
    url = f"https://data-api.binance.vision/api/v3/klines?symbol={binance_sym}&interval=1d&limit={limit}"
    try:
        with httpx.Client(timeout=8.0, headers=HTTP_HEADERS) as client:
            res = client.get(url)
            if res.status_code != 200:
                return None
            rows = res.json()
            if not rows or not isinstance(rows, list):
                return None
            records = []
            for r in rows:
                # Binance kline format:
                # [0] open_time, [1] open, [2] high, [3] low, [4] close, [5] vol,
                # [6] close_time, [7] quote_vol, [8] trades, [9] taker_buy_base, [10] taker_buy_quote
                dt = pd.to_datetime(int(r[0]), unit="ms", utc=True)
                records.append({
                    "date_idx": dt,
                    "open": float(r[1]),
                    "high": float(r[2]),
                    "low": float(r[3]),
                    "close": float(r[4]),
                    "volume": float(r[5]),
                    "quote_volume": float(r[7]),
                    "trades_count": int(r[8]),
                    "taker_buy_volume": float(r[9]),
                })
            df = pd.DataFrame(records).set_index("date_idx")
            return df.dropna(subset=["open", "high", "low", "close"])
    except Exception as e:
        print(f"Binance klines error [{binance_sym}]: {e}")
        return None


def _fetch_yf_ohlcv(yf_sym: str, period: str = "6mo") -> pd.DataFrame | None:
    try:
        valid_period = period if period in ("1mo", "3mo", "6mo", "1y", "2y", "5y") else "6mo"
        ticker = yf.Ticker(yf_sym)
        df = ticker.history(period=valid_period, interval="1d")
        if df is None or df.empty:
            return None
        df.columns = [c.lower().replace(" ", "_") for c in df.columns]
        df = df.dropna(subset=["open", "high", "low", "close"])
        if "volume" not in df.columns:
            df["volume"] = 0.0
        return df
    except Exception as e:
        print(f"yfinance error [{yf_sym}]: {e}")
        return None


def fetch_asset_ohlcv(symbol: str, period: str = "6mo") -> tuple[pd.DataFrame | None, dict]:
    """
    Unified OHLCV fetcher for IDX, Crypto, Stablecoins, and Macro indices.
    Returns (DataFrame, metadata_dict).
    """
    meta = classify_symbol(symbol)
    canon_sym = meta["symbol"]
    cache_key = f"ohlcv_{canon_sym}_{period}"
    cached = get_cached(cache_key, ttl_seconds=90)
    if cached is not None:
        return cached, meta

    df = None
    if meta.get("binanceSymbol"):
        df = _fetch_binance_klines(meta["binanceSymbol"], period)

    if df is None or df.empty:
        df = _fetch_yf_ohlcv(meta["yfSymbol"], period)

    if df is not None and not df.empty:
        set_cache(cache_key, df)
    return df, meta


# ── Batch Quotes (IDX + Crypto + Stablecoins + Macro) ───────────────────────

def _fetch_single_yf_quote(sym: str, usd_idr: float) -> dict | None:
    meta = classify_symbol(sym)
    cache_key = f"q_single_{meta['symbol']}"
    cached = get_cached(cache_key, ttl_seconds=45)
    if cached is not None:
        return cached
    try:
        t = yf.Ticker(meta["yfSymbol"])
        hist = t.history(period="5d")
        if hist is None or hist.empty:
            return None
        price = float(hist["Close"].iloc[-1])
        prev = float(hist["Close"].iloc[-2]) if len(hist) > 1 else price
        if not np.isfinite(price) or not np.isfinite(prev) or price <= 0 or prev <= 0:
            return None
        change = price - prev
        chg_pct = (change / prev * 100.0) if prev else 0.0
        vol = int(hist["Volume"].iloc[-1]) if "Volume" in hist.columns and pd.notna(hist["Volume"].iloc[-1]) else 0
        high = float(hist["High"].iloc[-1])
        low = float(hist["Low"].iloc[-1])
        opn = float(hist["Open"].iloc[-1])
        if not all(np.isfinite(v) for v in (high, low, opn)):
            high, low, opn = price, price, price

        peg = meta.get("pegTarget")
        peg_bps = round((price - peg) * 10_000.0, 2) if peg else None

        res = {
            "symbol": meta["symbol"],
            "shortName": meta["name"],
            "longName": meta["name"],
            "market": meta["market"],
            "sector": meta["sector"],
            "currency": meta["currency"],
            "regularMarketPrice": round(price, 5 if meta["market"] == "stablecoin" else 4),
            "priceIdr": round(price * usd_idr, 2) if meta["currency"] == "USD" else round(price, 2),
            "regularMarketChange": round(change, 5 if meta["market"] == "stablecoin" else 4),
            "regularMarketChangePercent": round(chg_pct, 3 if meta["market"] == "stablecoin" else 2),
            "regularMarketVolume": vol,
            "regularMarketDayHigh": round(high, 5),
            "regularMarketDayLow": round(low, 5),
            "regularMarketOpen": round(opn, 5),
            "regularMarketPreviousClose": round(prev, 5),
            "pegDeviationBps": peg_bps,
        }
        set_cache(cache_key, res)
        return res
    except Exception as e:
        print(f"YF quote error [{sym}]: {e}")
        return None


def fetch_multi_market_quotes(symbols: list[str]) -> list[dict]:
    """High-speed batch quote fetcher across Binance Spot, DefiLlama pegs, and Yahoo Finance."""
    usd_idr = get_usd_idr_rate()
    results_map: dict[str, dict] = {}

    binance_pairs: dict[str, dict] = {}
    yf_targets: list[str] = []

    for raw_sym in symbols:
        meta = classify_symbol(raw_sym)
        csym = meta["symbol"]
        cached = get_cached(f"q_single_{csym}", ttl_seconds=35)
        if cached is not None:
            results_map[raw_sym] = cached
            continue
        if meta.get("binanceSymbol"):
            binance_pairs[meta["binanceSymbol"]] = (raw_sym, meta)
        else:
            yf_targets.append(raw_sym)

    # 1. Batch fetch all Binance symbols in ONE HTTP call
    if binance_pairs:
        try:
            import json
            syms_json = json.dumps(list(binance_pairs.keys()), separators=(",", ":"))
            url = f"https://data-api.binance.vision/api/v3/ticker/24hr?symbols={syms_json}"
            with httpx.Client(timeout=6.0, headers=HTTP_HEADERS) as client:
                r = client.get(url)
                if r.status_code == 200:
                    for item in r.json():
                        bsym = item.get("symbol")
                        if bsym not in binance_pairs:
                            continue
                        raw_sym, meta = binance_pairs[bsym]
                        price = float(item["lastPrice"])
                        change = float(item["priceChange"])
                        chg_pct = float(item["priceChangePercent"])
                        peg = meta.get("pegTarget")
                        peg_bps = round((price - peg) * 10_000.0, 2) if peg else None
                        q_obj = {
                            "symbol": meta["symbol"],
                            "shortName": meta["name"],
                            "longName": meta["name"],
                            "market": meta["market"],
                            "sector": meta["sector"],
                            "currency": "USD",
                            "regularMarketPrice": price,
                            "priceIdr": round(price * usd_idr, 2),
                            "regularMarketChange": change,
                            "regularMarketChangePercent": round(chg_pct, 3 if meta["market"] == "stablecoin" else 2),
                            "regularMarketVolume": round(float(item.get("quoteVolume", 0))),
                            "regularMarketDayHigh": float(item.get("highPrice", price)),
                            "regularMarketDayLow": float(item.get("lowPrice", price)),
                            "regularMarketOpen": float(item.get("openPrice", price)),
                            "regularMarketPreviousClose": float(item.get("prevClosePrice", price - change)),
                            "pegDeviationBps": peg_bps,
                        }
                        set_cache(f"q_single_{meta['symbol']}", q_obj)
                        results_map[raw_sym] = q_obj
                else:
                    yf_targets.extend([pair[0] for pair in binance_pairs.values()])
        except Exception as e:
            print(f"Binance batch quote fallback: {e}")
            yf_targets.extend([pair[0] for pair in binance_pairs.values()])

    # 2. Fetch remaining (IDX / non-Binance Stablecoins / Macro) concurrently
    if yf_targets:
        with ThreadPoolExecutor(max_workers=min(8, len(yf_targets))) as pool:
            futures = {sym: pool.submit(_fetch_single_yf_quote, sym, usd_idr) for sym in yf_targets}
            for sym, fut in futures.items():
                val = fut.result()
                if val:
                    results_map[sym] = val

    return [results_map[s] for s in symbols if s in results_map]


# ── Crypto Derivatives & Institutional Positioning ──────────────────────────

def fetch_crypto_derivatives(symbol: str) -> dict | None:
    """
    Fetch real-time Perpetual Futures positioning from Binance Futures (fapi):
    - Mark Price, Index Price, Spot-Perp Basis (bps)
    - 8h Funding Rate (%) & Annualized Carry Yield (%)
    - Open Interest (Contracts & USD Value)
    - Top Trader (Whale) Position L/S Ratio vs Global Retail Account L/S Ratio
    - Perpetual Taker Buy/Sell Aggressor Ratio
    """
    meta = classify_symbol(symbol)
    if meta["market"] != "crypto" or not meta.get("binanceSymbol"):
        return None

    bsym = meta["binanceSymbol"]
    cache_key = f"deriv_{bsym}"
    cached = get_cached(cache_key, ttl_seconds=60)
    if cached is not None:
        return cached

    try:
        with httpx.Client(timeout=6.0, headers=HTTP_HEADERS) as client:
            prem_r = client.get(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={bsym}")
            oi_r = client.get(f"https://fapi.binance.com/fapi/v1/openInterest?symbol={bsym}")
            top_r = client.get(f"https://fapi.binance.com/futures/data/topLongShortPositionRatio?symbol={bsym}&period=1d&limit=2")
            glob_r = client.get(f"https://fapi.binance.com/futures/data/globalLongShortAccountRatio?symbol={bsym}&period=1d&limit=2")
            tkr_r = client.get(f"https://fapi.binance.com/futures/data/takerlongshortRatio?symbol={bsym}&period=1d&limit=2")

        if prem_r.status_code != 200:
            return None

        prem = prem_r.json()
        mark_p = float(prem.get("markPrice", 0))
        index_p = float(prem.get("indexPrice", mark_p))
        funding_8h = float(prem.get("lastFundingRate", 0)) * 100.0  # in %
        funding_ann = funding_8h * 3.0 * 365.0
        basis_bps = ((mark_p - index_p) / index_p * 10_000.0) if index_p > 0 else 0.0

        oi_contracts = float(oi_r.json().get("openInterest", 0)) if oi_r.status_code == 200 else 0.0
        oi_usd = oi_contracts * mark_p

        whale_long_pct, whale_ratio = 50.0, 1.0
        if top_r.status_code == 200 and top_r.json():
            last_top = top_r.json()[-1]
            whale_long_pct = float(last_top.get("longAccount", 0.5)) * 100.0
            whale_ratio = float(last_top.get("longShortRatio", 1.0))

        retail_long_pct, retail_ratio = 50.0, 1.0
        if glob_r.status_code == 200 and glob_r.json():
            last_glob = glob_r.json()[-1]
            retail_long_pct = float(last_glob.get("longAccount", 0.5)) * 100.0
            retail_ratio = float(last_glob.get("longShortRatio", 1.0))

        perp_taker_ratio = 1.0
        if tkr_r.status_code == 200 and tkr_r.json():
            perp_taker_ratio = float(tkr_r.json()[-1].get("buySellRatio", 1.0))

        # Positioning Regime Diagnosis
        whale_vs_retail = whale_long_pct - retail_long_pct
        if funding_8h > 0.04 and retail_long_pct > 68:
            positioning_signal = "CROWDED LONG / LONG SQUEEZE RISK"
            positioning_desc = f"Funding tinggi ({funding_8h:+.4f}%/8j) + Ritel terlalu Long ({retail_long_pct:.1f}%) — rawan likuidasi long"
        elif funding_8h < -0.01:
            positioning_signal = "NEGATIVE FUNDING / SHORT SQUEEZE SETUP"
            positioning_desc = f"Funding negatif ({funding_8h:+.4f}%/8j) — short membayar long, bahan bakar short squeeze"
        elif whale_vs_retail >= 5.0:
            positioning_signal = "WHALE LONG ACCUMULATION"
            positioning_desc = f"Top Trader Long ({whale_long_pct:.1f}%) melampaui Ritel ({retail_long_pct:.1f}%) — bias institusi bullish"
        elif whale_vs_retail <= -8.0 and retail_long_pct > 65:
            positioning_signal = "SMART MONEY HEDGING / RETAIL FOMO"
            positioning_desc = f"Ritel agresif Long ({retail_long_pct:.1f}%) sementara Top Trader lebih konservatif ({whale_long_pct:.1f}%)"
        else:
            positioning_signal = "BALANCED DERIVATIVES CARRY"
            positioning_desc = f"Funding sehat ({funding_8h:+.4f}%/8j, ~{funding_ann:+.1f}%/thn) tanpa kepadatan leverage ekstrem"

        out = {
            "symbol": bsym,
            "source": "Binance Perpetual Futures Live",
            "markPrice": round(mark_p, 4),
            "indexPrice": round(index_p, 4),
            "basisBps": round(basis_bps, 2),
            "fundingRate8hPct": round(funding_8h, 4),
            "annualizedFundingPct": round(funding_ann, 2),
            "openInterestContracts": round(oi_contracts, 2),
            "openInterestUsd": round(oi_usd, 2),
            "whaleLongPct": round(whale_long_pct, 1),
            "whaleShortPct": round(100.0 - whale_long_pct, 1),
            "whaleLsRatio": round(whale_ratio, 2),
            "retailLongPct": round(retail_long_pct, 1),
            "retailShortPct": round(100.0 - retail_long_pct, 1),
            "retailLsRatio": round(retail_ratio, 2),
            "perpTakerBuySellRatio": round(perp_taker_ratio, 3),
            "positioningSignal": positioning_signal,
            "positioningDesc": positioning_desc,
        }
        set_cache(cache_key, out)
        return out
    except Exception as e:
        print(f"Derivatives fetch error [{bsym}]: {e}")
        return None


# ── Stablecoin Liquidity, Mint/Burn & Peg Health Engine ─────────────────────

def fetch_stablecoin_intelligence() -> dict:
    """
    Fetch institutional Stablecoin supply, 1d/7d/30d net mint/burn capital flows,
    dominance, chain distribution, and real-time peg deviations (in bps) from DefiLlama.
    """
    cached = get_cached("stablecoin_intel", ttl_seconds=180)
    if cached is not None:
        return cached

    usd_idr = get_usd_idr_rate()
    try:
        with httpx.Client(timeout=10.0, headers=HTTP_HEADERS) as client:
            r = client.get("https://stablecoins.llama.fi/stablecoins?includePrices=true")
            r.raise_for_status()
            payload = r.json()

        pegged_assets = payload.get("peggedAssets", [])
        total_mcap = 0.0
        total_prev_day = 0.0
        total_prev_week = 0.0
        total_prev_month = 0.0

        parsed_rows = []
        for a in pegged_assets:
            peg_type = a.get("pegType", "")
            circ = float((a.get("circulating") or {}).get("peggedUSD") or 0.0)
            if peg_type != "peggedUSD" or circ < 50_000_000:
                continue

            prev_d = float((a.get("circulatingPrevDay") or {}).get("peggedUSD") or circ)
            prev_w = float((a.get("circulatingPrevWeek") or {}).get("peggedUSD") or circ)
            prev_m = float((a.get("circulatingPrevMonth") or {}).get("peggedUSD") or circ)

            total_mcap += circ
            total_prev_day += prev_d
            total_prev_week += prev_w
            total_prev_month += prev_m

            price = float(a.get("price") or 1.0)
            dev_bps = (price - 1.0) * 10_000.0
            abs_bps = abs(dev_bps)
            if abs_bps < 15:
                peg_status = "HEALTHY"
            elif abs_bps < 50:
                peg_status = "WATCH"
            else:
                peg_status = "DEPEG ALERT"

            flow_1d = circ - prev_d
            flow_7d = circ - prev_w
            flow_30d = circ - prev_m

            chains = a.get("chains") or []
            parsed_rows.append({
                "symbol": a.get("symbol", ""),
                "appSymbol": f"{a.get('symbol', '').upper()}-USD",
                "name": a.get("name", ""),
                "mechanism": a.get("pegMechanism", "fiat-backed"),
                "price": round(price, 5),
                "priceIdr": round(price * usd_idr, 2),
                "pegDeviationBps": round(dev_bps, 2),
                "pegStatus": peg_status,
                "circulatingUsd": round(circ, 2),
                "flow1dUsd": round(flow_1d, 2),
                "flow7dUsd": round(flow_7d, 2),
                "flow30dUsd": round(flow_30d, 2),
                "change7dPct": round((flow_7d / prev_w * 100.0) if prev_w > 0 else 0.0, 2),
                "change30dPct": round((flow_30d / prev_m * 100.0) if prev_m > 0 else 0.0, 2),
                "topChains": chains[:4],
            })

        parsed_rows.sort(key=lambda x: x["circulatingUsd"], reverse=True)
        top_stables = parsed_rows[:10]
        for row in top_stables:
            row["dominancePct"] = round(row["circulatingUsd"] / total_mcap * 100.0, 2) if total_mcap > 0 else 0.0

        net_1d = total_mcap - total_prev_day
        net_7d = total_mcap - total_prev_week
        net_30d = total_mcap - total_prev_month

        if net_7d > 1_000_000_000:
            flow_regime = "STRONG MINTING (DRY POWDER INFLOW)"
            flow_desc = f"Net minting +${net_7d/1e9:.2f}B dalam 7 hari — institusi mencetak likuiditas baru ke pasar crypto (Bullish Liquidity)"
        elif net_7d > 100_000_000:
            flow_regime = "MODERATE LIQUIDITY EXPANSION"
            flow_desc = f"Suplai stablecoin bertambah +${net_7d/1e6:.0f}M (7 hari) — dukungan likuiditas beli tetap positif"
        elif net_7d < -500_000_000:
            flow_regime = "NET REDEMPTION / CAPITAL OUTFLOW"
            flow_desc = f"Net burn ${net_7d/1e6:.0f}M (7 hari) — penarikan modal kembali ke fiat / T-Bills (Defensif)"
        else:
            flow_regime = "NEUTRAL / STABLE LIQUIDITY POOL"
            flow_desc = f"Perubahan suplai 7 hari relatif datar (${net_7d/1e6:+.0f}M) — rotasi internal antar aset"

        usdt_dom = next((x["dominancePct"] for x in top_stables if x["symbol"] == "USDT"), 0.0)
        usdc_dom = next((x["dominancePct"] for x in top_stables if x["symbol"] == "USDC"), 0.0)

        out = {
            "source": "DefiLlama Institutional Stablecoin Monitor + FX",
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "usdIdrRate": usd_idr,
            "totalCirculatingUsd": round(total_mcap, 2),
            "netMint1dUsd": round(net_1d, 2),
            "netMint7dUsd": round(net_7d, 2),
            "netMint30dUsd": round(net_30d, 2),
            "usdtDominancePct": usdt_dom,
            "usdcDominancePct": usdc_dom,
            "liquidityRegime": flow_regime,
            "liquidityNarrative": flow_desc,
            "stablecoins": top_stables,
        }
        set_cache("stablecoin_intel", out)
        return out
    except Exception as e:
        print(f"Stablecoin intel error: {e}")
        return {
            "source": "Fallback",
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "usdIdrRate": usd_idr,
            "totalCirculatingUsd": 0,
            "netMint1dUsd": 0,
            "netMint7dUsd": 0,
            "netMint30dUsd": 0,
            "liquidityRegime": "UNAVAILABLE",
            "liquidityNarrative": "Data suplai stablecoin sedang dimuat ulang.",
            "stablecoins": [],
        }


# ── Global Macro Regime, Sentiment & Sector Rotation (RRG) ──────────────────

def fetch_fear_and_greed() -> dict:
    cached = get_cached("crypto_fng", ttl_seconds=300)
    if cached is not None:
        return cached
    try:
        with httpx.Client(timeout=6.0, headers=HTTP_HEADERS) as client:
            r = client.get("https://api.alternative.me/fng/?limit=7")
            if r.status_code == 200:
                items = r.json().get("data", [])
                if items:
                    curr = items[0]
                    prev = items[1] if len(items) > 1 else curr
                    out = {
                        "value": int(curr["value"]),
                        "classification": curr["value_classification"],
                        "prevValue": int(prev["value"]),
                        "history": [{"value": int(x["value"]), "label": x["value_classification"]} for x in items],
                    }
                    set_cache("crypto_fng", out)
                    return out
    except Exception:
        pass
    return {"value": 50, "classification": "Neutral", "prevValue": 50, "history": []}


def _fetch_macro_item(bm: dict) -> dict | None:
    try:
        df = _fetch_yf_ohlcv(bm["symbol"], "3mo")
        if df is None or len(df) < 5:
            return None
        closes = df["close"].astype(float).values
        last = float(closes[-1])
        prev = float(closes[-2]) if len(closes) > 1 else last
        c5 = float(closes[-6]) if len(closes) > 5 else closes[0]
        c20 = float(closes[-21]) if len(closes) > 20 else closes[0]
        return {
            "symbol": bm["symbol"],
            "label": bm["label"],
            "name": bm["name"],
            "category": bm["category"],
            "unit": bm["unit"],
            "price": round(last, 2),
            "change1dPct": round((last - prev) / prev * 100.0, 2) if prev else 0.0,
            "change5dPct": round((last - c5) / c5 * 100.0, 2) if c5 else 0.0,
            "change20dPct": round((last - c20) / c20 * 100.0, 2) if c20 else 0.0,
        }
    except Exception:
        return None


def fetch_macro_and_rotation() -> dict:
    """
    Synthesizes Global Cross-Asset Macro (IHSG, USD/IDR, DXY, US10Y, VIX, Gold, S&P500, BTC),
    Crypto Fear & Greed, Stablecoin Net Minting, and Sector Relative Rotation (RRG).
    """
    cached = get_cached("macro_rotation_v4", ttl_seconds=180)
    if cached is not None:
        return cached

    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_fetch_macro_item, bm) for bm in MACRO_BENCHMARKS]
        macro_items = [f.result() for f in futs if f.result() is not None]

    by_sym = {m["symbol"]: m for m in macro_items}
    fng = fetch_fear_and_greed()
    stables = fetch_stablecoin_intelligence()

    # Quantitative Risk-On / Risk-Off & EM Foreign Flow Diagnosis
    risk_score = 50.0
    drivers: list[str] = []

    dxy = by_sym.get("DX-Y.NYB")
    usdidr = by_sym.get("USDIDR=X")
    us10y = by_sym.get("^TNX")
    vix = by_sym.get("^VIX")
    gold = by_sym.get("GC=F")
    sp500 = by_sym.get("^GSPC")
    ihsg = by_sym.get("^JKSE")
    btc = by_sym.get("BTC-USD")

    if dxy:
        if dxy["change5dPct"] > 0.6:
            risk_score -= 10
            drivers.append(f"DXY menguat +{dxy['change5dPct']:.2f}% (5H) — likuiditas global tertarik ke USD (tekanan bagi EM/IDX & Crypto)")
        elif dxy["change5dPct"] < -0.6:
            risk_score += 10
            drivers.append(f"DXY melemah {dxy['change5dPct']:.2f}% (5H) — pelonggaran dolar mendukung arus masuk aset berisiko")

    if usdidr:
        if usdidr["change5dPct"] > 0.5:
            risk_score -= 9
            drivers.append(f"Rupiah terdepresiasi ke Rp{usdidr['price']:,.0f} (+{usdidr['change5dPct']:.2f}% 5H) — waspada net foreign sell di perbankan big-cap IDX")
        elif usdidr["change5dPct"] < -0.4:
            risk_score += 8
            drivers.append(f"Rupiah menguat ke Rp{usdidr['price']:,.0f} ({usdidr['change5dPct']:.2f}% 5H) — katalis positif inflow asing ke IHSG")

    if vix:
        if vix["price"] > 22:
            risk_score -= 12
            drivers.append(f"Indeks ketakutan VIX tinggi di {vix['price']:.1f} — institusi global meningkatkan lindung nilai (Risk-Off)")
        elif vix["price"] < 16.5:
            risk_score += 8
            drivers.append(f"VIX rendah di {vix['price']:.1f} — volatilitas Wall Street tenang (Risk-On konstruktif)")

    if us10y and us10y["change5dPct"] > 2.5:
        risk_score -= 7
        drivers.append(f"Yield US 10Y naik ke {us10y['price']:.2f}% — biaya modal global mengetat")

    if stables.get("netMint7dUsd", 0) > 500_000_000:
        risk_score += 9
        drivers.append(f"Stablecoin net mint +${stables['netMint7dUsd']/1e9:.2f}B (7H) — modal segar masuk ekosistem aset digital")
    elif stables.get("netMint7dUsd", 0) < -300_000_000:
        risk_score -= 8
        drivers.append(f"Stablecoin net burn ${stables['netMint7dUsd']/1e6:.0f}M (7H) — kontraksi likuiditas crypto")

    if sp500 and sp500["change5dPct"] > 0.8:
        risk_score += 6
    if btc and btc["change5dPct"] > 2.5:
        risk_score += 6

    risk_score = int(np.clip(round(risk_score), 5, 95))
    if risk_score >= 64:
        regime = "RISK-ON LIQUIDITY EXPANSION"
        allocation_hint = "Arus uang mengalir ke Ekuitas Growth, Big-Cap IDX, dan Top-Tier Crypto. Manfaatkan pullback di aset Leading."
    elif risk_score <= 38:
        regime = "DEFENSIVE / DOLLAR & SAFE-HAVEN ROTATION"
        allocation_hint = "Arus uang berputar ke USD Stablecoin (T-Bill yield), Emas (Gold/PAXG), dan saham defensif komoditas/kas tebal."
    else:
        regime = "SELECTIVE / TACTICAL ROTATION"
        allocation_hint = "Pasar selektif — uang berputar antar sektor spesifik (lihat matriks RRG). Disiplin entry di sekitar POC/VAL."

    # Sector Relative Rotation (RRG-Lite) using representative liquid leaders for fast response
    sector_leaders = {
        "Finance (Big Banks)": "BBCA.JK",
        "Energy & Coal": "ADRO.JK",
        "Basic Materials & Gold/Nickel": "AMMN.JK",
        "Telekomunikasi": "TLKM.JK",
        "Consumer Staples": "ICBP.JK",
        "Retail & Lifestyle": "MAPI.JK",
        "Healthcare": "KLBF.JK",
        "Property": "BSDE.JK",
        "Otomotif & Alat Berat": "ASII.JK",
        "Technology": "GOTO.JK",
    }

    ihsg_5d = ihsg["change5dPct"] if ihsg else 0.0
    ihsg_20d = ihsg["change20dPct"] if ihsg else 0.0

    def _calc_rrg(item):
        sec_name, rep_sym = item
        df, _ = fetch_asset_ohlcv(rep_sym, "3mo")
        if df is None or len(df) < 22:
            return None
        c = df["close"].astype(float).values
        ret5 = (c[-1] - c[-6]) / c[-6] * 100.0
        ret20 = (c[-1] - c[-21]) / c[-21] * 100.0
        rs_20 = ret20 - ihsg_20d   # Relative Strength vs IHSG
        rs_mom = ret5 - ihsg_5d    # Short-term Relative Momentum vs IHSG
        if rs_20 >= 0 and rs_mom >= 0:
            quad = "LEADING"
        elif rs_20 < 0 and rs_mom >= 0:
            quad = "IMPROVING"
        elif rs_20 >= 0 and rs_mom < 0:
            quad = "WEAKENING"
        else:
            quad = "LAGGING"
        return {
            "sector": sec_name,
            "proxy": rep_sym.replace(".JK", ""),
            "return5dPct": round(ret5, 2),
            "return20dPct": round(ret20, 2),
            "rsVsBenchmark20d": round(rs_20, 2),
            "rsMomentum5d": round(rs_mom, 2),
            "quadrant": quad,
        }

    with ThreadPoolExecutor(max_workers=6) as pool:
        rrg_futs = [pool.submit(_calc_rrg, it) for it in sector_leaders.items()]
        idx_rrg = [f.result() for f in rrg_futs if f.result() is not None]

    out = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "macroRiskScore": risk_score,
        "macroRegime": regime,
        "allocationNarrative": allocation_hint,
        "keyDrivers": drivers,
        "benchmarks": macro_items,
        "cryptoFearGreed": fng,
        "stablecoinSummary": {
            "totalCirculatingUsd": stables.get("totalCirculatingUsd", 0),
            "netMint7dUsd": stables.get("netMint7dUsd", 0),
            "netMint30dUsd": stables.get("netMint30dUsd", 0),
            "regime": stables.get("liquidityRegime", ""),
        },
        "idxSectorRotation": idx_rrg,
    }
    set_cache("macro_rotation_v4", out)
    return out


# ── Real-Time News, Catalyst & Sentiment Aggregator ─────────────────────────

BULLISH_TERMS = [
    "melonjak", "melesat", "naik", "menguat", "rekor", "laba", "untung", "dividen", "buyback",
    "akumulasi", "inflow", "ekspansi", "surplus", "bullish", "surge", "rally", "soar", "gain",
    "breakout", "approval", "etf inflow", "mint", "adoption", "upgrade", "partnership", "growth",
    "outperform", "rebound", "tertinggi", "optimis",
]

BEARISH_TERMS = [
    "anjlok", "ambruk", "turun", "melemah", "rugi", "koreksi", "outflow", "inflasi", "defisit",
    "bearish", "plunge", "drop", "crash", "hack", "exploit", "depeg", "lawsuit", "sec", "liquidation",
    "sell-off", "dump", "tertekan", "suspend", "pailit", "utang", "resesi", "tarif", "perang",
]

CATALYST_RULES = [
    ("DIVIDEN & BUYBACK", ["dividen", "buyback", "rups", "cum date", "dividend"]),
    ("LABA & LAPORAN KEUANGAN", ["laba", "pendapatan", "kinerja", "kuartal", "earnings", "revenue", "profit"]),
    ("BI RATE / THE FED / MAKRO", ["suku bunga", "bi rate", "the fed", "powell", "inflasi", "cpi", "rupiah", "kurs", "treasury", "fomc"]),
    ("ETF & ARUS INSTITUSI", ["etf", "blackrock", "whale", "institutional", "inflow", "asing", "foreign", "microstrategy"]),
    ("STABLECOIN & LIKUIDITAS", ["usdt", "usdc", "stablecoin", "tether", "circle", "mint", "liquidity", "pyusd", "rlusd"]),
    ("REGULASI & KEBIJAKAN", ["ojk", "bei", "pajak", "regulasi", "sec", "undang", "aturan", "sanksi", "tarif"]),
    ("KOMODITAS & ENERGI", ["emas", "gold", "batu bara", "nikel", "minyak", "oil", "cpo", "tembaga"]),
]


def _clean_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = html.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def _tag_headline(title: str, summary: str = "") -> tuple[str, int, list[str]]:
    blob = f"{title} {summary}".lower()
    bull_hits = sum(1 for w in BULLISH_TERMS if w in blob)
    bear_hits = sum(1 for w in BEARISH_TERMS if w in blob)
    diff = bull_hits - bear_hits
    if diff >= 1:
        sentiment = "BULLISH"
        score = min(95, 58 + diff * 12)
    elif diff <= -1:
        sentiment = "BEARISH"
        score = max(5, 42 + diff * 12)
    else:
        sentiment = "NEUTRAL"
        score = 50

    tags = []
    for label, kws in CATALYST_RULES:
        if any(k in blob for k in kws):
            tags.append(label)
    if not tags:
        tags.append("MARKET UPDATE")
    return sentiment, score, tags[:2]


def _parse_rss_feed(url: str, source_name: str, market_tag: str, max_items: int = 18) -> list[dict]:
    try:
        with httpx.Client(timeout=7.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
            r = client.get(url)
            if r.status_code != 200:
                return []
            feed = feedparser.parse(r.text)
        items = []
        for entry in feed.entries[:max_items]:
            title = _clean_html(entry.get("title", ""))
            if not title:
                continue
            summary = _clean_html(entry.get("summary", "") or entry.get("description", ""))[:220]
            link = entry.get("link", "")
            pub = entry.get("published", "") or entry.get("updated", "")
            sentiment, s_score, catalysts = _tag_headline(title, summary)
            items.append({
                "title": title,
                "summary": summary,
                "link": link,
                "published": pub,
                "source": source_name,
                "market": market_tag,
                "sentiment": sentiment,
                "sentimentScore": s_score,
                "catalysts": catalysts,
            })
        return items
    except Exception as e:
        print(f"RSS error [{source_name}]: {e}")
        return []


def fetch_market_news(category: str = "all", symbol: str | None = None) -> dict:
    """
    Aggregate real-time financial news across Indonesian Market (CNBC Indonesia)
    and Global Crypto/Macro (CoinTelegraph, CoinDesk) + optional symbol-specific news.
    """
    cache_key = f"news_v4_{category}_{symbol or ''}"
    cached = get_cached(cache_key, ttl_seconds=180)
    if cached is not None:
        return cached

    feeds_to_load = []
    cat = category.lower()
    if cat in ("all", "idx", "macro"):
        feeds_to_load.append(("https://www.cnbcindonesia.com/market/rss", "CNBC Indonesia Market", "idx"))
    if cat in ("all", "crypto", "stablecoin", "macro"):
        feeds_to_load.append(("https://cointelegraph.com/rss", "CoinTelegraph", "crypto"))
        feeds_to_load.append(("https://www.coindesk.com/arc/outboundfeeds/rss/", "CoinDesk", "crypto"))

    articles: list[dict] = []
    with ThreadPoolExecutor(max_workers=max(1, len(feeds_to_load))) as pool:
        futs = [pool.submit(_parse_rss_feed, u, s, m) for u, s, m in feeds_to_load]
        for f in futs:
            articles.extend(f.result())

    # Optional ticker-specific news from Yahoo Finance
    if symbol:
        meta = classify_symbol(symbol)
        try:
            yf_news = yf.Ticker(meta["yfSymbol"]).news or []
            for item in yf_news[:8]:
                content = item.get("content") if isinstance(item.get("content"), dict) else item
                title = content.get("title") or item.get("title", "")
                if not title:
                    continue
                summary = _clean_html(content.get("summary", "") or "")[:220]
                canon = content.get("canonicalUrl") or {}
                link = canon.get("url") if isinstance(canon, dict) else item.get("link", "")
                provider = content.get("provider") or {}
                src = provider.get("displayName") if isinstance(provider, dict) else item.get("publisher", "Yahoo Finance")
                pub = content.get("pubDate") or ""
                sentiment, s_score, catalysts = _tag_headline(title, summary)
                articles.insert(0, {
                    "title": title,
                    "summary": summary,
                    "link": link,
                    "published": str(pub),
                    "source": f"{src} ({meta['symbol']})",
                    "market": meta["market"],
                    "sentiment": sentiment,
                    "sentimentScore": s_score,
                    "catalysts": catalysts,
                    "isSymbolSpecific": True,
                })
        except Exception:
            pass

    # Deduplicate by title
    seen = set()
    deduped = []
    for a in articles:
        key = a["title"].lower()[:60]
        if key in seen:
            continue
        seen.add(key)
        deduped.append(a)

    bull_c = sum(1 for a in deduped if a["sentiment"] == "BULLISH")
    bear_c = sum(1 for a in deduped if a["sentiment"] == "BEARISH")
    neut_c = sum(1 for a in deduped if a["sentiment"] == "NEUTRAL")
    denom = max(1, bull_c + bear_c)
    pulse_score = int(round(50 + ((bull_c - bear_c) / denom) * 40)) if (bull_c + bear_c) > 0 else 50

    out = {
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "totalArticles": len(deduped),
        "sentimentPulse": {
            "score": pulse_score,
            "label": "OPTIMIS / BULLISH" if pulse_score >= 58 else ("WASPADA / BEARISH" if pulse_score <= 42 else "NETRAL / CAMPURAN"),
            "bullishCount": bull_c,
            "bearishCount": bear_c,
            "neutralCount": neut_c,
        },
        "articles": deduped[:36],
    }
    set_cache(cache_key, out)
    return out
