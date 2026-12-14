// ============================================================
//  screening.js — Multi-Perspective Stock Screener (Enhanced)
// ============================================================
import { calculateAllIndicators, getTechnicalSummary, ATR } from './indicators.js';
import { getBandarmologySummary } from './bandarmology.js';

// ── Single Stock Screen ─────────────────────────────────────

export function screenStock(chartResult) {
    if (!chartResult || !chartResult.data || chartResult.data.length < 30) return null;

    const data       = chartResult.data;
    const indicators = calculateAllIndicators(data);
    const techSummary= getTechnicalSummary(indicators, data);
    const bandar     = getBandarmologySummary(data);
    const last       = data[data.length - 1];
    const prev       = data[data.length - 2];
    const n          = data.length - 1;

    const entryPoint = calculateEntryPoint(data, indicators, bandar);
    const perspectives = generatePerspectives(data, indicators, techSummary, bandar, entryPoint);

    return {
        symbol: chartResult.symbol,
        lastPrice: last.close,
        change: prev ? ((last.close - prev.close) / prev.close) * 100 : 0,
        volume: last.volume,
        indicators,
        techSummary,
        bandar,
        entryPoint,
        perspectives,
        data,
    };
}

// ── Entry Point Calculation ─────────────────────────────────

function calculateEntryPoint(data, indicators, bandar) {
    const last   = data[data.length - 1];
    const closes = data.map(d => d.close);
    const lows   = data.map(d => d.low);
    const highs  = data.map(d => d.high);
    const n      = closes.length - 1;

    // Support / Resistance
    const recentLows20  = lows.slice(-20);
    const recentHighs20 = highs.slice(-20);
    const support       = Math.min(...recentLows20);
    const resistance    = Math.max(...recentHighs20);
    const support2      = Math.min(...lows.slice(-Math.min(50, lows.length)));
    const resistance2   = Math.max(...highs.slice(-Math.min(50, highs.length)));

    // Pivot points (from previous complete candle = last candle)
    const prevCandle = data[data.length - 2] || last;
    const pp  = (prevCandle.high + prevCandle.low + prevCandle.close) / 3;
    const r1  = 2 * pp - prevCandle.low;
    const s1  = 2 * pp - prevCandle.high;
    const r2  = pp + (prevCandle.high - prevCandle.low);
    const s2  = pp - (prevCandle.high - prevCandle.low);
    const r3  = prevCandle.high + 2 * (pp - prevCandle.low);
    const s3  = prevCandle.low  - 2 * (prevCandle.high - pp);

    const rsi    = indicators.rsi[n];
    const stochK = indicators.stoch.k[n];
    const sma20  = indicators.sma.sma20[n];
    const bbLower= indicators.bb.lower[n];
    const atrVal = indicators.atr?.[n] ?? (last.high - last.low);

    // Entry price logic
    let entryPrice, entryReason;
    if (rsi !== null && (rsi < 30 || (stochK !== null && stochK < 20))) {
        entryPrice = Math.max(support, bbLower ?? support);
        entryReason = 'Entry saat oversold (RSI/Stochastic) di dekat support — probabilitas reversal tinggi';
    } else if (last.close <= support * 1.02) {
        entryPrice = support;
        entryReason = 'Entry di support level dengan konfirmasi volume';
    } else if (sma20 && last.close <= sma20 * 1.015) {
        entryPrice = sma20;
        entryReason = 'Entry di SMA20 sebagai dynamic support';
    } else if (bandar?.overallPhase?.includes('ACCUMULATION')) {
        entryPrice = last.close * 0.99;
        entryReason = 'Entry pada fase akumulasi bandar — tunggu pullback kecil';
    } else {
        entryPrice = last.close;
        entryReason = 'Harga di area netral — perhatikan level support terdekat';
    }

    const stopLoss        = Math.max(support * 0.97, entryPrice - atrVal * 2);
    const stopLossPercent = ((entryPrice - stopLoss) / entryPrice * 100);
    const target1         = resistance;
    const target1Percent  = ((target1 - entryPrice) / entryPrice * 100);
    const target2         = resistance2;
    const target2Percent  = ((target2 - entryPrice) / entryPrice * 100);
    const risk            = entryPrice - stopLoss;
    const reward          = target1 - entryPrice;
    const riskReward      = risk > 0 ? (reward / risk).toFixed(2) : 'N/A';

    let recommendation = 'WAIT';
    if (rsi !== null && rsi < 35 && bandar?.overallPhase?.includes('ACCUMULATION')) recommendation = 'STRONG ENTRY';
    else if (rsi !== null && rsi < 40) recommendation = 'ENTRY';
    else if (stochK !== null && stochK < 25) recommendation = 'ENTRY';
    else if (bandar?.bandarMeter > 70) recommendation = 'ENTRY (BANDAR)';
    else if (rsi !== null && rsi > 70) recommendation = 'AVOID (OVERBOUGHT)';

    const smartRound = (v) => {
        if (v === null || v === undefined || !Number.isFinite(v)) return 0;
        if (v >= 1000) return Math.round(v * 100) / 100;
        if (v >= 10) return Math.round(v * 1000) / 1000;
        if (v >= 0.5) return Math.round(v * 100000) / 100000;
        return Math.round(v * 1000000) / 1000000;
    };

    return {
        currentPrice: last.close,
        entryPrice:   smartRound(entryPrice),
        entryReason,
        stopLoss:     smartRound(stopLoss),
        stopLossPercent: stopLossPercent.toFixed(2),
        target1:      smartRound(target1),
        target1Percent: target1Percent.toFixed(2),
        target2:      smartRound(target2),
        target2Percent: target2Percent.toFixed(2),
        riskReward,
        support:      smartRound(support),
        support2:     smartRound(support2),
        resistance:   smartRound(resistance),
        resistance2:  smartRound(resistance2),
        recommendation,
        pivots: { pp: smartRound(pp), r1: smartRound(r1), r2: smartRound(r2), r3: smartRound(r3), s1: smartRound(s1), s2: smartRound(s2), s3: smartRound(s3) },
    };
}

// ── Multi-Perspective Analysis ─────────────────────────────

/**
 * Generates multiple screening perspectives for a stock:
 * 1. Momentum     — trend following signals
 * 2. Reversal     — oversold bounce setups
 * 3. Breakout     — volume-confirmed price breakouts
 * 4. Bandarmology — smart money / bandar activity
 * 5. Value        — price vs MA value zone
 */
function generatePerspectives(data, indicators, techSummary, bandar, entryPoint) {
    const n     = data.length - 1;
    const last  = data[n];
    const prev  = data[n - 1];
    const rsi   = indicators.rsi[n];
    const macdH = indicators.macd.histogram[n];
    const macdHp= indicators.macd.histogram[n - 1];
    const stochK= indicators.stoch.k[n];
    const stochD= indicators.stoch.d[n];
    const adxV  = indicators.adx.adx[n];
    const pdi   = indicators.adx.plusDI[n];
    const mdi   = indicators.adx.minusDI[n];
    const sma20 = indicators.sma.sma20[n];
    const sma50 = indicators.sma.sma50[n];
    const sma200= indicators.sma.sma200[n];
    const bbu   = indicators.bb.upper[n];
    const bbl   = indicators.bb.lower[n];
    const atr   = indicators.atr?.[n] ?? 0;
    const mfi   = indicators.mfi[n];
    const cci   = indicators.cci?.[n];
    const wr    = indicators.williams_r?.[n];

    // ── 1. MOMENTUM PERSPECTIVE ──
    let momScore = 0;
    const momReasons = [];
    if (rsi !== null && rsi > 50 && rsi < 70) { momScore += 2; momReasons.push(`RSI ${rsi.toFixed(1)} (bullish zone)`); }
    if (macdH !== null && macdHp !== null && macdH > 0 && macdH > macdHp) { momScore += 3; momReasons.push('MACD histogram naik positif'); }
    if (sma20 && sma50 && sma20 > sma50) { momScore += 2; momReasons.push('SMA20 > SMA50 (uptrend)'); }
    if (sma200 && last.close > sma200) { momScore += 2; momReasons.push('Harga di atas SMA200'); }
    if (adxV && pdi && mdi && adxV > 25 && pdi > mdi) { momScore += 3; momReasons.push(`ADX ${adxV.toFixed(1)} kuat, +DI > -DI`); }
    if (last.close > (prev?.close ?? last.close)) { momScore += 1; momReasons.push('Harga naik hari ini'); }
    // Volume konfirmasi momentum
    const avgVol10 = data.slice(-10).reduce((a, d) => a + d.volume, 0) / 10;
    if (last.volume > avgVol10 * 1.3 && last.close > (prev?.close ?? 0)) { momScore += 2; momReasons.push('Volume naik konfirmasi momentum'); }

    // ── 2. REVERSAL PERSPECTIVE ──
    let revScore = 0;
    const revReasons = [];
    if (rsi !== null && rsi < 30) { revScore += 4; revReasons.push(`RSI ${rsi.toFixed(1)} oversold`); }
    else if (rsi !== null && rsi < 40) { revScore += 2; revReasons.push(`RSI ${rsi.toFixed(1)} mendekati oversold`); }
    if (stochK !== null && stochD !== null && stochK < 20) { revScore += 3; revReasons.push(`Stochastic K=${stochK.toFixed(1)} oversold`); }
    if (stochK !== null && stochD !== null && stochK < 20 && stochK > stochD) { revScore += 2; revReasons.push('Stochastic bullish crossover dari oversold'); }
    if (bbl !== null && last.close <= bbl * 1.01) { revScore += 3; revReasons.push('Harga menyentuh/mendekati lower Bollinger'); }
    if (cci !== null && cci < -100) { revScore += 2; revReasons.push(`CCI ${cci.toFixed(1)} oversold`); }
    if (wr !== null && wr < -80) { revScore += 2; revReasons.push(`Williams %R ${wr.toFixed(1)} oversold`); }
    if (mfi !== null && mfi < 20) { revScore += 2; revReasons.push(`MFI ${mfi.toFixed(1)} oversold`); }
    // Hammer candle pattern
    const body  = Math.abs(last.close - last.open);
    const range = last.high - last.low;
    const lwick = Math.min(last.open, last.close) - last.low;
    if (range > 0 && lwick > body * 2 && body / range < 0.4) { revScore += 3; revReasons.push('Pola Hammer / Pin Bar — reversal signal'); }

    // ── 3. BREAKOUT PERSPECTIVE ──
    let bkoScore = 0;
    const bkoReasons = [];
    const high20 = Math.max(...data.slice(-20).map(d => d.high));
    const high50 = Math.max(...data.slice(-50).map(d => d.high));
    if (last.close > high20 * 0.995 && last.close >= high20) { bkoScore += 5; bkoReasons.push(`Breakout 20-hari high: ${high20}`); }
    else if (last.close > high20 * 0.98) { bkoScore += 2; bkoReasons.push(`Mendekati breakout 20-hari high`); }
    if (last.close >= high50) { bkoScore += 4; bkoReasons.push(`Breakout 50-hari high: ${high50}`); }
    if (bbu !== null && last.close >= bbu) { bkoScore += 3; bkoReasons.push('Breakout upper Bollinger Band'); }
    if (last.volume > avgVol10 * 2) { bkoScore += 3; bkoReasons.push(`Volume ${(last.volume / avgVol10).toFixed(1)}x rata-rata (konfirmasi breakout)`); }
    if (adxV && adxV > 30 && pdi && mdi && pdi > mdi) { bkoScore += 2; bkoReasons.push(`ADX ${adxV.toFixed(1)} — tren kuat mendukung breakout`); }
    if (macdH && macdH > 0 && macdHp !== null && macdH > macdHp) { bkoScore += 1; bkoReasons.push('MACD mendukung momentum breakout'); }

    // ── 4. BANDARMOLOGY PERSPECTIVE ──
    let bandarScore = 0;
    const bandarReasons = [];
    if (bandar) {
        bandarScore += Math.round((bandar.bandarMeter - 50) / 10);
        if (bandar.overallPhase === 'ACCUMULATION')       { bandarScore += 4; bandarReasons.push('Fase AKUMULASI aktif'); }
        else if (bandar.overallPhase === 'EARLY_ACCUMULATION') { bandarScore += 2; bandarReasons.push('Fase awal akumulasi'); }
        else if (bandar.overallPhase === 'DISTRIBUTION')  { bandarScore -= 4; bandarReasons.push('Fase DISTRIBUSI aktif — hati-hati'); }
        if (bandar.smartBuys > 2)   { bandarScore += bandar.smartBuys; bandarReasons.push(`${bandar.smartBuys} smart buy signal (10 hari)`); }
        if (bandar.smartSells > 2)  { bandarScore -= bandar.smartSells; bandarReasons.push(`${bandar.smartSells} smart sell signal`); }
        if (bandar.breakouts > 0)   { bandarScore += bandar.breakouts * 2; bandarReasons.push(`${bandar.breakouts} breakout signal`); }
        if (bandar.cmf > 0.1)       { bandarScore += 2; bandarReasons.push(`CMF ${bandar.cmf.toFixed(2)} — money flow positif`); }
        if (bandar.cmf < -0.1)      { bandarScore -= 2; bandarReasons.push(`CMF ${bandar.cmf.toFixed(2)} — money flow negatif`); }
        if (bandar.obvDivergence?.type === 'BULLISH_DIVERGENCE')    { bandarScore += 4; bandarReasons.push('OBV bullish divergence — akumulasi tersembunyi'); }
        if (bandar.obvDivergence?.type === 'SIDEWAYS_ACCUMULATION') { bandarScore += 3; bandarReasons.push('OBV naik saat harga sideways'); }
        if (bandar.institutionalSignals?.filter(s => s.type === 'INSTITUTIONAL_BUY').length > 0) {
            const cnt = bandar.institutionalSignals.filter(s => s.type === 'INSTITUTIONAL_BUY').length;
            bandarScore += cnt * 3;
            bandarReasons.push(`${cnt} institutional buy footprint`);
        }
        if (bandar.unusualVolumeCount > 2) { bandarScore += 2; bandarReasons.push(`${bandar.unusualVolumeCount} hari unusual volume`); }
    }

    // ── 5. VALUE / MEAN REVERSION PERSPECTIVE ──
    let valueScore = 0;
    const valueReasons = [];
    if (sma200 && last.close < sma200 * 0.85) { valueScore += 4; valueReasons.push(`Harga ${((last.close / sma200 - 1) * 100).toFixed(1)}% di bawah SMA200 — potensi value`); }
    else if (sma200 && last.close < sma200 * 0.95) { valueScore += 2; valueReasons.push(`Harga di bawah SMA200 — zona diskon`); }
    if (sma50 && last.close < sma50 * 0.92)  { valueScore += 2; valueReasons.push(`Harga lebih dari 8% di bawah SMA50`); }
    if (rsi !== null && rsi < 35)  { valueScore += 3; valueReasons.push(`RSI ${rsi.toFixed(1)} — potensi oversold bounce`); }
    if (mfi !== null && mfi < 25)  { valueScore += 2; valueReasons.push(`MFI ${mfi.toFixed(1)} — money flow oversold`); }
    // Mean reversion: besar drop dari 20-day high
    const dropFrom20High = (last.close - high20) / high20 * 100;
    if (dropFrom20High < -15) { valueScore += 3; valueReasons.push(`Turun ${Math.abs(dropFrom20High).toFixed(1)}% dari 20-hari high — kandidat mean reversion`); }
    else if (dropFrom20High < -8) { valueScore += 1; valueReasons.push(`Turun ${Math.abs(dropFrom20High).toFixed(1)}% dari 20-hari high`); }

    // Normalize scores to 0–100 range
    const normalize = (s, maxRaw) => Math.max(0, Math.min(100, Math.round(50 + (s / maxRaw) * 50)));

    return {
        momentum:     { score: normalize(momScore, 15),    reasons: momReasons,    label: '📈 Momentum',     signal: scoreToSignal(momScore, 8, 12) },
        reversal:     { score: normalize(revScore, 18),    reasons: revReasons,    label: '↩️ Reversal',     signal: scoreToSignal(revScore, 7, 12) },
        breakout:     { score: normalize(bkoScore, 18),    reasons: bkoReasons,    label: '🚀 Breakout',     signal: scoreToSignal(bkoScore, 7, 12) },
        bandarmology: { score: normalize(bandarScore, 15), reasons: bandarReasons, label: '🏦 Bandarmology', signal: scoreToSignal(bandarScore, 5, 10) },
        value:        { score: normalize(valueScore, 12),  reasons: valueReasons,  label: '💎 Value',        signal: scoreToSignal(valueScore, 5, 9) },
    };
}

function scoreToSignal(score, medium, high) {
    if (score >= high) return 'STRONG';
    if (score >= medium) return 'MODERATE';
    if (score > 0) return 'WEAK';
    if (score < 0) return 'NEGATIVE';
    return 'NONE';
}

// ── Stock Filter — Multi-Perspective ──────────────────────

export function filterStocks(screenedStocks, filters) {
    return screenedStocks.filter(stock => {
        if (!stock) return false;

        // Perspective mode filter
        if (filters.perspective && filters.perspective !== 'all') {
            const persp = stock.perspectives?.[filters.perspective];
            if (!persp) return false;
            if (persp.signal !== 'STRONG' && persp.signal !== 'MODERATE') return false;
        }

        // Signal filter
        if (filters.signal) {
            const sig = stock.techSummary.signal;
            if (filters.signal === 'BUY'     && !sig.includes('BUY'))    return false;
            if (filters.signal === 'SELL'    && !sig.includes('SELL'))   return false;
            if (filters.signal === 'NEUTRAL' && sig !== 'NEUTRAL')       return false;
        }

        // RSI filters (supports both server-side and client-side items)
        const rsi = stock.rsi !== undefined
            ? stock.rsi
            : (stock.data && stock.indicators ? stock.indicators.rsi[stock.data.length - 1] : null);
        if (filters.rsiBelow && (rsi === null || rsi === undefined || rsi > filters.rsiBelow)) return false;
        if (filters.rsiAbove && (rsi === null || rsi === undefined || rsi < filters.rsiAbove)) return false;

        // Volume filter
        if (filters.volumeAbove && stock.volume < filters.volumeAbove) return false;

        // Bandar / Smart Money phase filter
        const phase = stock.overallPhase || stock.wyckoffPhase || stock.bandar?.overallPhase || '';
        if (filters.bandarPhase && !phase.includes(filters.bandarPhase)) return false;

        // Entry-only filter
        const rec = stock.entryPoint?.recommendation || '';
        if (filters.entryOnly && !(rec.includes('ENTRY') || rec.includes('ACCUMULATE') || rec.includes('BUY'))) return false;

        // Minimum bandar meter
        const meter = stock.bandarMeter ?? stock.bandar?.bandarMeter ?? 0;
        if (filters.bandarMeterMin && meter < filters.bandarMeterMin) return false;

        return true;
    });
}

/**
 * Sort screened stocks by a given perspective or overall score
 */
export function sortByPerspective(stocks, perspective = 'overall') {
    return [...stocks].sort((a, b) => {
        if (perspective === 'overall') {
            return b.techSummary.score - a.techSummary.score;
        }
        const scoreA = a.perspectives?.[perspective]?.score ?? 0;
        const scoreB = b.perspectives?.[perspective]?.score ?? 0;
        return scoreB - scoreA;
    });
}
