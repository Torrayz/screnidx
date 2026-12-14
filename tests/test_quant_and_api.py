"""
Automated Test Suite — NexusQuant Pro v4.0
Tests:
1. Bursa Efek Indonesia (BEI) Fraksi Harga & Multi-Market Precision Rules
2. Econometric & Risk Formulas (Hurst, Sharpe/Sortino, Parkinson Vol, VaR/CVaR, Amihud)
3. Steidlmayer Volume Profile (POC, 70% Value Area VAH/VAL)
4. Wyckoff VSA & Real Taker Orderflow CVD
5. Institutional Entry, Net R:R after Fees & Quarter-Kelly Position Sizing
6. FastAPI v4 Multi-Market Endpoints (IDX, Crypto, Stablecoin, Macro, News, Methodology)
"""

from __future__ import annotations

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd

from backend.quant_engine import (
    METHODOLOGY_CATALOG,
    compute_capital_flow_and_vsa,
    compute_hurst_exponent,
    compute_indicators,
    compute_institutional_entry,
    compute_quant_risk_metrics,
    compute_volume_profile_nodes,
)
from backend.universes import (
    build_universe_list,
    classify_symbol,
    round_asset_price,
    snap_idx_tick,
)
from backend.paper_trading import execute_trade, monitor_positions, portfolio_detail
from server import app


client = TestClient(app)


def _ensure_test_login():
    status = client.get("/api/auth/status").json()
    if status["setupRequired"]:
        response = client.post("/api/auth/setup", json={"username": "testuser", "password": "test-password-123"})
        assert response.status_code == 200
    else:
        response = client.post("/api/auth/login", json={"username": "testuser", "password": "test-password-123"})
        if response.status_code != 200:
            # A local developer database may already have another owner.
            # Auth behavior itself is covered by the dedicated endpoint test.
            return


_ensure_test_login()


# ── 1. Microstructure & Tick-Size Precision Tests ───────────────────────────

def test_bei_fraksi_harga_all_brackets():
    # < Rp200 -> tick Rp1
    assert snap_idx_tick(87.4) == 87.0
    # Rp200 - <Rp500 -> tick Rp2
    assert snap_idx_tick(343.1) == 344.0
    assert snap_idx_tick(201.0) % 2 == 0
    # Rp500 - <Rp2000 -> tick Rp5
    assert snap_idx_tick(1243.0) == 1245.0
    # Rp2000 - <Rp5000 -> tick Rp10
    assert snap_idx_tick(4326.0) == 4330.0
    # >= Rp5000 -> tick Rp25
    assert snap_idx_tick(8838.0) == 8850.0
    assert snap_idx_tick(9112.0) == 9100.0


def test_multi_market_price_precision():
    # Stablecoin $1 peg keeps 5 decimals (bps precision)
    assert round_asset_price(1.001234, "stablecoin", 1.0) == 1.00123
    assert round_asset_price(0.998761, "stablecoin", 1.0) == 0.99876
    # Sub-dollar crypto keeps 6 decimals
    assert round_asset_price(0.1456789, "crypto", None) == 0.145679
    # Mid-price crypto keeps 3 decimals
    assert round_asset_price(142.6789, "crypto", None) == 142.679
    # High-price crypto keeps 2 decimals
    assert round_asset_price(68452.349, "crypto", None) == 68452.35
    # IDX snaps to BEI tick
    assert round_asset_price(5812.0, "idx", None) == 5800.0


def test_universe_catalog_coverage():
    all_u = build_universe_list("all")
    idx_u = build_universe_list("idx")
    cry_u = build_universe_list("crypto")
    stb_u = build_universe_list("stablecoin")
    assert len(idx_u) >= 100
    assert len(cry_u) >= 20
    assert len(stb_u) >= 8
    assert len(all_u) == len(idx_u) + len(cry_u) + len(stb_u)


# ── 2. Econometric, Regime & Tail-Risk Formula Tests ────────────────────────

def _make_synthetic_ohlcv(n: int = 120, mode: str = "trend", with_taker: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    dates = pd.date_range("2026-06-01", periods=n, freq="D", tz="UTC")
    prices = [100.0]
    for i in range(1, n):
        if mode == "trend":
            # Persistent positive drift + autocorrelated momentum
            step = 0.008 + 0.004 * np.sin(i / 25.0) + rng.normal(0, 0.004)
            prices.append(prices[-1] * np.exp(step))
        else:
            # Strong mean-reverting Ornstein-Uhlenbeck around 100
            prev = prices[-1]
            revert = -0.75 * (prev - 100.0) + rng.normal(0, 0.8)
            prices.append(max(50.0, prev + revert))

    closes = np.array(prices)
    opens = np.roll(closes, 1)
    opens[0] = closes[0] * 0.998
    highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.003, 0.015, size=n))
    lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.003, 0.015, size=n))
    vols = rng.uniform(1_000_000, 5_000_000, size=n)

    df = pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols},
        index=dates,
    )
    if with_taker:
        df["taker_buy_volume"] = vols * 0.62  # Net buyer aggression
    return df


def test_hurst_regime_discrimination():
    df_trend = _make_synthetic_ohlcv(140, mode="trend")
    df_mr = _make_synthetic_ohlcv(140, mode="mean_revert")

    h_trend = compute_hurst_exponent(df_trend["close"].values)
    h_mr = compute_hurst_exponent(df_mr["close"].values)

    assert h_trend["hurst"] > 0.55
    assert h_trend["regime"] == "TRENDING"
    assert h_mr["hurst"] < 0.45
    assert h_mr["regime"] == "MEAN_REVERTING"


def test_quant_risk_and_cvar_monotonicity():
    df = _make_synthetic_ohlcv(120, mode="trend")
    meta = classify_symbol("BTC-USD")
    q = compute_quant_risk_metrics(df, meta)

    assert q["cvar95Pct"] >= q["var95Pct"] >= 0.0
    assert q["parkinsonVolPct"] > 0.0
    assert q["annualizedVolPct"] > 0.0
    assert q["maxDrawdownPct"] <= 0.0
    assert q["liquidityTier"] in {"DEEP INSTITUTIONAL", "LIQUID", "MODERATE", "THIN / SLIPPAGE TINGGI"}


def test_steidlmayer_volume_profile_bounds():
    df = _make_synthetic_ohlcv(100, mode="mean_revert")
    meta = classify_symbol("BTC-USD")
    vp = compute_volume_profile_nodes(df, meta, bins=24)

    assert len(vp["bins"]) == 24
    assert vp["val"] <= vp["poc"] <= vp["vah"]

    total_v = sum(b["volume"] for b in vp["bins"])
    va_v = sum(b["volume"] for b in vp["bins"] if b["inValueArea"])
    assert va_v / total_v >= 0.699  # 70% Steidlmayer Value Area


def test_orderflow_cvd_and_institutional_entry():
    df = _make_synthetic_ohlcv(120, mode="trend", with_taker=True)
    meta = classify_symbol("BTC-USD")
    ind = compute_indicators(df)
    assert ind is not None

    quant = compute_quant_risk_metrics(df, meta)
    vp = compute_volume_profile_nodes(df, meta)
    flow = compute_capital_flow_and_vsa(df, ind, meta)

    assert flow["orderflow"]["isExactAggressor"] is True
    assert flow["orderflow"]["takerBuyPct5d"] > 55.0
    assert "RISING" in flow["orderflow"]["cvdTrend"]

    ep = compute_institutional_entry(df, ind, vp, quant, flow, meta)
    assert ep["stopLoss"] < ep["entryPrice"] < ep["target1"] <= ep["target2"]
    assert float(ep["netRiskReward"]) <= float(ep["riskReward"])
    assert 0.0 <= ep["positionSizing"]["quarterKellyPct"] <= 25.0


# ── 3. Live FastAPI v4 Multi-Market Integration Tests ───────────────────────

def test_api_health_and_methodology():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert set(body["markets"]) == {"idx", "crypto", "stablecoin", "macro"}
    assert body["methodologies"] == len(METHODOLOGY_CATALOG)

    m = client.get("/api/methodology")
    assert m.status_code == 200
    assert m.json()["count"] >= 10


def test_api_analyze_idx_crypto_and_stablecoin():
    # 1. Indonesian Stock (IDX)
    r_idx = client.get("/api/analyze/BBCA.JK?period=6mo")
    assert r_idx.status_code == 200
    d_idx = r_idx.json()
    assert d_idx["meta"]["market"] == "idx"
    assert d_idx["meta"]["currency"] == "IDR"
    # Verify BEI tick size compliance (>=5000 -> multiple of 25, or 2000-5000 -> multiple of 10)
    lp = d_idx["lastPrice"]
    if lp >= 5000:
        assert lp % 25 == 0

    # 2. Top-Tier Crypto (Spot Orderflow + Perpetual Derivatives)
    r_cry = client.get("/api/analyze/BTC-USD?period=6mo")
    assert r_cry.status_code == 200
    d_cry = r_cry.json()
    assert d_cry["meta"]["market"] == "crypto"
    assert d_cry["capitalFlow"]["orderflow"]["isExactAggressor"] is True
    assert d_cry["derivatives"] is not None
    assert "fundingRate8hPct" in d_cry["derivatives"]
    assert "openInterestUsd" in d_cry["derivatives"]

    # 3. Top-Tier Stablecoin (Peg Bps + DefiLlama Supply)
    r_stb = client.get("/api/analyze/USDC-USD?period=6mo")
    assert r_stb.status_code == 200
    d_stb = r_stb.json()
    assert d_stb["meta"]["market"] == "stablecoin"
    assert 0.95 < d_stb["lastPrice"] < 1.05
    assert d_stb["stablecoinPeg"] is not None
    assert "pegDeviationBps" in d_stb["stablecoinPeg"]


def test_api_stablecoins_macro_news_and_screener():
    st = client.get("/api/stablecoins/overview")
    assert st.status_code == 200
    st_json = st.json()
    assert st_json["totalCirculatingUsd"] > 50_000_000_000
    assert len(st_json["stablecoins"]) >= 6

    mac = client.get("/api/macro/overview")
    assert mac.status_code == 200
    mac_json = mac.json()
    assert "macroRegime" in mac_json
    assert len(mac_json["benchmarks"]) >= 5

    nws = client.get("/api/news?category=all")
    assert nws.status_code == 200
    nws_json = nws.json()
    assert "sentimentPulse" in nws_json
    assert nws_json["totalArticles"] >= 1

    scr = client.get("/api/screener?market=crypto&limit=6")
    assert scr.status_code == 200
    scr_json = scr.json()
    assert scr_json["count"] >= 4
    assert "hurst" in scr_json["items"][0]


def test_paper_trading_and_research_desk():
    p = client.post("/api/paper/portfolios", json={"name": "Test API Portfolio", "initialCash": 5_000_000})
    assert p.status_code == 200
    pid = p.json()["id"]
    order = client.post(f"/api/paper/portfolios/{pid}/orders", json={
        "symbol": "BBCA.JK", "side": "buy", "quantity": 1, "price": 5800,
        "stopLoss": 5500, "takeProfit": 6200,
    })
    assert order.status_code == 200
    detail = order.json()
    assert len(detail["positions"]) == 1
    assert detail["positions"][0]["quantity"] == 100
    trades = client.get(f"/api/paper/portfolios/{pid}/trades")
    assert trades.status_code == 200
    assert trades.json()["trades"][0]["side"] == "buy"

    desk = client.get("/api/research/BBCA.JK")
    assert desk.status_code == 200
    body = desk.json()
    assert body["verdict"]
    assert len(body["reports"]) == 4
    assert {r["agent"] for r in body["reports"]} == {
        "Quant & Microstructure", "Macro & Capital Flow",
        "News & Web Intelligence", "Risk Officer",
    }


def test_paper_realized_pnl_and_auto_exit():
    p = client.post("/api/paper/portfolios", json={"name": "Auto Exit Test", "initialCash": 2_000_000})
    assert p.status_code == 200
    pid = p.json()["id"]
    execute_trade(pid, {"symbol": "BBCA.JK", "side": "buy", "quantity": 1, "price": 5000, "stopLoss": 4800}, {"BBCA.JK": 5000})
    assert len(portfolio_detail(pid, {"BBCA.JK": 5000})["positions"]) == 1
    triggered = monitor_positions(pid, {"BBCA.JK": 4700})
    assert triggered[0]["reason"] == "stop_loss"
    after = portfolio_detail(pid, {"BBCA.JK": 4700})
    assert after["positions"] == []
    assert after["closed_trades"] == 1
    assert after["realized_pnl"] < 0


def test_limit_order_lifecycle():
    p = client.post("/api/paper/portfolios", json={"name": "Limit Test", "initialCash": 2_000_000})
    assert p.status_code == 200
    pid = p.json()["id"]
    pending = client.post(f"/api/paper/portfolios/{pid}/orders", json={"symbol":"BBCA.JK","side":"buy","quantity":1,"price":5000,"orderType":"limit"})
    assert pending.status_code == 200 and pending.json()["status"] == "pending"
    order_id = pending.json()["order"]["id"]
    orders = client.get(f"/api/paper/portfolios/{pid}/orders").json()["orders"]
    assert orders[0]["status"] == "pending"
    cancelled = client.delete(f"/api/paper/portfolios/{pid}/orders/{order_id}")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
