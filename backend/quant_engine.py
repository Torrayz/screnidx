"""
backend/quant_engine.py — Institutional Quantitative, Microstructure & Regime Engine
====================================================================================
Implements peer-reviewed & industry-standard market formulas:
- Wilder (1978): RSI, ATR, ADX/DMI smoothing
- Sharpe (1994) & Sortino & Price (1994): Risk-adjusted return ratios
- Parkinson (1980): High-Low extreme-value realized volatility estimator
- Rockafellar & Uryasev (2000): Historical VaR (95%) & CVaR / Expected Shortfall
- Hurst (1951), Mandelbrot, Peters (1994): Fractal Market Hypothesis / Regime persistence
- Amihud (2002): Illiquidity & price-impact microstructure ratio
- Steidlmayer (CBOT, 1985): Market/Volume Profile (POC, 70% Value Area VAH & VAL)
- Wyckoff & Tom Williams (1993): Volume Spread Analysis (VSA) & Accumulation/Distribution
- Kelly (1956) & Thorp (2006): Fractional Kelly & fixed-fractional position sizing
"""

from __future__ import annotations

import math
import numpy as np
import pandas as pd
import ta

from backend.universes import classify_symbol, round_asset_price


METHODOLOGY_CATALOG: list[dict] = [
    {
        "id": "hurst",
        "name": "Hurst Exponent (Fractal Regime)",
        "formula": "Var(ln P_{t+τ} - ln P_t) ∝ τ^{2H}",
        "source": "Hurst (1951); Mandelbrot; Peters (1994) Fractal Market Analysis",
        "interpretation": "H > 0.55 = Trending/Momentum persisten; 0.45–0.55 = Random Walk (GBM); H < 0.45 = Mean-Reverting (osilator efektif).",
    },
    {
        "id": "sharpe_sortino",
        "name": "Sharpe & Sortino Ratio",
        "formula": "Sharpe = (μ_ann - R_f)/σ_ann  |  Sortino = (μ_ann - R_f)/σ_downside",
        "source": "Sharpe (1994, J. Portfolio Mgmt); Sortino & Price (1994, J. Investing)",
        "interpretation": "Mengukur excess return terhadap benchmark bebas risiko (BI-Rate 6.0% untuk IDX, US T-Bill 4.25% untuk Crypto). Sortino hanya menghukum volatilitas turun.",
    },
    {
        "id": "parkinson_vol",
        "name": "Parkinson Extreme-Range Volatility",
        "formula": "σ_P = sqrt( T_ann / (4 N ln 2) * Σ (ln(H_t / L_t))² )",
        "source": "Parkinson (1980, Journal of Business)",
        "interpretation": "Estimator volatilitas berbasis High-Low intraday yang ~5x lebih efisien secara statistik dibanding close-to-close.",
    },
    {
        "id": "var_cvar",
        "name": "Historical VaR 95% & CVaR (Expected Shortfall)",
        "formula": "VaR_95 = -Quantile(R, 5%)  |  CVaR_95 = -E[R | R ≤ -VaR_95]",
        "source": "Rockafellar & Uryasev (2000); Standar Risiko Pasar Basel III",
        "interpretation": "VaR 95% adalah batas kerugian harian pada kepercayaan 95%; CVaR mengukur rata-rata kerugian ekstrem jika skenario 5% terburuk terjadi.",
    },
    {
        "id": "amihud",
        "name": "Amihud Illiquidity & Slippage Ratio",
        "formula": "ILLIQ = (1/N) Σ (|R_t| / Turnover_t)",
        "source": "Amihud (2002, Journal of Financial Markets)",
        "interpretation": "Mengukur dampak pergerakan harga per unit nilai transaksi (Rp Miliar / USD Juta). Membedakan likuiditas institusi tebal vs aset tipis rawan slippage.",
    },
    {
        "id": "volume_profile",
        "name": "Market / Volume Profile (POC, VAH, VAL)",
        "formula": "POC = argmax_P Vol(P), Value Area = ∫_{VAL}^{VAH} Vol(P)dP = 0.70 * TotalVol",
        "source": "J. Peter Steidlmayer (CBOT Market Profile, 1985)",
        "interpretation": "POC adalah level harga dengan transaksi institusi terbesar (fair value magnet). VAH & VAL membatasi 70% distribusi volume wajar.",
    },
    {
        "id": "vwap_z",
        "name": "Rolling Institutional VWAP & Z-Score",
        "formula": "VWAP_20 = Σ(TP_i * V_i)/ΣV_i  |  Z_VWAP = (C_t - VWAP_20)/σ_VWAP",
        "source": "Berkowitz, Logue & Noser (1988, Journal of Finance)",
        "interpretation": "Benchmark eksekusi algoritma institusi (TWAP/VWAP). |Z| > 2 menandakan deviasi ekstrem dari harga rata-rata tertimbang volume.",
    },
    {
        "id": "wyckoff_vsa",
        "name": "Wyckoff Cycle, CMF & Volume Spread Analysis (VSA)",
        "formula": "CLV = ((C - L) - (H - C))/(H - L)  |  CMF_20 = Σ(CLV_i * V_i)/ΣV_i",
        "source": "Richard D. Wyckoff (1931); Tom Williams (Master the Markets, 1993); Marc Chaikin",
        "interpretation": "Mendeteksi hukum Effort vs Result: Stopping Volume (absorpsi beli saat panik), Spring, Upthrust (distribusi puncak), dan divergensi OBV/CVD.",
    },
    {
        "id": "orderflow_cvd",
        "name": "Taker Aggressor Orderflow & CVD (Crypto)",
        "formula": "ΔV_t = V_taker_buy - V_taker_sell  |  CVD_t = Σ ΔV_i",
        "source": "Market Microstructure — Kyle (1985); Harris (2003) Trading & Exchanges",
        "interpretation": "Mengukur agresi market order aktual yang menghantam Ask (Taker Buy) vs Bid (Taker Sell), dikonfirmasi Open Interest & Funding Rate.",
    },
    {
        "id": "kelly_atr",
        "name": "Chandelier ATR Stop & Fractional Kelly Sizing",
        "formula": "f* = 0.25 * ((p * b - q) / b)  |  SL = Entry - 2.0 * ATR_14",
        "source": "Wilder (1978); Kelly (1956, Bell System Tech. J.); Thorp (2006)",
        "interpretation": "Menentukan ukuran posisi optimal berbasis probabilitas menang, rasio Risk/Reward bersih setelah fee, dan fraksi harga resmi BEI.",
    },
]


def _safe_float(val, default: float | None = None) -> float | None:
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def safe_list(series) -> list[float | None]:
    out: list[float | None] = []
    for v in series:
        out.append(_safe_float(v, None))
    return out


# ── Statistical & Risk Metrics ──────────────────────────────────────────────

def compute_hurst_exponent(closes: np.ndarray) -> dict:
    """
    Compute Generalized Hurst Exponent via multi-lag log-price variance scaling:
      Std(ln P_{t+tau} - ln P_t) ~ tau^H
    Unbiased on Geometric Brownian Motion (H ≈ 0.50).
    """
    arr = np.asarray(closes, dtype=float)
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if len(arr) < 35:
        return {"hurst": 0.5, "regime": "RANDOM_WALK", "label": "Netral / Random Walk"}

    log_p = np.log(arr)
    max_lag = min(25, len(log_p) // 3)
    lags = [lag for lag in [2, 3, 4, 5, 7, 10, 13, 16, 20, 25] if lag <= max_lag]
    if len(lags) < 4:
        return {"hurst": 0.5, "regime": "RANDOM_WALK", "label": "Netral / Random Walk"}

    tau_vals = []
    std_vals = []
    for lag in lags:
        diffs = log_p[lag:] - log_p[:-lag]
        s = np.std(diffs, ddof=1)
        if s > 1e-12 and np.isfinite(s):
            tau_vals.append(math.log(lag))
            std_vals.append(math.log(s))

    if len(tau_vals) < 4:
        return {"hurst": 0.5, "regime": "RANDOM_WALK", "label": "Netral / Random Walk"}

    slope, _ = np.polyfit(tau_vals, std_vals, 1)
    h = float(np.clip(slope, 0.05, 0.95))

    if h > 0.55:
        regime = "TRENDING"
        label = "Persistent / Trending (Momentum Efektif)"
    elif h < 0.45:
        regime = "MEAN_REVERTING"
        label = "Mean-Reverting (Reversal/Range Efektif)"
    else:
        regime = "RANDOM_WALK"
        label = "Random Walk / Transisi Regime"

    return {"hurst": round(h, 3), "regime": regime, "label": label}


def compute_quant_risk_metrics(df: pd.DataFrame, meta: dict) -> dict:
    """
    Compute institutional risk, tail-risk, fractal regime, and Amihud liquidity metrics.
    """
    closes = df["close"].astype(float).values
    highs = df["high"].astype(float).values
    lows = df["low"].astype(float).values
    vols = df["volume"].astype(float).fillna(0).values

    t_ann = float(meta.get("tradingDays", 252))
    rf_ann = float(meta.get("riskFreeRate", 0.05))
    currency = meta.get("currency", "IDR")

    if len(closes) < 15:
        return {}

    # Simple & Log returns
    valid_mask = closes[:-1] > 0
    simple_ret = np.zeros(len(closes) - 1)
    simple_ret[valid_mask] = (closes[1:][valid_mask] / closes[:-1][valid_mask]) - 1.0
    log_ret = np.log(np.maximum(closes[1:], 1e-12) / np.maximum(closes[:-1], 1e-12))

    # Annualized Close-to-Close Volatility
    std_daily = float(np.std(log_ret, ddof=1)) if len(log_ret) > 1 else 0.0
    vol_ann = std_daily * math.sqrt(t_ann)

    # Parkinson (1980) Extreme-Range Volatility
    hl_ratio = np.log(np.maximum(highs, 1e-12) / np.maximum(lows, 1e-12))
    parkinson_var = np.mean(hl_ratio ** 2) / (4.0 * math.log(2.0))
    parkinson_vol = math.sqrt(max(0.0, parkinson_var) * t_ann)

    # Annualized Return, Sharpe (1994) & Sortino (1994)
    mean_daily_log = float(np.mean(log_ret))
    ann_return = mean_daily_log * t_ann
    sharpe = (ann_return - rf_ann) / vol_ann if vol_ann > 1e-8 else 0.0

    rf_daily = rf_ann / t_ann
    downside_diff = np.minimum(0.0, log_ret - rf_daily)
    downside_dev = math.sqrt(float(np.mean(downside_diff ** 2)) * t_ann)
    sortino = (ann_return - rf_ann) / downside_dev if downside_dev > 1e-8 else 0.0

    # Max Drawdown & Calmar Ratio
    cum_max = np.maximum.accumulate(closes)
    drawdowns = (closes - cum_max) / np.maximum(cum_max, 1e-12)
    max_dd = float(np.min(drawdowns))  # negative fraction
    calmar = ann_return / abs(max_dd) if abs(max_dd) > 1e-6 else 0.0

    # Historical VaR (95%) & CVaR / Expected Shortfall (95%)
    q05 = float(np.percentile(simple_ret, 5))
    var_95 = max(0.0, -q05) * 100.0
    tail_losses = simple_ret[simple_ret <= q05]
    cvar_95 = max(0.0, -float(np.mean(tail_losses))) * 100.0 if len(tail_losses) > 0 else var_95

    # Higher Moments: Skewness & Excess Kurtosis (Fat-tail warning)
    if std_daily > 1e-10 and len(log_ret) > 5:
        z_ret = (log_ret - mean_daily_log) / std_daily
        skewness = float(np.mean(z_ret ** 3))
        excess_kurtosis = float(np.mean(z_ret ** 4) - 3.0)
    else:
        skewness = 0.0
        excess_kurtosis = 0.0

    # Price Z-Score (20-period)
    win20 = closes[-20:] if len(closes) >= 20 else closes
    mu20 = float(np.mean(win20))
    sd20 = float(np.std(win20, ddof=1)) if len(win20) > 1 else 0.0
    z_score_20 = (closes[-1] - mu20) / sd20 if sd20 > 1e-10 else 0.0

    # Hurst Exponent
    hurst_info = compute_hurst_exponent(closes)

    # Amihud (2002) Illiquidity Ratio over recent 20 bars
    # Turnover = Price * Volume
    recent_len = min(20, len(simple_ret))
    recent_ret = np.abs(simple_ret[-recent_len:])
    recent_turnover = closes[-recent_len:] * vols[-recent_len:]
    valid_liq = recent_turnover > 0
    avg_daily_turnover = float(np.mean(recent_turnover)) if len(recent_turnover) > 0 else 0.0

    if np.any(valid_liq):
        # Standard ticket: Rp 1 Miliar for IDX, $100,000 for USD Crypto/Stablecoin
        ticket_size = 1_000_000_000.0 if currency == "IDR" else 100_000.0
        amihud_raw = float(np.mean(recent_ret[valid_liq] / recent_turnover[valid_liq]))
        impact_pct_per_ticket = amihud_raw * ticket_size * 100.0
    else:
        impact_pct_per_ticket = 99.0

    if impact_pct_per_ticket < 0.05:
        liq_tier = "DEEP INSTITUTIONAL"
        liq_score = 95
    elif impact_pct_per_ticket < 0.25:
        liq_tier = "LIQUID"
        liq_score = 80
    elif impact_pct_per_ticket < 1.0:
        liq_tier = "MODERATE"
        liq_score = 60
    else:
        liq_tier = "THIN / SLIPPAGE TINGGI"
        liq_score = 30

    return {
        "annualizedReturnPct": round(ann_return * 100.0, 2),
        "annualizedVolPct": round(vol_ann * 100.0, 2),
        "parkinsonVolPct": round(parkinson_vol * 100.0, 2),
        "sharpeRatio": round(sharpe, 2),
        "sortinoRatio": round(sortino, 2),
        "calmarRatio": round(calmar, 2),
        "maxDrawdownPct": round(max_dd * 100.0, 2),
        "var95Pct": round(var_95, 2),
        "cvar95Pct": round(cvar_95, 2),
        "skewness": round(skewness, 2),
        "excessKurtosis": round(excess_kurtosis, 2),
        "fatTailRisk": excess_kurtosis > 2.0,
        "zScore20": round(z_score_20, 2),
        "hurst": hurst_info["hurst"],
        "regime": hurst_info["regime"],
        "regimeLabel": hurst_info["label"],
        "riskFreeRatePct": round(rf_ann * 100.0, 2),
        "tradingDays": int(t_ann),
        "avgDailyValue": round(avg_daily_turnover, 2),
        "amihudImpactPct": round(min(99.9, impact_pct_per_ticket), 4),
        "liquidityTier": liq_tier,
        "liquidityScore": liq_score,
    }


# ── Steidlmayer Volume Profile (POC, VAH, VAL) ──────────────────────────────

def compute_volume_profile_nodes(df: pd.DataFrame, meta: dict, bins: int = 24) -> dict:
    """
    Steidlmayer (1985) Market/Volume Profile across recent 90 bars:
    - POC: Point of Control (highest traded volume price node)
    - VAH / VAL: 70% Value Area bounds expanding outward from POC
    """
    sub = df.iloc[-min(90, len(df)):]
    low_min = float(sub["low"].min())
    high_max = float(sub["high"].max())
    market = meta.get("market", "idx")
    peg = meta.get("pegTarget")

    if high_max <= low_min or len(sub) < 5:
        p = round_asset_price(float(sub["close"].iloc[-1]), market, peg)
        return {"poc": p, "vah": p, "val": p, "bins": []}

    edges = np.linspace(low_min, high_max, bins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    vol_hist = np.zeros(bins, dtype=float)

    for _, row in sub.iterrows():
        lo = float(row["low"])
        hi = float(row["high"])
        cl = float(row["close"])
        v = float(row["volume"]) if pd.notna(row["volume"]) else 0.0
        if v <= 0:
            continue
        tp = (hi + lo + cl) / 3.0
        # Find overlapping bins
        idx_lo = max(0, int(np.searchsorted(edges, lo, side="right") - 1))
        idx_hi = min(bins - 1, int(np.searchsorted(edges, hi, side="left")))
        if idx_hi < idx_lo:
            idx_hi = idx_lo
        span = idx_hi - idx_lo + 1
        # Distribute 60% evenly across candle range, 40% concentrated at Typical Price bin
        even_share = (0.6 * v) / span
        vol_hist[idx_lo : idx_hi + 1] += even_share
        idx_tp = min(bins - 1, max(0, int(np.searchsorted(edges, tp, side="right") - 1)))
        vol_hist[idx_tp] += 0.4 * v

    total_vol = float(np.sum(vol_hist))
    poc_idx = int(np.argmax(vol_hist))

    # Expand 70% Value Area from POC
    target_vol = 0.70 * total_vol
    cum_vol = float(vol_hist[poc_idx])
    va_lo = poc_idx
    va_hi = poc_idx

    while cum_vol < target_vol and (va_lo > 0 or va_hi < bins - 1):
        up_vol = vol_hist[va_hi + 1] if va_hi < bins - 1 else -1.0
        dn_vol = vol_hist[va_lo - 1] if va_lo > 0 else -1.0
        if up_vol >= dn_vol and va_hi < bins - 1:
            va_hi += 1
            cum_vol += float(vol_hist[va_hi])
        elif va_lo > 0:
            va_lo -= 1
            cum_vol += float(vol_hist[va_lo])
        else:
            break

    max_bin_vol = float(np.max(vol_hist)) if np.max(vol_hist) > 0 else 1.0
    bin_list = []
    for i in range(bins):
        bin_list.append({
            "price": round_asset_price(float(centers[i]), market, peg),
            "volume": round(float(vol_hist[i]), 2),
            "pctOfMax": round(float(vol_hist[i] / max_bin_vol * 100.0), 1),
            "isPOC": i == poc_idx,
            "inValueArea": va_lo <= i <= va_hi,
        })

    return {
        "poc": round_asset_price(float(centers[poc_idx]), market, peg),
        "vah": round_asset_price(float(edges[va_hi + 1]), market, peg),
        "val": round_asset_price(float(edges[va_lo]), market, peg),
        "bins": bin_list,
    }


# ── Core & Institutional Technical Indicators ───────────────────────────────

def compute_indicators(df: pd.DataFrame) -> dict | None:
    if df is None or len(df) < 20:
        return None
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float).fillna(0.0)
    result: dict = {}

    for w in [5, 10, 20, 50, 200]:
        result[f"sma{w}"] = safe_list(ta.trend.sma_indicator(close, window=w))
    result["ema12"] = safe_list(ta.trend.ema_indicator(close, window=12))
    result["ema26"] = safe_list(ta.trend.ema_indicator(close, window=26))
    result["ema50"] = safe_list(ta.trend.ema_indicator(close, window=50))

    # Wilder RSI (14)
    result["rsi"] = safe_list(ta.momentum.rsi(close, window=14))

    # MACD (12, 26, 9)
    macd_obj = ta.trend.MACD(close, window_slow=26, window_fast=12, window_sign=9)
    result["macd"] = safe_list(macd_obj.macd())
    result["macd_signal"] = safe_list(macd_obj.macd_signal())
    result["macd_histogram"] = safe_list(macd_obj.macd_diff())

    # Bollinger Bands (20, 2σ) + Width
    bb = ta.volatility.BollingerBands(close, window=20, window_dev=2)
    result["bb_upper"] = safe_list(bb.bollinger_hband())
    result["bb_middle"] = safe_list(bb.bollinger_mavg())
    result["bb_lower"] = safe_list(bb.bollinger_lband())
    result["bb_pband"] = safe_list(bb.bollinger_pband())
    result["bb_wband"] = safe_list(bb.bollinger_wband())

    # Stochastic (14, 3)
    stoch = ta.momentum.StochasticOscillator(high, low, close, window=14, smooth_window=3)
    result["stoch_k"] = safe_list(stoch.stoch())
    result["stoch_d"] = safe_list(stoch.stoch_signal())

    # Wilder ADX / DMI (14)
    adx_obj = ta.trend.ADXIndicator(high, low, close, window=14)
    result["adx"] = safe_list(adx_obj.adx())
    result["adx_pos"] = safe_list(adx_obj.adx_pos())
    result["adx_neg"] = safe_list(adx_obj.adx_neg())

    # MFI (14) & CMF (20) & OBV
    result["mfi"] = safe_list(ta.volume.money_flow_index(high, low, close, volume, window=14))
    result["cmf"] = safe_list(ta.volume.chaikin_money_flow(high, low, close, volume, window=20))
    result["obv"] = safe_list(ta.volume.on_balance_volume(close, volume))

    # Rolling 20-bar Institutional VWAP & VWAP Z-Score
    tp = (high + low + close) / 3.0
    tp_vol = tp * volume
    sum_tp_vol = tp_vol.rolling(20, min_periods=5).sum()
    sum_vol = volume.rolling(20, min_periods=5).sum()
    vwap20 = np.where(sum_vol > 0, sum_tp_vol / sum_vol, tp)
    vwap_series = pd.Series(vwap20, index=df.index)
    result["vwap"] = safe_list(vwap_series)

    # Volume-weighted std around Rolling VWAP
    sq_diff_vol = volume * ((tp - vwap_series) ** 2)
    vwap_var = np.where(sum_vol > 0, sq_diff_vol.rolling(20, min_periods=5).sum() / sum_vol, 0.0)
    vwap_std = pd.Series(np.sqrt(np.maximum(0.0, vwap_var)), index=df.index)
    vwap_z = np.where(vwap_std > 1e-10, (close - vwap_series) / vwap_std, 0.0)
    result["vwap_upper"] = safe_list(vwap_series + 2.0 * vwap_std)
    result["vwap_lower"] = safe_list(vwap_series - 2.0 * vwap_std)
    result["vwap_z"] = safe_list(pd.Series(vwap_z, index=df.index))

    # Wilder ATR (14), CCI (20), Williams %R (14)
    result["atr"] = safe_list(ta.volatility.average_true_range(high, low, close, window=14))
    result["cci"] = safe_list(ta.trend.cci(high, low, close, window=20))
    result["williams_r"] = safe_list(ta.momentum.williams_r(high, low, close, lbp=14))

    try:
        ichi = ta.trend.IchimokuIndicator(high, low, window1=9, window2=26, window3=52)
        result["ichimoku_a"] = safe_list(ichi.ichimoku_a())
        result["ichimoku_b"] = safe_list(ichi.ichimoku_b())
        result["ichimoku_base"] = safe_list(ichi.ichimoku_base_line())
        result["ichimoku_conv"] = safe_list(ichi.ichimoku_conversion_line())
    except Exception:
        pass

    return result


# ── Wyckoff VSA, Smart Money & True Orderflow CVD ───────────────────────────

def compute_capital_flow_and_vsa(df: pd.DataFrame, indicators: dict, meta: dict) -> dict:
    """
    Computes:
    1. Wyckoff Cycle Phase & Volume Spread Analysis (VSA — Tom Williams)
    2. Chaikin Money Flow (CMF 20), OBV Regression Slope Divergence
    3. True Taker Buy / Sell Aggressor Orderflow & CVD (when taker_buy_volume exists)
    """
    closes = df["close"].astype(float).values
    opens = df["open"].astype(float).values
    highs = df["high"].astype(float).values
    lows = df["low"].astype(float).values
    vols = df["volume"].astype(float).fillna(0.0).values
    dates = [idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx) for idx in df.index]

    n = len(df)
    spreads = highs - lows
    avg_vol_20 = pd.Series(vols).rolling(20, min_periods=3).mean().values
    avg_spread_20 = pd.Series(spreads).rolling(20, min_periods=3).mean().values

    clv_arr = np.where(spreads > 0, ((closes - lows) - (highs - closes)) / spreads, 0.0)
    close_loc = np.where(spreads > 0, (closes - lows) / spreads, 0.5)

    # VSA anomaly detection over recent 25 bars
    vsa_signals: list[dict] = []
    start_idx = max(2, n - 25)
    for i in range(start_idx, n):
        vr = vols[i] / avg_vol_20[i] if avg_vol_20[i] > 0 else 1.0
        sr = spreads[i] / avg_spread_20[i] if avg_spread_20[i] > 0 else 1.0
        chg_pct = ((closes[i] - closes[i - 1]) / closes[i - 1] * 100.0) if closes[i - 1] > 0 else 0.0
        loc = close_loc[i]

        sig_type = None
        bias = "neutral"
        desc = ""

        # 1. Stopping Volume / Absorption (High volume on down/narrow bar closing off lows)
        if vr >= 1.7 and chg_pct <= 0.3 and loc >= 0.58:
            sig_type = "STOPPING_VOLUME"
            bias = "bullish"
            desc = f"Vol {vr:.1f}x avg saat koreksi tapi close {loc*100:.0f}% dari low — absorpsi beli institusi (Wyckoff Stopping Volume)"
        # 2. Upthrust / Distribution Trap (High volume rejection with weak close)
        elif vr >= 1.7 and highs[i] > highs[i - 1] and loc <= 0.35:
            sig_type = "UPTHRUST_TRAP"
            bias = "bearish"
            desc = f"Vol {vr:.1f}x avg menembus high lalu ditolak ke bawah (close {loc*100:.0f}%) — distribusi / bull trap (VSA Upthrust)"
        # 3. Spring / Shakeout (Dips below recent 10-bar low then closes bullishly above)
        elif i >= 10 and lows[i] < np.min(lows[i - 10 : i]) and closes[i] > np.min(lows[i - 10 : i]) and loc >= 0.6:
            sig_type = "WYCKOFF_SPRING"
            bias = "bullish"
            desc = f"Shakeout di bawah support 10-bar lalu rebound cepat (vol {vr:.1f}x) — likuiditas diambil bandar (Wyckoff Spring)"
        # 4. No Supply Test (Low volume narrow-range dip in uptrend)
        elif vr <= 0.65 and sr <= 0.75 and -1.5 < chg_pct < 0 and closes[i] > (indicators.get("sma50", [None])[i] or 0):
            sig_type = "NO_SUPPLY_TEST"
            bias = "bullish"
            desc = f"Koreksi tipis dengan volume kering ({vr:.2f}x avg) di atas tren — tekanan jual habis (VSA No Supply)"
        # 5. Institutional Markup Breakout
        elif vr >= 2.0 and sr >= 1.3 and chg_pct > 1.8 and loc >= 0.7:
            sig_type = "MARKUP_BREAKOUT"
            bias = "bullish"
            desc = f"Ekspansi harga +{chg_pct:.2f}% dgn spread lebar & vol {vr:.1f}x avg — dorongan institusi (Demand Dominance)"
        # 6. Markdown Climax Sell
        elif vr >= 2.0 and sr >= 1.3 and chg_pct < -1.8 and loc <= 0.3:
            sig_type = "SUPPLY_SWAMPING"
            bias = "bearish"
            desc = f"Tekanan jual agresif {chg_pct:.2f}% dgn vol {vr:.1f}x avg — distribusi kuat (Supply Dominance)"

        if sig_type:
            vsa_signals.append({
                "date": dates[i],
                "signal": sig_type,
                "bias": bias,
                "volRatio": round(float(vr), 2),
                "spreadRatio": round(float(sr), 2),
                "priceChangePct": round(float(chg_pct), 2),
                "description": desc,
            })

    # OBV Linear Regression Divergence (20 bars)
    obv_list = indicators.get("obv", [])
    obv_div = None
    if len(obv_list) >= 20 and len(closes) >= 20:
        x = np.arange(20, dtype=float)
        p_win = closes[-20:]
        o_win = np.array([v if v is not None else 0.0 for v in obv_list[-20:]], dtype=float)
        p_slope = np.polyfit(x, (p_win - np.mean(p_win)) / (np.std(p_win) + 1e-9), 1)[0]
        o_slope = np.polyfit(x, (o_win - np.mean(o_win)) / (np.std(o_win) + 1e-9), 1)[0]
        if p_slope < -0.04 and o_slope > 0.04:
            obv_div = {"type": "BULLISH_DIVERGENCE", "desc": "Regresi harga 20-bar menurun namun kemiringan OBV positif — akumulasi tersembunyi (Stealth Accumulation)"}
        elif p_slope > 0.04 and o_slope < -0.04:
            obv_div = {"type": "BEARISH_DIVERGENCE", "desc": "Regresi harga 20-bar naik namun kemiringan OBV menurun — distribusi ke penguatan harga"}
        elif abs(p_slope) <= 0.04 and o_slope > 0.06:
            obv_div = {"type": "ABSORPTION_BASE", "desc": "Harga konsolidasi mendatar sementara OBV menanjak konsisten — fase penyerapan suplai"}

    # CMF & VWAP Z
    cmf_arr = indicators.get("cmf", [])
    last_cmf = cmf_arr[-1] if cmf_arr and cmf_arr[-1] is not None else 0.0
    vwap_z_arr = indicators.get("vwap_z", [])
    last_vwap_z = vwap_z_arr[-1] if vwap_z_arr and vwap_z_arr[-1] is not None else 0.0

    # True Taker Orderflow (available when Binance klines provide taker_buy_volume)
    has_true_orderflow = "taker_buy_volume" in df.columns and float(df["taker_buy_volume"].sum()) > 0
    orderflow_data = None
    if has_true_orderflow:
        tb_vol = df["taker_buy_volume"].astype(float).values
        ts_vol = np.maximum(0.0, vols - tb_vol)
        delta_vol = tb_vol - ts_vol
        cvd = np.cumsum(delta_vol)

        win5_v = float(np.sum(vols[-5:]))
        win20_v = float(np.sum(vols[-20:]))
        taker_buy_pct_1d = float(tb_vol[-1] / vols[-1] * 100.0) if vols[-1] > 0 else 50.0
        taker_buy_pct_5d = float(np.sum(tb_vol[-5:]) / win5_v * 100.0) if win5_v > 0 else 50.0
        taker_buy_pct_20d = float(np.sum(tb_vol[-20:]) / win20_v * 100.0) if win20_v > 0 else 50.0

        net_usd_1d = float(delta_vol[-1] * closes[-1])
        net_usd_5d = float(np.sum(delta_vol[-5:] * closes[-5:]))
        cvd_trend = "RISING (AGGRESSIVE BUYERS)" if cvd[-1] > cvd[max(0, len(cvd) - 10)] else "FALLING (AGGRESSIVE SELLERS)"

        orderflow_data = {
            "source": "Binance Real Taker Microstructure",
            "isExactAggressor": True,
            "takerBuyPct1d": round(taker_buy_pct_1d, 2),
            "takerBuyPct5d": round(taker_buy_pct_5d, 2),
            "takerBuyPct20d": round(taker_buy_pct_20d, 2),
            "netDeltaUsd1d": round(net_usd_1d, 2),
            "netDeltaUsd5d": round(net_usd_5d, 2),
            "cvdTrend": cvd_trend,
            "cvdSeries": [round(float(x), 4) for x in cvd[-30:]],
        }
    else:
        # Money-flow dollar value approximation via CLV * Price * Volume (transparently labeled!)
        mf_value = clv_arr * vols * closes
        net_val_1d = float(mf_value[-1])
        net_val_5d = float(np.sum(mf_value[-5:]))
        pos_flow = float(np.sum(np.maximum(0.0, mf_value[-10:])))
        abs_flow = float(np.sum(np.abs(mf_value[-10:])))
        buy_pressure_pct = (pos_flow / abs_flow * 100.0) if abs_flow > 0 else 50.0
        orderflow_data = {
            "source": "CLV Volume-Weighted Money Flow Proxy",
            "isExactAggressor": False,
            "takerBuyPct1d": round(float((close_loc[-1]) * 100.0), 2),
            "takerBuyPct5d": round(buy_pressure_pct, 2),
            "takerBuyPct20d": round(float(50.0 + last_cmf * 50.0), 2),
            "netDeltaValue1d": round(net_val_1d, 2),
            "netDeltaValue5d": round(net_val_5d, 2),
            "cvdTrend": "INFLOW DOMINANT" if last_cmf > 0.05 else ("OUTFLOW DOMINANT" if last_cmf < -0.05 else "BALANCED"),
        }

    # Wyckoff Cycle Phase & Smart Money Meter (0 - 100)
    sma20 = indicators.get("sma20", [None])[-1]
    sma50 = indicators.get("sma50", [None])[-1]
    bull_vsa = sum(1 for s in vsa_signals[-8:] if s["bias"] == "bullish")
    bear_vsa = sum(1 for s in vsa_signals[-8:] if s["bias"] == "bearish")

    meter = 50.0
    meter += last_cmf * 45.0
    meter += (bull_vsa - bear_vsa) * 6.0
    if obv_div:
        meter += 10.0 if obv_div["type"] in ("BULLISH_DIVERGENCE", "ABSORPTION_BASE") else -10.0
    if has_true_orderflow and orderflow_data:
        meter += (orderflow_data["takerBuyPct5d"] - 50.0) * 1.5
    meter = float(np.clip(round(meter), 0, 100))

    last_c = closes[-1]
    in_uptrend = bool(sma20 and sma50 and last_c > sma20 and sma20 >= sma50)
    in_downtrend = bool(sma20 and sma50 and last_c < sma20 and sma20 <= sma50)

    if meter >= 60 and not in_uptrend:
        wyckoff_phase = "ACCUMULATION"
        wyckoff_desc = "Fase Akumulasi Wyckoff — institusi menyerap likuiditas sebelum ekspansi harga"
    elif meter >= 56 and in_uptrend:
        wyckoff_phase = "MARKUP"
        wyckoff_desc = "Fase Markup Wyckoff — tren naik didukung arus uang positif"
    elif meter <= 40 and not in_downtrend:
        wyckoff_phase = "DISTRIBUTION"
        wyckoff_desc = "Fase Distribusi Wyckoff — smart money melepas posisi ke pembeli ritel"
    elif meter <= 44 and in_downtrend:
        wyckoff_phase = "MARKDOWN"
        wyckoff_desc = "Fase Markdown Wyckoff — suplai mendominasi, hindari tangkap pisau jatuh tanpa Stopping Volume"
    else:
        wyckoff_phase = "RE-ACCUMULATION / EQUILIBRIUM"
        wyckoff_desc = "Keseimbangan suplai-permintaan — pantau breakout dari Value Area (VAH/VAL)"

    inflow_days = int(np.sum(clv_arr[-10:] > 0.05))
    outflow_days = int(np.sum(clv_arr[-10:] < -0.05))
    unusual_days = []
    for i in range(max(0, n - 15), n):
        vr = vols[i] / avg_vol_20[i] if avg_vol_20[i] > 0 else 1.0
        if vr >= 1.8:
            unusual_days.append({
                "date": dates[i],
                "volume": round(float(vols[i]), 2),
                "ratio": round(float(vr), 2),
            })

    return {
        "wyckoffPhase": wyckoff_phase,
        "wyckoffDesc": wyckoff_desc,
        "overallPhase": "ACCUMULATION" if meter >= 58 else ("DISTRIBUTION" if meter <= 42 else "NEUTRAL"),
        "bandarMeter": int(meter),
        "cmf20": round(float(last_cmf), 4),
        "vwapZScore": round(float(last_vwap_z), 2),
        "obvDivergence": obv_div,
        "vsaSignals": vsa_signals[-8:][::-1],
        "bullishVsaCount": bull_vsa,
        "bearishVsaCount": bear_vsa,
        "inflowDays10": inflow_days,
        "outflowDays10": outflow_days,
        "unusualVolDays": unusual_days[-6:][::-1],
        "orderflow": orderflow_data,
    }


# ── Regime-Adaptive Technical Summary, Entry/Sizing & Perspectives ──────────

def generate_regime_tech_summary(indicators: dict, df: pd.DataFrame, quant: dict, flow: dict) -> dict:
    """
    Regime-Adaptive Ensemble Scoring:
    - When Hurst > 0.55 or ADX > 25 (TRENDING): Trend & Momentum signals carry 1.5x weight; overbought oscillator false-alarms are dampened.
    - When Hurst < 0.45 and ADX < 22 (MEAN_REVERTING): Oscillator extremes (RSI, BB, Stoch, VWAP Z) carry 1.5x weight.
    """
    n = len(df) - 1
    close = float(df["close"].iloc[n])
    regime = quant.get("regime", "RANDOM_WALK")

    def _g(key, idx=n):
        arr = indicators.get(key, [])
        return arr[idx] if 0 <= idx < len(arr) else None

    adx_v = _g("adx") or 20.0
    is_trending = regime == "TRENDING" or adx_v >= 25.0
    is_mean_rev = regime == "MEAN_REVERTING" and adx_v < 23.0

    w_trend = 1.45 if is_trending else (0.8 if is_mean_rev else 1.0)
    w_osc = 1.45 if is_mean_rev else (0.75 if is_trending else 1.0)

    buy = 0.0
    sell = 0.0
    details: list[dict] = []

    # 1. Wilder RSI (14)
    rsi = _g("rsi")
    if rsi is not None:
        if rsi < 30:
            buy += 2.0 * w_osc
            details.append({"name": "RSI (14 Wilder)", "value": f"{rsi:.1f}", "signal": "BUY", "desc": "Oversold (<30)"})
        elif rsi < 42 and not is_trending:
            buy += 1.0 * w_osc
            details.append({"name": "RSI (14 Wilder)", "value": f"{rsi:.1f}", "signal": "BUY", "desc": "Zona Akumulasi Bawah"})
        elif rsi > 72:
            # In strong uptrend, RSI 70-78 can be momentum strength unless >78
            if is_trending and rsi < 78:
                details.append({"name": "RSI (14 Wilder)", "value": f"{rsi:.1f}", "signal": "NEUTRAL", "desc": "Momentum Kuat (Trending)"})
            else:
                sell += 2.0 * w_osc
                details.append({"name": "RSI (14 Wilder)", "value": f"{rsi:.1f}", "signal": "SELL", "desc": "Overbought (>72)"})
        elif rsi > 55 and is_trending:
            buy += 1.0 * w_trend
            details.append({"name": "RSI (14 Wilder)", "value": f"{rsi:.1f}", "signal": "BUY", "desc": "Bullish Range (>55)"})
        else:
            details.append({"name": "RSI (14 Wilder)", "value": f"{rsi:.1f}", "signal": "NEUTRAL", "desc": "Netral"})

    # 2. MACD (12,26,9)
    mh = _g("macd_histogram")
    mhp = _g("macd_histogram", n - 1)
    mv = _g("macd")
    if mh is not None and mv is not None:
        if mh > 0 and (mhp is None or mhp <= 0):
            buy += 2.5 * w_trend
            details.append({"name": "MACD (12,26,9)", "value": f"{mv:.4g}", "signal": "BUY", "desc": "Bullish Crossover"})
        elif mh < 0 and (mhp is None or mhp >= 0):
            sell += 2.5 * w_trend
            details.append({"name": "MACD (12,26,9)", "value": f"{mv:.4g}", "signal": "SELL", "desc": "Bearish Crossover"})
        elif mh > 0:
            buy += 1.2 * w_trend
            details.append({"name": "MACD (12,26,9)", "value": f"{mv:.4g}", "signal": "BUY", "desc": "Histogram Positif"})
        else:
            sell += 1.2 * w_trend
            details.append({"name": "MACD (12,26,9)", "value": f"{mv:.4g}", "signal": "SELL", "desc": "Histogram Negatif"})

    # 3. Trend Structure (SMA20 / SMA50 / SMA200)
    s20 = _g("sma20")
    s50 = _g("sma50")
    s200 = _g("sma200")
    if s20 is not None and s50 is not None:
        if close > s20 > s50:
            buy += 2.2 * w_trend
            details.append({"name": "Struktur MA (20/50)", "value": f"{s20:.4g}", "signal": "BUY", "desc": "Price > SMA20 > SMA50"})
        elif close < s20 < s50:
            sell += 2.2 * w_trend
            details.append({"name": "Struktur MA (20/50)", "value": f"{s20:.4g}", "signal": "SELL", "desc": "Price < SMA20 < SMA50"})
        else:
            details.append({"name": "Struktur MA (20/50)", "value": f"{s20:.4g}", "signal": "NEUTRAL", "desc": "Transisi MA"})

    if s200 is not None:
        if close > s200:
            buy += 1.2 * w_trend
            details.append({"name": "Macro Trend SMA200", "value": f"{s200:.4g}", "signal": "BUY", "desc": "Bullish Jangka Panjang"})
        else:
            sell += 1.2 * w_trend
            details.append({"name": "Macro Trend SMA200", "value": f"{s200:.4g}", "signal": "SELL", "desc": "Di Bawah SMA200"})

    # 4. Bollinger & VWAP Z-Score
    vwap_z = _g("vwap_z")
    if vwap_z is not None:
        if vwap_z <= -1.8:
            buy += 1.8 * w_osc
            details.append({"name": "VWAP Z-Score (20)", "value": f"{vwap_z:+.2f}σ", "signal": "BUY", "desc": "Diskon Statistik (-2σ)"})
        elif vwap_z >= 2.0:
            sell += 1.8 * w_osc
            details.append({"name": "VWAP Z-Score (20)", "value": f"{vwap_z:+.2f}σ", "signal": "SELL", "desc": "Ekstensi Atas (+2σ)"})
        elif vwap_z > 0.2 and is_trending:
            buy += 1.0
            details.append({"name": "VWAP Z-Score (20)", "value": f"{vwap_z:+.2f}σ", "signal": "BUY", "desc": "Di Atas Benchmark Institusi"})
        else:
            details.append({"name": "VWAP Z-Score (20)", "value": f"{vwap_z:+.2f}σ", "signal": "NEUTRAL", "desc": "Area Nilai Wajar VWAP"})

    # 5. ADX / DMI
    pdi = _g("adx_pos")
    mdi = _g("adx_neg")
    if pdi is not None and mdi is not None:
        if adx_v >= 25 and pdi > mdi:
            buy += 2.0 * w_trend
            details.append({"name": "Wilder ADX/DMI", "value": f"{adx_v:.1f}", "signal": "BUY", "desc": f"+DI({pdi:.0f}) > -DI({mdi:.0f}) Tren Kuat"})
        elif adx_v >= 25 and mdi > pdi:
            sell += 2.0 * w_trend
            details.append({"name": "Wilder ADX/DMI", "value": f"{adx_v:.1f}", "signal": "SELL", "desc": f"-DI({mdi:.0f}) > +DI({pdi:.0f}) Tren Turun"})
        else:
            details.append({"name": "Wilder ADX/DMI", "value": f"{adx_v:.1f}", "signal": "NEUTRAL", "desc": "Tren Non-Direksional (<25)"})

    # 6. Chaikin Money Flow (CMF 20) — Capital Flow Confirmation
    cmf = flow.get("cmf20", 0.0)
    if cmf > 0.08:
        buy += 2.0
        details.append({"name": "Chaikin Money Flow", "value": f"{cmf:+.3f}", "signal": "BUY", "desc": "Arus Uang Masuk Bersih"})
    elif cmf < -0.08:
        sell += 2.0
        details.append({"name": "Chaikin Money Flow", "value": f"{cmf:+.3f}", "signal": "SELL", "desc": "Arus Uang Keluar Bersih"})
    else:
        details.append({"name": "Chaikin Money Flow", "value": f"{cmf:+.3f}", "signal": "NEUTRAL", "desc": "Arus Uang Seimbang"})

    # 7. Stochastic & MFI
    sk = _g("stoch_k")
    sd = _g("stoch_d")
    if sk is not None and sd is not None:
        if sk < 20 and sd < 25:
            buy += 1.5 * w_osc
            details.append({"name": "Stochastic (14,3)", "value": f"{sk:.1f}", "signal": "BUY", "desc": "Oversold"})
        elif sk > 80 and sd > 75 and not is_trending:
            sell += 1.5 * w_osc
            details.append({"name": "Stochastic (14,3)", "value": f"{sk:.1f}", "signal": "SELL", "desc": "Overbought"})

    total = buy + sell
    score = ((buy - sell) / total * 100.0) if total > 0 else 0.0
    if score >= 35:
        sig = "STRONG BUY"
    elif score >= 12:
        sig = "BUY"
    elif score <= -35:
        sig = "STRONG SELL"
    elif score <= -12:
        sig = "SELL"
    else:
        sig = "NEUTRAL"

    return {
        "signal": sig,
        "score": round(score, 1),
        "buySignals": round(buy, 1),
        "sellSignals": round(sell, 1),
        "regimeUsed": "TREND-WEIGHTED" if is_trending else ("MEAN-REVERSION-WEIGHTED" if is_mean_rev else "BALANCED"),
        "details": details,
    }


def compute_institutional_entry(
    df: pd.DataFrame,
    indicators: dict,
    vp: dict,
    quant: dict,
    flow: dict,
    meta: dict,
) -> dict:
    """
    Tick-accurate Entry, Chandelier ATR Stop, Volume Profile VAH/VAL/POC alignment,
    Fee-adjusted Net Risk/Reward, and Fractional Kelly / 1%-Risk Position Sizing.
    """
    market = meta.get("market", "idx")
    peg = meta.get("pegTarget")
    fee_pct = float(meta.get("roundTripFeePct", 0.30))

    last = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else last
    close = float(last["close"])

    lows20 = df["low"].iloc[-20:].astype(float)
    hi20 = df["high"].iloc[-20:].astype(float)
    lows50 = df["low"].iloc[-min(50, len(df)):].astype(float)
    hi50 = df["high"].iloc[-min(50, len(df)):].astype(float)

    support = float(lows20.min())
    resistance = float(hi20.max())
    support2 = float(lows50.min())
    resistance2 = float(hi50.max())

    # Standard Floor Pivots from previous completed session
    H = float(prev["high"])
    L = float(prev["low"])
    C = float(prev["close"])
    pp = (H + L + C) / 3.0
    r1 = 2 * pp - L
    s1 = 2 * pp - H
    r2 = pp + (H - L)
    s2 = pp - (H - L)
    r3 = H + 2 * (pp - L)
    s3 = L - 2 * (H - pp)

    atr_arr = indicators.get("atr", [])
    atr_val = atr_arr[-1] if atr_arr and atr_arr[-1] is not None else float(last["high"] - last["low"])
    if atr_val <= 0:
        atr_val = close * 0.015

    poc = vp.get("poc", close)
    val = vp.get("val", support)
    vah = vp.get("vah", resistance)
    rsi = indicators.get("rsi", [None])[-1]
    sma20 = indicators.get("sma20", [None])[-1]

    # Institutional Entry Zone Selection
    if market == "stablecoin" and peg == 1.0:
        dev_bps = (close - 1.0) * 10_000.0
        entry = min(close, 0.9995) if close <= 1.0005 else 0.9998
        stop = 0.9920  # -80 bps depeg circuit-breaker
        target1 = 1.0005
        target2 = 1.0020
        reason = f"Peg Arbitrage Mode: deviasi saat ini {dev_bps:+.1f} bps terhadap paritas $1.0000"
    else:
        if rsi is not None and rsi < 35:
            entry = max(support, min(close, val))
            reason = "Entry Mean-Reversion di Value Area Low (VAL) / Support 20D saat RSI oversold"
        elif close >= poc and sma20 and close >= sma20:
            # Pullback entry near POC or SMA20 dynamic institutional support
            pullback_ref = max(sma20, poc) if max(sma20, poc) <= close else close * 0.992
            entry = max(close * 0.975, pullback_ref)
            reason = "Pullback Entry di dekat Point of Control (POC) / Dynamic SMA20 pada struktur uptrend"
        elif close <= val * 1.015:
            entry = val
            reason = "Entry di batas bawah 70% distribusi volume (Value Area Low — Steidlmayer)"
        else:
            entry = close * 0.995
            reason = "Limit Entry konservatif di bawah harga pasar; konfirmasi arus uang sebelum akumulasi penuh"

        # Stop Loss: Wilder Chandelier / 2x ATR below entry or structural swing low
        atr_stop = entry - 2.0 * atr_val
        struct_stop = min(support, val) * 0.985
        stop = max(entry * 0.88, min(atr_stop, struct_stop) if atr_stop > struct_stop * 0.95 else atr_stop)
        if stop >= entry:
            stop = entry - 1.8 * atr_val

        # Targets: T1 at VAH / Swing High / +2.5 ATR; T2 at R2 / 50D High / +4 ATR
        target1 = max(resistance, vah, entry + 2.2 * atr_val)
        target2 = max(resistance2, r2, target1 + 1.8 * atr_val)

    r_entry = round_asset_price(entry, market, peg)
    r_stop = round_asset_price(stop, market, peg)
    r_t1 = round_asset_price(target1, market, peg)
    r_t2 = round_asset_price(target2, market, peg)

    if r_stop >= r_entry and market == "idx":
        r_stop = round_asset_price(r_entry * 0.96, market, peg)

    gross_risk_pct = max(0.05, (r_entry - r_stop) / r_entry * 100.0) if r_entry > 0 else 1.0
    gross_t1_pct = max(0.0, (r_t1 - r_entry) / r_entry * 100.0) if r_entry > 0 else 0.0
    gross_t2_pct = max(0.0, (r_t2 - r_entry) / r_entry * 100.0) if r_entry > 0 else 0.0

    # Fee-adjusted Net Risk/Reward
    net_reward_pct = max(0.0, gross_t1_pct - fee_pct)
    net_risk_pct = gross_risk_pct + fee_pct
    gross_rr = gross_t1_pct / gross_risk_pct if gross_risk_pct > 0 else 0.0
    net_rr = net_reward_pct / net_risk_pct if net_risk_pct > 0 else 0.0

    # Quarter-Kelly Optimal Allocation Fraction
    # Estimate win probability p from regime + flow alignment (bounded conservatively 0.42 - 0.62)
    bandar_m = flow.get("bandarMeter", 50)
    win_prob = float(np.clip(0.45 + (bandar_m - 50) * 0.0025, 0.38, 0.62))
    b = max(0.1, net_rr)
    full_kelly = (win_prob * b - (1.0 - win_prob)) / b
    quarter_kelly_pct = round(float(np.clip(full_kelly * 0.25 * 100.0, 0.0, 25.0)), 2)

    # Recommendation
    if market == "stablecoin" and peg == 1.0:
        dev_bps = abs((close - 1.0) * 10_000.0)
        rec = "PEG HEALTHY (HOLD LIQUIDITY)" if dev_bps < 15 else ("ARBITRAGE WATCH" if dev_bps < 50 else "DEPEG RISK ALERT")
    elif net_rr >= 1.8 and bandar_m >= 58 and (rsi is None or rsi < 68):
        rec = "STRONG ENTRY"
    elif net_rr >= 1.3 and bandar_m >= 50 and (rsi is None or rsi < 72):
        rec = "ACCUMULATE / BUY LIMIT"
    elif rsi is not None and rsi > 75:
        rec = "WAIT PULLBACK (OVERBOUGHT)"
    elif bandar_m <= 38:
        rec = "AVOID (DISTRIBUTION FLOW)"
    else:
        rec = "WAIT CONFIRMATION"

    # Standard Sample Position Sizing (Rp 100,000,000 for IDX | $10,000 for USD Crypto/Stablecoin, 1% Risk Rule)
    default_capital = 100_000_000.0 if meta.get("currency") == "IDR" else 10_000.0
    max_risk_money = default_capital * 0.01  # 1% account risk
    risk_per_unit = max(1e-8, abs(r_entry - r_stop))
    raw_units = max_risk_money / risk_per_unit
    # Cap position value to max 25% of portfolio
    max_units_by_cap = (default_capital * 0.25) / max(r_entry, 1e-8)
    sized_units = min(raw_units, max_units_by_cap)

    if market == "idx":
        lots = max(1, int(sized_units // 100))
        position_value = lots * 100 * r_entry
        sizing_info = {
            "sampleCapital": default_capital,
            "riskPerTradePct": 1.0,
            "maxRiskAmount": round(max_risk_money),
            "recommendedLots": lots,
            "recommendedShares": lots * 100,
            "positionValue": round(position_value),
            "portfolioWeightPct": round(position_value / default_capital * 100.0, 1),
            "quarterKellyPct": quarter_kelly_pct,
        }
    else:
        position_value = sized_units * r_entry
        sizing_info = {
            "sampleCapital": default_capital,
            "riskPerTradePct": 1.0,
            "maxRiskAmount": round(max_risk_money, 2),
            "recommendedUnits": round(sized_units, 5),
            "positionValue": round(position_value, 2),
            "portfolioWeightPct": round(position_value / default_capital * 100.0, 1),
            "quarterKellyPct": quarter_kelly_pct,
        }

    return {
        "currentPrice": round_asset_price(close, market, peg),
        "support": round_asset_price(support, market, peg),
        "support2": round_asset_price(support2, market, peg),
        "resistance": round_asset_price(resistance, market, peg),
        "resistance2": round_asset_price(resistance2, market, peg),
        "poc": poc,
        "vah": vah,
        "val": val,
        "entryPrice": r_entry,
        "entryReason": reason,
        "stopLoss": r_stop,
        "stopLossPercent": f"{gross_risk_pct:.2f}",
        "target1": r_t1,
        "target1Percent": f"{gross_t1_pct:.2f}",
        "target2": r_t2,
        "target2Percent": f"{gross_t2_pct:.2f}",
        "riskReward": f"{gross_rr:.2f}",
        "netRiskReward": f"{net_rr:.2f}",
        "roundTripFeePct": fee_pct,
        "recommendation": rec,
        "positionSizing": sizing_info,
        "pivotPoint": round_asset_price(pp, market, peg),
        "r1": round_asset_price(r1, market, peg),
        "r2": round_asset_price(r2, market, peg),
        "r3": round_asset_price(r3, market, peg),
        "s1": round_asset_price(s1, market, peg),
        "s2": round_asset_price(s2, market, peg),
        "s3": round_asset_price(s3, market, peg),
    }


def compute_perspectives_py(df: pd.DataFrame, indicators: dict, quant: dict, flow: dict) -> dict:
    """Compute 5 institutional screening perspectives (0-100 normalized)."""
    n = len(df) - 1
    close = float(df["close"].iloc[n])
    prev_c = float(df["close"].iloc[n - 1]) if n > 0 else close

    def _g(k, idx=n):
        arr = indicators.get(k, [])
        return arr[idx] if 0 <= idx < len(arr) else None

    rsi = _g("rsi")
    mh = _g("macd_histogram")
    mhp = _g("macd_histogram", n - 1)
    adx_v = _g("adx")
    pdi = _g("adx_pos")
    mdi = _g("adx_neg")
    s20 = _g("sma20")
    s50 = _g("sma50")
    s200 = _g("sma200")
    bbu = _g("bb_upper")
    bbl = _g("bb_lower")
    sk = _g("stoch_k")
    vwap_z = _g("vwap_z")

    vol_last = float(df["volume"].iloc[n])
    vol_avg10 = float(df["volume"].iloc[-10:].mean()) if len(df) >= 10 else vol_last
    high20 = float(df["high"].iloc[-20:].max())

    # 1. Momentum (Trend + Sharpe + Hurst)
    mom, mom_r = 0.0, []
    if rsi and 52 <= rsi <= 72:
        mom += 3; mom_r.append(f"RSI bullish ({rsi:.1f})")
    if mh and mhp is not None and mh > 0 and mh > mhp:
        mom += 3; mom_r.append("MACD ekspansi positif")
    if s20 and s50 and close > s20 > s50:
        mom += 3; mom_r.append("Price > SMA20 > SMA50")
    if adx_v and pdi and mdi and adx_v >= 25 and pdi > mdi:
        mom += 3; mom_r.append(f"ADX {adx_v:.0f} tren kuat")
    if quant.get("hurst", 0.5) > 0.55:
        mom += 2; mom_r.append(f"Hurst {quant['hurst']:.2f} persisten")
    if quant.get("sharpeRatio", 0) > 0.8:
        mom += 2; mom_r.append(f"Sharpe {quant['sharpeRatio']:.2f}")

    # 2. Reversal / Mean-Reversion
    rev, rev_r = 0.0, []
    if rsi and rsi < 32:
        rev += 4; rev_r.append(f"RSI oversold ({rsi:.1f})")
    elif rsi and rsi < 40:
        rev += 2; rev_r.append(f"RSI rendah ({rsi:.1f})")
    if sk and sk < 22:
        rev += 3; rev_r.append(f"Stoch oversold ({sk:.0f})")
    if bbl and close <= bbl * 1.01:
        rev += 3; rev_r.append("Dekat Lower Bollinger")
    if vwap_z is not None and vwap_z <= -1.5:
        rev += 3; rev_r.append(f"VWAP Z {vwap_z:.1f}σ diskon")
    if quant.get("hurst", 0.5) < 0.45:
        rev += 3; rev_r.append(f"Hurst {quant['hurst']:.2f} mean-reverting")

    # 3. Breakout
    bko, bko_r = 0.0, []
    if close >= high20 * 0.995:
        bko += 5; bko_r.append("Breakout 20-bar High")
    elif close >= high20 * 0.975:
        bko += 2; bko_r.append("Menguji resisten 20-bar")
    if bbu and close >= bbu:
        bko += 3; bko_r.append("Tembus Upper Bollinger")
    if vol_avg10 > 0 and vol_last >= vol_avg10 * 1.8 and close > prev_c:
        bko += 4; bko_r.append(f"Lonjakan vol {vol_last/vol_avg10:.1f}x")
    if flow.get("cmf20", 0) > 0.1:
        bko += 2; bko_r.append("Didukung arus uang CMF+")

    # 4. Smart Money / Bandarmology / Orderflow
    sm = (flow.get("bandarMeter", 50) - 50) / 3.5
    sm_r = [flow.get("wyckoffPhase", "NEUTRAL")]
    if flow.get("cmf20", 0) > 0.08:
        sm += 3; sm_r.append(f"CMF {flow['cmf20']:+.2f}")
    if flow.get("obvDivergence", {}) and flow["obvDivergence"].get("type") in ("BULLISH_DIVERGENCE", "ABSORPTION_BASE"):
        sm += 4; sm_r.append("OBV Bullish Divergence")
    if flow.get("bullishVsaCount", 0) > 0:
        sm += flow["bullishVsaCount"] * 2; sm_r.append(f"{flow['bullishVsaCount']} sinyal VSA beli")

    # 5. Value & Statistical Discount
    val_s, val_r = 0.0, []
    if s200 and close < s200 * 0.92:
        val_s += 4; val_r.append(f"Diskon {(close/s200-1)*100:.1f}% vs SMA200")
    if quant.get("zScore20", 0) < -1.3:
        val_s += 3; val_r.append(f"Z-Score {quant['zScore20']:.2f}σ murah")
    if quant.get("liquidityScore", 50) >= 80:
        val_s += 2; val_r.append("Likuiditas institusi tebal")
    if rsi and rsi < 42 and flow.get("bandarMeter", 50) >= 52:
        val_s += 3; val_r.append("Harga diskon + akumulasi")

    def _norm(raw, mx):
        s = int(np.clip(round(50 + (raw / mx) * 50), 5, 99))
        sig = "STRONG" if s >= 76 else ("MODERATE" if s >= 62 else ("WEAK" if s >= 50 else "NEGATIVE"))
        return s, sig

    m_sc, m_sg = _norm(mom, 16)
    r_sc, r_sg = _norm(rev, 16)
    b_sc, b_sg = _norm(bko, 14)
    s_sc, s_sg = _norm(sm, 15)
    v_sc, v_sg = _norm(val_s, 12)

    return {
        "momentum":     {"score": m_sc, "signal": m_sg, "reasons": mom_r, "label": "📈 Momentum"},
        "reversal":     {"score": r_sc, "signal": r_sg, "reasons": rev_r, "label": "↩️ Reversal"},
        "breakout":     {"score": b_sc, "signal": b_sg, "reasons": bko_r, "label": "🚀 Breakout"},
        "bandarmology": {"score": s_sc, "signal": s_sg, "reasons": sm_r,  "label": "🏦 Smart Money"},
        "value":        {"score": v_sc, "signal": v_sg, "reasons": val_r, "label": "💎 Value"},
    }


def compute_horizon_theses(df: pd.DataFrame, indicators: dict, quant: dict, flow: dict, entry: dict) -> dict:
    """Translate the same evidence into explicit horizons; never presents certainty as accuracy."""
    close = float(df['close'].iloc[-1]); n = len(df)
    def ret(days):
        if n <= days: return 0.0
        return (close / float(df['close'].iloc[-days-1]) - 1) * 100
    def arr(name): return indicators.get(name, [])
    sma20 = arr('sma20')[-1] if arr('sma20') else None
    sma50 = arr('sma50')[-1] if arr('sma50') else None
    sma200 = arr('sma200')[-1] if arr('sma200') else None
    adx = arr('adx')[-1] if arr('adx') else 0
    rsi = arr('rsi')[-1] if arr('rsi') else 50
    momentum = sum(1 for x in (sma20 and close > sma20, sma50 and close > sma50, sma200 and close > sma200, adx >= 25, ret(20) > 0, ret(60) > 0) if x)
    reversal = sum(1 for x in (rsi < 35, quant.get('zScore20', 0) < -1.3, flow.get('cmf20', 0) > 0, quant.get('hurst', .5) < .45) if x)
    flow_score = max(0, min(100, 50 + flow.get('cmf20', 0) * 180 + (flow.get('bandarMeter', 50)-50)))
    risk = quant.get('annualizedVolPct', 0); tail = quant.get('maxDrawdownPct', 0)
    risk_grade = 'A' if risk < 20 and tail > -15 else 'B' if risk < 40 and tail > -30 else 'C' if risk < 70 else 'D'
    def thesis(name, horizon, score, reasons):
        score = int(max(0, min(100, score))); status = 'ENTRY CANDIDATE' if score >= 72 and risk_grade in ('A','B') else 'WATCH' if score >= 58 else 'WAIT'
        return {'name': name, 'horizon': horizon, 'score': score, 'status': status, 'reasons': reasons[:4], 'invalidation': entry.get('stopLoss'), 'riskGrade': risk_grade}
    return {
        'riskGrade': risk_grade, 'conflict': abs(momentum - reversal) <= 1,
        'methodNote': 'Skor adalah sintesis bukti historis, bukan probabilitas menang atau jaminan hasil.',
        'theses': [
            thesis('Tactical / Swing', '1 minggu', 45 + momentum*8 + (10 if flow_score > 58 else 0) - (10 if risk_grade == 'D' else 0), ['Regime teknikal jangka pendek', f'Return 20 hari {ret(20):+.1f}%', f'Flow score {flow_score:.0f}']),
            thesis('Position / Momentum', '1 bulan', 45 + momentum*8 + (8 if ret(60) > 0 else 0), ['Trend multi-minggu', f'Return 60 hari {ret(60):+.1f}%', f'Hurst {quant.get("hurst", .5):.2f}']),
            thesis('Strategic / Regime', '3–12 bulan', 45 + (15 if sma200 and close > sma200 else 0) + (10 if ret(120) > 0 else 0) + (8 if quant.get('sharpeRatio', 0) > .5 else 0), ['Trend makro SMA200', f'Return jangka panjang {ret(120):+.1f}%', 'Perlu validasi fundamental dan regime']),
            thesis('Mean Reversion', '1–4 minggu', 45 + reversal*10 + (8 if flow_score > 55 else 0), ['Tesis reversal hanya aktif bila ada oversold dan support', f'RSI {rsi:.1f}', f'Z-score {quant.get("zScore20", 0):+.2f}']),
        ]
    }
