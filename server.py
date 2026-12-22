"""
server.py — Multi-Market Institutional Quant, Capital Flow & Macro Research Backend (v4.0)
==========================================================================================
Covers:
- IDX Equities (Saham Indonesia — BEI Fraksi Harga resmi SK Kep-00023/BEI/04-2016)
- Top-Tier Global Cryptocurrencies (Spot Taker Orderflow CVD + Perpetual Futures Funding/OI/Whale L-S)
- Top-Tier Stablecoins & Safe-Haven Pegs (DefiLlama Circulating Supply, Mint/Burn Flows, Peg Bps)
- Global Cross-Asset Macro Regime, Sector Relative Rotation (RRG), & Live News Catalyst NLP
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
import os

from fastapi import FastAPI, HTTPException, Query, Request, Response, Depends
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
import numpy as np
import pandas as pd
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from backend.data_providers import (
    fetch_asset_ohlcv,
    fetch_crypto_derivatives,
    fetch_macro_and_rotation,
    fetch_market_news,
    fetch_multi_market_quotes,
    fetch_stablecoin_intelligence,
    get_cached,
    get_usd_idr_rate,
    set_cache,
)
from backend.quant_engine import (
    METHODOLOGY_CATALOG,
    compute_capital_flow_and_vsa,
    compute_indicators,
    compute_institutional_entry,
    compute_perspectives_py,
    compute_horizon_theses,
    compute_quant_risk_metrics,
    compute_volume_profile_nodes,
    generate_regime_tech_summary,
)
from backend.universes import (
    CRYPTO_ASSETS,
    MACRO_BENCHMARKS,
    SECTOR_MAP,
    STABLECOIN_ASSETS,
    STOCK_NAMES,
    build_universe_list,
    classify_symbol,
    round_asset_price,
)
from backend.paper_trading import (
    create_portfolio,
    execute_trade,
    init_db,
    list_portfolios,
    portfolio_detail,
    position_symbols,
    monitor_positions,
    create_pending_order,
    pending_order_history,
    cancel_pending_order,
    evaluate_pending_orders,
    trade_history,
)
from backend.research_agents import run_research_desk
from backend.auth import authenticate, create_user, init_auth_db, revoke_session, session_user, setup_required

# ── Rate Limiter & App ──────────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address)

app = FastAPI(
    title="NexusQuant Multi-Market Research Engine (IDX • Crypto • Stablecoins • Macro)",
    version="4.0.0",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("ALLOWED_ORIGINS", "*").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

init_db()
init_auth_db()


class PortfolioCreate(BaseModel):
    name: str = Field(default="Paper Portfolio", max_length=80)
    initialCash: float = Field(gt=0, le=10_000_000_000_000)
    market: str = Field(default='idx', pattern='^(idx|crypto|stablecoin)$')


class PaperOrder(BaseModel):
    symbol: str = Field(min_length=2, max_length=30)
    side: str
    quantity: float = Field(gt=0)
    price: float = Field(gt=0)
    orderType: str = Field(default="market", pattern="^(market|limit)$")
    feePct: float | None = Field(default=None, ge=0, le=10)
    slippagePct: float | None = Field(default=None, ge=0, le=10)
    stopLoss: float | None = Field(default=None, gt=0)
    takeProfit: float | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=500)
    analysisSnapshot: dict | None = None


class AuthPayload(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=1, max_length=200)


def request_token(request: Request) -> str | None:
    """Read the session token from an Authorization header or the web cookie."""
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
        if token:
            return token
    return request.cookies.get("nq_session")


def request_user(request: Request) -> dict | None:
    return session_user(request_token(request))


def require_user(request: Request):
    if setup_required():
        raise HTTPException(428, "Akun belum dibuat. Silakan setup akun terlebih dahulu.")
    user = request_user(request)
    if not user:
        raise HTTPException(401, "Login diperlukan")
    return user


@app.middleware("http")
async def private_api_gate(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS":
        return await call_next(request)
    if path.startswith("/api/") and not path.startswith("/api/auth/") and path != "/api/health":
        if setup_required():
            return JSONResponse({"detail": "Akun belum dibuat"}, status_code=428)
        if not request_user(request):
            return JSONResponse({"detail": "Login diperlukan"}, status_code=401)
    return await call_next(request)


# ── Candlestick Pattern Detection ───────────────────────────────────────────

def detect_candle_patterns(df: pd.DataFrame) -> list[dict]:
    if len(df) < 3:
        return []
    patterns: list[dict] = []
    c = df.iloc[-1]
    p = df.iloc[-2]
    pp = df.iloc[-3]

    body_c = abs(float(c["close"]) - float(c["open"]))
    range_c = float(c["high"]) - float(c["low"])
    body_p = abs(float(p["close"]) - float(p["open"]))
    range_p = float(p["high"]) - float(p["low"])
    upper_wick = float(c["high"]) - max(float(c["open"]), float(c["close"]))
    lower_wick = min(float(c["open"]), float(c["close"])) - float(c["low"])
    is_bull_c = float(c["close"]) > float(c["open"])
    is_bear_c = float(c["close"]) < float(c["open"])
    is_bull_p = float(p["close"]) > float(p["open"])

    if range_c > 0 and lower_wick > body_c * 2 and upper_wick < max(body_c * 0.35, range_c * 0.1):
        patterns.append({"name": "Hammer / Pinbar", "type": "bullish", "strength": 7, "desc": "Penolakan harga bawah kuat — absorpsi buyer di akhir sesi"})
    if range_c > 0 and upper_wick > body_c * 2 and lower_wick < max(body_c * 0.35, range_c * 0.1) and is_bull_c:
        patterns.append({"name": "Inverted Hammer", "type": "bullish", "strength": 5, "desc": "Uji suplai awal — butuh konfirmasi close sesi berikutnya"})
    if range_c > 0 and upper_wick > body_c * 2 and lower_wick < max(body_c * 0.35, range_c * 0.1) and is_bear_c:
        patterns.append({"name": "Shooting Star", "type": "bearish", "strength": 7, "desc": "Ekor atas panjang — distribusi seller di area resisten"})
    if range_c > 0 and body_c < range_c * 0.1:
        patterns.append({"name": "Doji Equilibrium", "type": "neutral", "strength": 6, "desc": "Keseimbangan buyer & seller — pantau ekspansi volatilitas"})
    if (
        is_bull_c and not is_bull_p
        and float(c["open"]) <= float(p["close"])
        and float(c["close"]) >= float(p["open"])
        and body_c > body_p
    ):
        patterns.append({"name": "Bullish Engulfing", "type": "bullish", "strength": 8, "desc": "Momentum beli menelan candle turun sebelumnya (Nison, 1991)"})
    if (
        is_bear_c and is_bull_p
        and float(c["open"]) >= float(p["close"])
        and float(c["close"]) <= float(p["open"])
        and body_c > body_p
    ):
        patterns.append({"name": "Bearish Engulfing", "type": "bearish", "strength": 8, "desc": "Seller mengambil alih penuh struktur jangka pendek"})
    body_pp = abs(float(pp["close"]) - float(pp["open"]))
    if (
        float(pp["close"]) < float(pp["open"])
        and body_pp > range_p * 0.3
        and body_p < body_pp * 0.35
        and is_bull_c
        and float(c["close"]) > (float(pp["open"]) + float(pp["close"])) / 2
    ):
        patterns.append({"name": "Morning Star", "type": "bullish", "strength": 9, "desc": "Pola 3-candle pembalikan institusi — probabilitas tinggi"})
    if (
        float(pp["close"]) > float(pp["open"])
        and body_pp > range_p * 0.3
        and body_p < body_pp * 0.35
        and is_bear_c
        and float(c["close"]) < (float(pp["open"]) + float(pp["close"])) / 2
    ):
        patterns.append({"name": "Evening Star", "type": "bearish", "strength": 9, "desc": "Pola 3-candle puncak distribusi — sinyal koreksi kuat"})
    if (
        is_bull_c and is_bull_p and float(pp["close"]) > float(pp["open"])
        and float(c["close"]) > float(p["close"]) > float(pp["close"])
    ):
        patterns.append({"name": "Three White Soldiers", "type": "bullish", "strength": 9, "desc": "Akumulasi agresif 3 sesi berturut-turut"})
    if (
        is_bear_c and not is_bull_p and float(pp["close"]) < float(pp["open"])
        and float(c["close"]) < float(p["close"]) < float(pp["close"])
    ):
        patterns.append({"name": "Three Black Crows", "type": "bearish", "strength": 9, "desc": "Tekanan likuidasi 3 sesi berturut-turut"})
    return patterns


# ── Multi-Factor Forecast (Price Math + Capital Flow + Derivatives) ─────────

def compute_multifactor_prediction(
    df: pd.DataFrame,
    indicators: dict,
    candle_patterns: list[dict],
    quant: dict,
    flow: dict,
    meta: dict,
    derivatives: dict | None = None,
) -> dict:
    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last
    lc = float(last["close"])
    pc = float(prev["close"])
    market = meta.get("market", "idx")
    peg = meta.get("pegTarget")

    bull = 0.0
    bear = 0.0
    factors: list[dict] = []

    for pat in candle_patterns:
        w = pat["strength"]
        if pat["type"] == "bullish":
            bull += w
        elif pat["type"] == "bearish":
            bear += w
        factors.append({"factor": f"Candle: {pat['name']}", "bias": pat["type"], "weight": w})

    # Wilder RSI
    rsi_list = indicators.get("rsi", [])
    rsi = rsi_list[-1] if rsi_list and rsi_list[-1] is not None else None
    if rsi is not None:
        if rsi < 30:
            bull += 6
            factors.append({"factor": f"Wilder RSI Oversold ({rsi:.1f})", "bias": "bullish", "weight": 6})
        elif rsi > 74:
            bear += 6
            factors.append({"factor": f"Wilder RSI Overbought ({rsi:.1f})", "bias": "bearish", "weight": 6})
        elif rsi >= 54 and quant.get("regime") == "TRENDING":
            bull += 3
            factors.append({"factor": f"RSI Momentum Positif ({rsi:.1f})", "bias": "bullish", "weight": 3})

    # MACD
    mh_list = indicators.get("macd_histogram", [])
    if len(mh_list) > 1 and mh_list[-1] is not None:
        mh, mhp = mh_list[-1], mh_list[-2]
        if mh > 0 and (mhp is None or mhp <= 0):
            bull += 7
            factors.append({"factor": "MACD Bullish Crossover", "bias": "bullish", "weight": 7})
        elif mh < 0 and (mhp is None or mhp >= 0):
            bear += 7
            factors.append({"factor": "MACD Bearish Crossover", "bias": "bearish", "weight": 7})
        elif mh > (mhp or 0):
            bull += 3
            factors.append({"factor": "Ekspansi Histogram MACD", "bias": "bullish", "weight": 3})
        else:
            bear += 3
            factors.append({"factor": "Kontraksi Histogram MACD", "bias": "bearish", "weight": 3})

    # Trend Structure & Hurst Regime
    s20 = indicators.get("sma20", [None])[-1]
    s50 = indicators.get("sma50", [None])[-1]
    if s20 and s50:
        if lc > s20 > s50:
            bull += 5
            factors.append({"factor": f"Struktur Uptrend (Hurst {quant.get('hurst', 0.5):.2f})", "bias": "bullish", "weight": 5})
        elif lc < s20 < s50:
            bear += 5
            factors.append({"factor": f"Struktur Downtrend (Hurst {quant.get('hurst', 0.5):.2f})", "bias": "bearish", "weight": 5})

    # Capital Flow & Wyckoff VSA Confirmation (Non-Pure-Price Math!)
    cmf = flow.get("cmf20", 0.0)
    if cmf > 0.08:
        bull += 5
        factors.append({"factor": f"Arus Uang Masuk CMF ({cmf:+.2f})", "bias": "bullish", "weight": 5})
    elif cmf < -0.08:
        bear += 5
        factors.append({"factor": f"Arus Uang Keluar CMF ({cmf:+.2f})", "bias": "bearish", "weight": 5})

    if flow.get("vsaSignals"):
        latest_vsa = flow["vsaSignals"][0]
        if latest_vsa["bias"] == "bullish":
            bull += 5
            factors.append({"factor": f"Wyckoff VSA: {latest_vsa['signal']}", "bias": "bullish", "weight": 5})
        elif latest_vsa["bias"] == "bearish":
            bear += 5
            factors.append({"factor": f"Wyckoff VSA: {latest_vsa['signal']}", "bias": "bearish", "weight": 5})

    # Crypto Derivatives Positioning Factor
    if derivatives:
        pos_sig = derivatives.get("positioningSignal", "")
        if "SHORT SQUEEZE" in pos_sig or "WHALE LONG" in pos_sig:
            bull += 5
            factors.append({"factor": f"Derivatif: {pos_sig}", "bias": "bullish", "weight": 5})
        elif "CROWDED LONG" in pos_sig or "SMART MONEY HEDGING" in pos_sig:
            bear += 5
            factors.append({"factor": f"Derivatif: {pos_sig}", "bias": "bearish", "weight": 5})

    total = bull + bear
    bull_pct = (bull / total * 100.0) if total > 0 else 50.0
    confidence = min(94.0, abs(bull_pct - 50.0) * 1.8 + 28.0)

    if market == "stablecoin" and peg == 1.0:
        dev_bps = (lc - 1.0) * 10_000.0
        pred = "PARITAS STABIL ($1.00)" if abs(dev_bps) < 15 else "MEAN-REVERT KE $1.00"
        bias = "neutral"
    elif bull_pct >= 68:
        pred, bias = "NAIK KUAT", "strong-bullish"
    elif bull_pct >= 55:
        pred, bias = "POTENSI NAIK", "bullish"
    elif bull_pct <= 32:
        pred, bias = "TURUN KUAT", "strong-bearish"
    elif bull_pct <= 45:
        pred, bias = "POTENSI TURUN", "bearish"
    else:
        pred, bias = "KONSOLIDASI / SIDEWAYS", "neutral"

    atr_v = indicators.get("atr", [None])[-1] or abs(float(last["high"]) - float(last["low"]))
    exp_high = lc + atr_v * (1.25 if bull_pct > 52 else 0.75)
    exp_low = max(lc * 0.7, lc - atr_v * (1.25 if bull_pct < 48 else 0.75))

    return {
        "prediction": pred,
        "bias": bias,
        "bullishScore": round(bull, 1),
        "bearishScore": round(bear, 1),
        "bullishPct": f"{bull_pct:.1f}",
        "confidence": f"{confidence:.0f}",
        "factors": factors,
        "expectedHigh": round_asset_price(exp_high, market, peg),
        "expectedLow": round_asset_price(exp_low, market, peg),
        "expectedRange": round_asset_price(atr_v, market, peg),
        "lastClose": round_asset_price(lc, market, peg),
    }


def _build_full_analysis(symbol: str, period: str = "6mo", include_series: bool = True) -> dict | None:
    df, meta = fetch_asset_ohlcv(symbol, period)
    if df is None or df.empty or len(df) < 20:
        return None

    indicators = compute_indicators(df)
    if indicators is None:
        return None

    quant = compute_quant_risk_metrics(df, meta)
    vp_nodes = compute_volume_profile_nodes(df, meta)
    flow = compute_capital_flow_and_vsa(df, indicators, meta)
    tech_summary = generate_regime_tech_summary(indicators, df, quant, flow)
    candle_patterns = detect_candle_patterns(df)
    entry_point = compute_institutional_entry(df, indicators, vp_nodes, quant, flow, meta)
    perspectives = compute_perspectives_py(df, indicators, quant, flow)
    theses = compute_horizon_theses(df, indicators, quant, flow, entry_point)

    derivatives = fetch_crypto_derivatives(meta["symbol"]) if meta["market"] == "crypto" else None

    stable_peg = None
    if meta["market"] == "stablecoin":
        st_intel = fetch_stablecoin_intelligence()
        llama_sym = (meta.get("llamaSymbol") or "").upper()
        matched = next(
            (s for s in st_intel.get("stablecoins", []) if s["symbol"].upper() == llama_sym),
            None,
        )
        last_close = float(df["close"].iloc[-1])
        peg_t = meta.get("pegTarget")
        stable_peg = {
            "pegTarget": peg_t,
            "mechanism": meta.get("mechanism"),
            "currentPrice": round(last_close, 5),
            "pegDeviationBps": round((last_close - peg_t) * 10_000.0, 2) if peg_t else None,
            "llamaData": matched,
        }

    prediction = compute_multifactor_prediction(
        df, indicators, candle_patterns, quant, flow, meta, derivatives
    )

    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last
    lc = float(last["close"])
    pc = float(prev["close"])
    chg_pct = ((lc - pc) / pc * 100.0) if pc > 0 else 0.0

    avg_vol = float(df["volume"].iloc[-20:].mean())
    today_vol = float(last["volume"])
    vol_ratio = today_vol / avg_vol if avg_vol > 0 else 1.0
    vol5 = float(df["volume"].iloc[-5:].mean())
    vol10 = float(df["volume"].iloc[-10:].mean())
    vol_trend = "MENINGKAT" if vol5 > vol10 * 1.18 else ("MENURUN" if vol5 < vol10 * 0.82 else "STABIL")
    pv_align = "SELARAS" if ((lc >= pc and vol_ratio >= 1.0) or (lc < pc and vol_ratio < 0.95)) else "DIVERGEN"

    usd_idr = get_usd_idr_rate()

    out = {
        "symbol": meta["symbol"],
        "meta": meta,
        "usdIdrRate": usd_idr,
        "lastPrice": round_asset_price(lc, meta["market"], meta.get("pegTarget")),
        "lastPriceIdr": round(lc * usd_idr, 2) if meta["currency"] == "USD" else round(lc, 2),
        "changePercent": round(chg_pct, 3 if meta["market"] == "stablecoin" else 2),
        "date": df.index[-1].strftime("%Y-%m-%d"),
        "quantMetrics": quant,
        "capitalFlow": flow,
        "derivatives": derivatives,
        "stablecoinPeg": stable_peg,
        "techSummary": tech_summary,
        "candlePatterns": candle_patterns,
        "volumeProfile": {
            "todayVolume": round(today_vol, 2),
            "avgVolume": round(avg_vol, 2),
            "volumeRatio": round(vol_ratio, 2),
            "volumeTrend": vol_trend,
            "priceVolumeCorrelation": pv_align,
            "isUnusual": vol_ratio > 1.8,
            "poc": vp_nodes["poc"],
            "vah": vp_nodes["vah"],
            "val": vp_nodes["val"],
            "bins": vp_nodes["bins"] if include_series else [],
        },
        "prediction": prediction,
        "entryPoint": entry_point,
        "perspectives": perspectives,
        "horizonTheses": theses,
    }
    if include_series:
        out["indicators"] = indicators
    else:
        out["lastRsi"] = indicators["rsi"][-1] if indicators.get("rsi") else None
    return out


# ── API Endpoints ───────────────────────────────────────────────────────────

@app.get("/api/health")
def health(request: Request):
    return {
        "status": "ok",
        "engine": "NexusQuant Python/FastAPI v4.0",
        "markets": ["idx", "crypto", "stablecoin", "macro"],
        "usdIdrRate": get_usd_idr_rate(),
        "methodologies": len(METHODOLOGY_CATALOG),
        "time": datetime.now(timezone.utc).isoformat(),
        "authSetupRequired": setup_required(),
        "authenticated": request_user(request) is not None,
    }


@app.get("/api/auth/status")
def auth_status(request: Request):
    user = request_user(request)
    return {"setupRequired": setup_required(), "authenticated": user is not None, "user": {"username": user["username"]} if user else None}


@app.post("/api/auth/setup")
def auth_setup(payload: AuthPayload, response: Response):
    try:
        create_user(payload.username, payload.password)
        token = authenticate(payload.username, payload.password)
        response.set_cookie("nq_session", token, max_age=14*86400, httponly=True, samesite="strict", secure=os.getenv("NQ_HTTPS") == "1")
        return {"authenticated": True, "username": payload.username, "token": token}
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/auth/login")
def auth_login(payload: AuthPayload, response: Response):
    try:
        token = authenticate(payload.username, payload.password)
        response.set_cookie("nq_session", token, max_age=14*86400, httponly=True, samesite="strict", secure=os.getenv("NQ_HTTPS") == "1")
        return {"authenticated": True, "username": payload.username, "token": token}
    except ValueError as exc:
        raise HTTPException(401, str(exc))


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    revoke_session(request_token(request))
    response.delete_cookie("nq_session")
    return {"authenticated": False}


@app.get("/api/paper/portfolios")
def paper_portfolios(user=Depends(require_user)):
    return {"portfolios": list_portfolios()}


@app.post("/api/paper/portfolios")
def paper_create_portfolio(payload: PortfolioCreate, user=Depends(require_user)):
    try:
        return create_portfolio(payload.name, payload.initialCash, payload.market)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/paper/portfolios/{portfolio_id}")
def paper_portfolio(portfolio_id: int, user=Depends(require_user)):
    try:
        symbols = position_symbols(portfolio_id)
        pending = pending_order_history(portfolio_id, active_only=True)
        quote_symbols = list(dict.fromkeys(symbols + [row["symbol"] for row in pending]))
        quotes = fetch_multi_market_quotes(quote_symbols) if quote_symbols else []
        prices = {q["symbol"]: q.get("regularMarketPrice") for q in quotes if q.get("regularMarketPrice") is not None and math.isfinite(float(q.get("regularMarketPrice")))}
        evaluate_pending_orders(portfolio_id, prices)
        monitor_positions(portfolio_id, prices)
        return portfolio_detail(portfolio_id, prices)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/paper/portfolios/{portfolio_id}/trades")
def paper_trades(portfolio_id: int, user=Depends(require_user)):
    return {"trades": trade_history(portfolio_id)}


@app.post("/api/paper/portfolios/{portfolio_id}/orders")
def paper_order(portfolio_id: int, payload: PaperOrder, user=Depends(require_user)):
    try:
        if payload.orderType == "limit":
            return {"order": create_pending_order(portfolio_id, payload.model_dump()), "status": "pending"}
        quotes = fetch_multi_market_quotes([payload.symbol])
        live = quotes[0].get("regularMarketPrice") if quotes else None
        if live is not None and not math.isfinite(float(live)): live = None
        return execute_trade(portfolio_id, payload.model_dump(), {payload.symbol.upper(): live} if live else None)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/paper/portfolios/{portfolio_id}/orders")
def paper_orders(portfolio_id: int, user=Depends(require_user)):
    return {"orders": pending_order_history(portfolio_id)}


@app.delete("/api/paper/portfolios/{portfolio_id}/orders/{order_id}")
def paper_cancel_order(portfolio_id: int, order_id: int, user=Depends(require_user)):
    try:
        return cancel_pending_order(portfolio_id, order_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/methodology")
def get_methodology():
    return {
        "count": len(METHODOLOGY_CATALOG),
        "methodologies": METHODOLOGY_CATALOG,
    }


@app.get("/api/research/{symbol}")
@limiter.limit("20/minute")
def research_desk(request: Request, symbol: str, period: str = "6mo"):
    analysis = _build_full_analysis(symbol, period, include_series=False)
    if not analysis:
        raise HTTPException(404, f"Insufficient market data for {symbol}")
    macro = fetch_macro_and_rotation()
    stable = fetch_stablecoin_intelligence()
    news = fetch_market_news(category=classify_symbol(symbol).get("market", "all"), symbol=symbol)
    return run_research_desk(analysis, macro, stable, news)


@app.get("/api/universes")
def get_universes(market: str = Query("all")):
    items = build_universe_list(market)
    sectors = sorted(list({it["sector"] for it in items}))
    return {
        "market": market,
        "count": len(items),
        "sectors": sectors,
        "usdIdrRate": get_usd_idr_rate(),
        "assets": items,
        "macroBenchmarks": MACRO_BENCHMARKS,
    }


@app.get("/api/idx-stocks")
@limiter.limit("30/minute")
def get_idx_stocks(request: Request):
    stocks = build_universe_list("idx")
    return {"stocks": stocks, "lastUpdated": datetime.now(timezone.utc).isoformat()}


@app.get("/api/chart/{symbol}")
@limiter.limit("120/minute")
def get_chart(request: Request, symbol: str, range: str = "6mo", interval: str = "1d"):
    df, meta = fetch_asset_ohlcv(symbol, range)
    if df is None or df.empty:
        raise HTTPException(404, f"No OHLCV data for {symbol}")

    market = meta["market"]
    peg = meta.get("pegTarget")
    has_tb = "taker_buy_volume" in df.columns

    data = []
    for idx, row in df.iterrows():
        try:
            o = round_asset_price(float(row["open"]), market, peg)
            h = round_asset_price(float(row["high"]), market, peg)
            l = round_asset_price(float(row["low"]), market, peg)
            c = round_asset_price(float(row["close"]), market, peg)
            v = float(row["volume"]) if pd.notna(row["volume"]) else 0.0
            tb = float(row["taker_buy_volume"]) if has_tb and pd.notna(row["taker_buy_volume"]) else None
            data.append({
                "time": int(idx.timestamp()),
                "date": idx.strftime("%Y-%m-%d"),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": round(v, 2),
                "takerBuyVolume": round(tb, 2) if tb is not None else None,
            })
        except (ValueError, TypeError):
            continue

    if not data:
        raise HTTPException(404, f"No valid OHLCV rows for {symbol}")

    lc = data[-1]["close"]
    pc = data[-2]["close"] if len(data) > 1 else lc
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": meta["symbol"],
                        "name": meta["name"],
                        "sector": meta["sector"],
                        "market": meta["market"],
                        "currency": meta["currency"],
                        "exchangeName": meta["exchange"],
                        "regularMarketPrice": lc,
                        "previousClose": pc,
                        "usdIdrRate": get_usd_idr_rate(),
                    },
                    "timestamp": [d["time"] for d in data],
                    "indicators": {
                        "quote": [
                            {
                                "open": [d["open"] for d in data],
                                "high": [d["high"] for d in data],
                                "low": [d["low"] for d in data],
                                "close": [d["close"] for d in data],
                                "volume": [d["volume"] for d in data],
                                "takerBuyVolume": [d["takerBuyVolume"] for d in data],
                            }
                        ],
                        "adjclose": [{"adjclose": [d["close"] for d in data]}],
                    },
                }
            ]
        }
    }


@app.get("/api/quote")
@limiter.limit("120/minute")
def get_quote(request: Request, symbols: str = Query(...)):
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    results = fetch_multi_market_quotes(sym_list[:40])
    return {"quoteResponse": {"result": results}, "usdIdrRate": get_usd_idr_rate()}


@app.get("/api/search")
@limiter.limit("60/minute")
def search_assets(request: Request, q: str = Query(...), market: str = Query("all")):
    query = q.upper().replace(".JK", "").strip()
    catalog = build_universe_list(market)
    results = []
    for item in catalog:
        if (
            query in item["symbol"].upper()
            or query in item["code"].upper()
            or query in item["name"].upper()
            or query in item["sector"].upper()
        ):
            results.append({
                "symbol": item["symbol"],
                "name": item["name"],
                "sector": item["sector"],
                "market": item["market"],
                "currency": item["currency"],
            })
            if len(results) >= 20:
                break
    return {"quotes": results}


@app.get("/api/analyze/{symbol}")
@limiter.limit("90/minute")
def analyze_asset(request: Request, symbol: str, period: str = "6mo"):
    cache_key = f"full_analyze_v4_{symbol.upper()}_{period}"
    cached = get_cached(cache_key, ttl_seconds=60)
    if cached is not None:
        return cached

    res = _build_full_analysis(symbol, period, include_series=True)
    if res is None:
        raise HTTPException(404, f"Insufficient market data for {symbol}")

    set_cache(cache_key, res)
    return res


@app.get("/api/screener")
@limiter.limit("30/minute")
def run_server_screener(
    request: Request,
    market: str = Query("idx"),
    sector: str = Query(""),
    limit: int = Query(45, ge=5, le=120),
):
    """
    Fast multi-threaded institutional screener across IDX, Crypto, Stablecoins, or All.
    """
    cache_key = f"screener_v4_{market}_{sector}_{limit}"
    cached = get_cached(cache_key, ttl_seconds=120)
    if cached is not None:
        return cached

    universe = build_universe_list(market)
    if sector:
        universe = [u for u in universe if u["sector"].lower() == sector.lower()]
    # Screen the complete requested universe; only truncate after scoring.
    universe = universe[:min(limit, len(universe))]

    def _screen_one(item: dict) -> dict | None:
        try:
            a = _build_full_analysis(item["symbol"], "6mo", include_series=False)
            if not a:
                return None
            return {
                "symbol": a["symbol"],
                "code": item["code"],
                "name": a["meta"]["name"],
                "sector": a["meta"]["sector"],
                "market": a["meta"]["market"],
                "currency": a["meta"]["currency"],
                "lastPrice": a["lastPrice"],
                "lastPriceIdr": a["lastPriceIdr"],
                "change": a["changePercent"],
                "volume": a["volumeProfile"]["todayVolume"],
                "avgDailyValue": a["quantMetrics"].get("avgDailyValue", 0),
                "rsi": a.get("lastRsi"),
                "hurst": a["quantMetrics"].get("hurst", 0.5),
                "regime": a["quantMetrics"].get("regime", "RANDOM_WALK"),
                "sharpeRatio": a["quantMetrics"].get("sharpeRatio", 0),
                "sortinoRatio": a["quantMetrics"].get("sortinoRatio", 0),
                "var95Pct": a["quantMetrics"].get("var95Pct", 0),
                "liquidityTier": a["quantMetrics"].get("liquidityTier", ""),
                "wyckoffPhase": a["capitalFlow"]["wyckoffPhase"],
                "overallPhase": a["capitalFlow"]["overallPhase"],
                "bandarMeter": a["capitalFlow"]["bandarMeter"],
                "cmf20": a["capitalFlow"]["cmf20"],
                "techSummary": {
                    "signal": a["techSummary"]["signal"],
                    "score": a["techSummary"]["score"],
                },
                "entryPoint": {
                    "entryPrice": a["entryPoint"]["entryPrice"],
                    "stopLoss": a["entryPoint"]["stopLoss"],
                    "target1": a["entryPoint"]["target1"],
                    "netRiskReward": a["entryPoint"]["netRiskReward"],
                    "recommendation": a["entryPoint"]["recommendation"],
                },
                "perspectives": a["perspectives"],
                "horizonTheses": a.get("horizonTheses"),
                "recommendation": (a.get("horizonTheses", {}).get("theses") or [{}])[0].get("status", "WAIT"),
            }
        except Exception as e:
            print(f"Screener item error [{item['symbol']}]: {e}")
            return None

    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = [pool.submit(_screen_one, it) for it in universe]
        items = []
        for f in futs:
            result = f.result()
            if result is not None:
                items.append(result)

    payload = {
        "market": market,
        "count": len(items),
        "usdIdrRate": get_usd_idr_rate(),
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "items": items,
    }
    set_cache(cache_key, payload)
    return payload


@app.get("/api/stablecoins/overview")
@limiter.limit("30/minute")
def get_stablecoins_overview(request: Request):
    return fetch_stablecoin_intelligence()


@app.get("/api/macro/overview")
@limiter.limit("30/minute")
def get_macro_overview(request: Request):
    return fetch_macro_and_rotation()


@app.get("/api/news")
@limiter.limit("30/minute")
def get_news(
    request: Request,
    category: str = Query("all"),
    symbol: str | None = Query(None),
):
    return fetch_market_news(category=category, symbol=symbol)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("NQ_API_PORT", "3001")))
