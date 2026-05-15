// ============================================================
//  indicators.js — Technical Analysis Calculations (Fixed & Enhanced)
// ============================================================

/** Simple Moving Average */
export function SMA(data, period) {
    const result = [];
    for (let i = 0; i < data.length; i++) {
        if (i < period - 1) { result.push(null); continue; }
        let sum = 0;
        for (let j = i - period + 1; j <= i; j++) sum += data[j];
        result.push(sum / period);
    }
    return result;
}

/** Exponential Moving Average */
export function EMA(data, period) {
    const result = [];
    const k = 2 / (period + 1);
    let prev = null;
    for (let i = 0; i < data.length; i++) {
        if (i < period - 1) { result.push(null); continue; }
        if (i === period - 1) {
            let sum = 0;
            for (let j = 0; j < period; j++) sum += data[j];
            prev = sum / period;
            result.push(prev);
        } else {
            prev = data[i] * k + prev * (1 - k);
            result.push(prev);
        }
    }
    return result;
}

/**
 * RSI — Fixed: uses separate variables (not array properties) for avgGain/avgLoss
 */
export function RSI(closes, period = 14) {
    const result = [];
    const gains = [];
    const losses = [];

    for (let i = 0; i < closes.length; i++) {
        if (i === 0) { gains.push(0); losses.push(0); result.push(null); continue; }
        const change = closes[i] - closes[i - 1];
        gains.push(change > 0 ? change : 0);
        losses.push(change < 0 ? -change : 0);
        if (i < period) { result.push(null); continue; }

        if (i === period) {
            let avgGain = 0, avgLoss = 0;
            for (let j = 1; j <= period; j++) { avgGain += gains[j]; avgLoss += losses[j]; }
            avgGain /= period; avgLoss /= period;
            result._ag = avgGain; result._al = avgLoss;
            const rs = avgLoss === 0 ? Infinity : avgGain / avgLoss;
            result.push(avgLoss === 0 ? 100 : 100 - 100 / (1 + rs));
        } else {
            const ag = (result._ag * (period - 1) + gains[i]) / period;
            const al = (result._al * (period - 1) + losses[i]) / period;
            result._ag = ag; result._al = al;
            const rs = al === 0 ? Infinity : ag / al;
            result.push(al === 0 ? 100 : 100 - 100 / (1 + rs));
        }
    }
    return result;
}

/** MACD */
export function MACD(closes, fast = 12, slow = 26, signal = 9) {
    const emaFast = EMA(closes, fast);
    const emaSlow = EMA(closes, slow);
    const macdLine = closes.map((_, i) =>
        emaFast[i] !== null && emaSlow[i] !== null ? emaFast[i] - emaSlow[i] : null
    );

    // Build signal from non-null MACD values
    const nonNull = macdLine.filter(v => v !== null);
    const sigArr = EMA(nonNull, signal);
    const fullSignal = [];
    const histogram = [];
    let idx = 0;
    for (let i = 0; i < closes.length; i++) {
        if (macdLine[i] === null) { fullSignal.push(null); histogram.push(null); }
        else {
            const s = sigArr[idx] ?? null;
            fullSignal.push(s);
            histogram.push(s !== null ? macdLine[i] - s : null);
            idx++;
        }
    }
    return { macd: macdLine, signal: fullSignal, histogram };
}

/** Bollinger Bands */
export function BollingerBands(closes, period = 20, stdDev = 2) {
    const sma = SMA(closes, period);
    const upper = [], lower = [];
    for (let i = 0; i < closes.length; i++) {
        if (sma[i] === null) { upper.push(null); lower.push(null); continue; }
        let sumSq = 0;
        for (let j = i - period + 1; j <= i; j++) sumSq += (closes[j] - sma[i]) ** 2;
        const std = Math.sqrt(sumSq / period);
        upper.push(sma[i] + stdDev * std);
        lower.push(sma[i] - stdDev * std);
    }
    return { middle: sma, upper, lower };
}

/**
 * Stochastic Oscillator — Fixed: proper null handling for D-line
 */
export function Stochastic(highs, lows, closes, kPeriod = 14, dPeriod = 3) {
    const k = [];
    for (let i = 0; i < closes.length; i++) {
        if (i < kPeriod - 1) { k.push(null); continue; }
        let hh = -Infinity, ll = Infinity;
        for (let j = i - kPeriod + 1; j <= i; j++) {
            if (highs[j] > hh) hh = highs[j];
            if (lows[j] < ll) ll = lows[j];
        }
        const range = hh - ll;
        k.push(range === 0 ? 50 : ((closes[i] - ll) / range) * 100);
    }

    // D is SMA of K (only over valid K values, preserving null positions)
    const d = new Array(k.length).fill(null);
    for (let i = kPeriod - 1 + dPeriod - 1; i < k.length; i++) {
        const slice = k.slice(i - dPeriod + 1, i + 1);
        if (slice.every(v => v !== null)) {
            d[i] = slice.reduce((a, b) => a + b, 0) / dPeriod;
        }
    }
    return { k, d };
}

/** ADX — Average Directional Index */
export function ADX(highs, lows, closes, period = 14) {
    const plusDM = [], minusDM = [], tr = [];
    for (let i = 0; i < closes.length; i++) {
        if (i === 0) { plusDM.push(0); minusDM.push(0); tr.push(highs[i] - lows[i]); continue; }
        const up = highs[i] - highs[i - 1];
        const dn = lows[i - 1] - lows[i];
        plusDM.push(up > dn && up > 0 ? up : 0);
        minusDM.push(dn > up && dn > 0 ? dn : 0);
        tr.push(Math.max(highs[i] - lows[i], Math.abs(highs[i] - closes[i - 1]), Math.abs(lows[i] - closes[i - 1])));
    }

    // Wilder smoothing
    const smTR = wilderSmooth(tr, period);
    const smPDM = wilderSmooth(plusDM, period);
    const smMDM = wilderSmooth(minusDM, period);

    const plusDI = [], minusDI = [], dx = [];
    for (let i = 0; i < closes.length; i++) {
        if (smTR[i] === null || smTR[i] === 0) { plusDI.push(null); minusDI.push(null); dx.push(null); continue; }
        const pdi = (smPDM[i] / smTR[i]) * 100;
        const mdi = (smMDM[i] / smTR[i]) * 100;
        plusDI.push(pdi); minusDI.push(mdi);
        const denom = pdi + mdi;
        dx.push(denom === 0 ? 0 : (Math.abs(pdi - mdi) / denom) * 100);
    }

    // ADX = Wilder smooth of DX
    const adxRaw = wilderSmooth(dx.map(v => v ?? 0), period);
    for (let i = 0; i < period * 2 - 1 && i < adxRaw.length; i++) adxRaw[i] = null;

    return { adx: adxRaw, plusDI, minusDI };
}

function wilderSmooth(data, period) {
    const result = new Array(data.length).fill(null);
    let sum = 0;
    for (let i = 0; i < period && i < data.length; i++) sum += (data[i] ?? 0);
    if (data.length >= period) {
        result[period - 1] = sum / period;
        for (let i = period; i < data.length; i++) {
            result[i] = (result[i - 1] * (period - 1) + (data[i] ?? 0)) / period;
        }
    }
    return result;
}

/** MFI — Money Flow Index */
export function MFI(highs, lows, closes, volumes, period = 14) {
    const tp = closes.map((c, i) => (highs[i] + lows[i] + c) / 3);
    const mf = tp.map((t, i) => t * volumes[i]);
    const result = [];
    for (let i = 0; i < closes.length; i++) {
        if (i < period) { result.push(null); continue; }
        let pos = 0, neg = 0;
        for (let j = i - period + 1; j <= i; j++) {
            if (tp[j] > tp[j - 1]) pos += mf[j];
            else neg += mf[j];
        }
        const ratio = neg === 0 ? Infinity : pos / neg;
        result.push(neg === 0 ? 100 : 100 - 100 / (1 + ratio));
    }
    return result;
}

/** OBV */
export function OBV(closes, volumes) {
    const result = [0];
    for (let i = 1; i < closes.length; i++) {
        if (closes[i] > closes[i - 1]) result.push(result[i - 1] + volumes[i]);
        else if (closes[i] < closes[i - 1]) result.push(result[i - 1] - volumes[i]);
        else result.push(result[i - 1]);
    }
    return result;
}

/** VWAP */
export function VWAP(highs, lows, closes, volumes) {
    const result = [];
    let cumVol = 0, cumTP = 0;
    for (let i = 0; i < closes.length; i++) {
        const tp = (highs[i] + lows[i] + closes[i]) / 3;
        cumTP += tp * volumes[i];
        cumVol += volumes[i];
        result.push(cumVol === 0 ? tp : cumTP / cumVol);
    }
    return result;
}

/** ATR — Average True Range (Wilder smoothing) */
export function ATR(highs, lows, closes, period = 14) {
    const tr = [highs[0] - lows[0]];
    for (let i = 1; i < closes.length; i++) {
        tr.push(Math.max(
            highs[i] - lows[i],
            Math.abs(highs[i] - closes[i - 1]),
            Math.abs(lows[i] - closes[i - 1])
        ));
    }
    return wilderSmooth(tr, period);
}

/** CCI — Commodity Channel Index */
export function CCI(highs, lows, closes, period = 20) {
    const tp = closes.map((c, i) => (highs[i] + lows[i] + c) / 3);
    const result = [];
    for (let i = 0; i < closes.length; i++) {
        if (i < period - 1) { result.push(null); continue; }
        const slice = tp.slice(i - period + 1, i + 1);
        const avg = slice.reduce((a, b) => a + b, 0) / period;
        const meanDev = slice.reduce((a, b) => a + Math.abs(b - avg), 0) / period;
        result.push(meanDev === 0 ? 0 : (tp[i] - avg) / (0.015 * meanDev));
    }
    return result;
}

/** Williams %R */
export function WilliamsR(highs, lows, closes, period = 14) {
    const result = [];
    for (let i = 0; i < closes.length; i++) {
        if (i < period - 1) { result.push(null); continue; }
        let hh = -Infinity, ll = Infinity;
        for (let j = i - period + 1; j <= i; j++) {
            if (highs[j] > hh) hh = highs[j];
            if (lows[j] < ll) ll = lows[j];
        }
        const range = hh - ll;
        result.push(range === 0 ? -50 : ((hh - closes[i]) / range) * -100);
    }
    return result;
}

/**
 * Pivot Points (Standard) — Fixed: includes R3 & S3
 */
export function PivotPoints(high, low, close) {
    const pp = (high + low + close) / 3;
    const r1 = 2 * pp - low;
    const s1 = 2 * pp - high;
    const r2 = pp + (high - low);
    const s2 = pp - (high - low);
    const r3 = high + 2 * (pp - low);
    const s3 = low - 2 * (high - pp);
    return { pp, r1, r2, r3, s1, s2, s3 };
}

/** Calculate all indicators at once */
export function calculateAllIndicators(chartData) {
    const closes = chartData.map(d => d.close);
    const highs  = chartData.map(d => d.high);
    const lows   = chartData.map(d => d.low);
    const volumes= chartData.map(d => d.volume);

    const sma5   = SMA(closes, 5);
    const sma10  = SMA(closes, 10);
    const sma20  = SMA(closes, 20);
    const sma50  = SMA(closes, 50);
    const sma200 = SMA(closes, 200);
    const ema12  = EMA(closes, 12);
    const ema26  = EMA(closes, 26);
    const rsi    = RSI(closes, 14);
    const macd   = MACD(closes);
    const bb     = BollingerBands(closes, 20, 2);
    const stoch  = Stochastic(highs, lows, closes);
    const adx    = ADX(highs, lows, closes);
    const mfi    = MFI(highs, lows, closes, volumes);
    const obv    = OBV(closes, volumes);
    const vwap   = VWAP(highs, lows, closes, volumes);
    const atr    = ATR(highs, lows, closes, 14);
    const cci    = CCI(highs, lows, closes, 20);
    const wr     = WilliamsR(highs, lows, closes, 14);

    const lastIdx = chartData.length - 1;
    const pivots  = lastIdx >= 0
        ? PivotPoints(highs[lastIdx], lows[lastIdx], closes[lastIdx])
        : null;

    return {
        sma: { sma5, sma10, sma20, sma50, sma200 },
        ema: { ema12, ema26 },
        rsi, macd, bb, stoch, adx,
        mfi, obv, vwap, atr, cci,
        williams_r: wr,
        pivots,
    };
}

/** Technical analysis summary */
export function getTechnicalSummary(indicators, chartData) {
    const len = chartData.length;
    const last = len - 1;
    if (last < 0) return { signal: 'NEUTRAL', score: 0, buySignals: 0, sellSignals: 0, details: [] };

    const details = [];
    let buy = 0, sell = 0;
    const close = chartData[last].close;

    // RSI
    const rsi = indicators.rsi[last];
    if (rsi !== null) {
        if (rsi < 30)      { buy += 2;  details.push({ name: 'RSI', value: rsi.toFixed(1), signal: 'BUY',  desc: 'Oversold' }); }
        else if (rsi < 40) { buy += 1;  details.push({ name: 'RSI', value: rsi.toFixed(1), signal: 'BUY',  desc: 'Mendekati oversold' }); }
        else if (rsi > 70) { sell += 2; details.push({ name: 'RSI', value: rsi.toFixed(1), signal: 'SELL', desc: 'Overbought' }); }
        else if (rsi > 60) { sell += 1; details.push({ name: 'RSI', value: rsi.toFixed(1), signal: 'SELL', desc: 'Mendekati overbought' }); }
        else                {           details.push({ name: 'RSI', value: rsi.toFixed(1), signal: 'NEUTRAL', desc: 'Netral' }); }
    }

    // MACD
    const mh = indicators.macd.histogram[last];
    const mhPrev = indicators.macd.histogram[last - 1];
    const mv = indicators.macd.macd[last];
    if (mh !== null && mv !== null) {
        if (mh > 0 && mhPrev !== null && mhPrev <= 0)      { buy += 2;  details.push({ name: 'MACD', value: mv.toFixed(2), signal: 'BUY',  desc: 'Bullish crossover' }); }
        else if (mh < 0 && mhPrev !== null && mhPrev >= 0) { sell += 2; details.push({ name: 'MACD', value: mv.toFixed(2), signal: 'SELL', desc: 'Bearish crossover' }); }
        else if (mh > 0)  { buy += 1;  details.push({ name: 'MACD', value: mv.toFixed(2), signal: 'BUY',  desc: 'Bullish' }); }
        else              { sell += 1; details.push({ name: 'MACD', value: mv.toFixed(2), signal: 'SELL', desc: 'Bearish' }); }
    }

    // SMA Cross
    const sma20 = indicators.sma.sma20[last];
    const sma50 = indicators.sma.sma50[last];
    const sma20p = indicators.sma.sma20[last - 1];
    const sma50p = indicators.sma.sma50[last - 1];
    if (sma20 !== null && sma50 !== null && sma20p !== null && sma50p !== null) {
        if (sma20 > sma50 && sma20p <= sma50p) { buy += 3;  details.push({ name: 'Golden Cross', value: `SMA20: ${sma20.toFixed(0)}`, signal: 'BUY',  desc: 'SMA20 > SMA50' }); }
        else if (sma20 < sma50 && sma20p >= sma50p) { sell += 3; details.push({ name: 'Death Cross',  value: `SMA20: ${sma20.toFixed(0)}`, signal: 'SELL', desc: 'SMA20 < SMA50' }); }
        if (close > sma20) { buy += 1;  details.push({ name: 'Price vs SMA20', value: close.toFixed(0), signal: 'BUY',  desc: 'Di atas SMA20' }); }
        else               { sell += 1; details.push({ name: 'Price vs SMA20', value: close.toFixed(0), signal: 'SELL', desc: 'Di bawah SMA20' }); }
    }

    // Bollinger
    const bbu = indicators.bb.upper[last];
    const bbl = indicators.bb.lower[last];
    if (bbu !== null && bbl !== null) {
        if (close <= bbl)      { buy += 2;  details.push({ name: 'Bollinger', value: close.toFixed(0), signal: 'BUY',     desc: 'Menyentuh lower band' }); }
        else if (close >= bbu) { sell += 2; details.push({ name: 'Bollinger', value: close.toFixed(0), signal: 'SELL',    desc: 'Menyentuh upper band' }); }
        else                   {            details.push({ name: 'Bollinger', value: close.toFixed(0), signal: 'NEUTRAL', desc: 'Dalam band' }); }
    }

    // Stochastic
    const sk = indicators.stoch.k[last];
    const sd = indicators.stoch.d[last];
    if (sk !== null && sd !== null) {
        if (sk < 20 && sd < 20)  { buy += 2;  details.push({ name: 'Stochastic', value: sk.toFixed(1), signal: 'BUY',     desc: 'Oversold' }); }
        else if (sk > 80 && sd > 80) { sell += 2; details.push({ name: 'Stochastic', value: sk.toFixed(1), signal: 'SELL',    desc: 'Overbought' }); }
        else                     {            details.push({ name: 'Stochastic', value: sk.toFixed(1), signal: 'NEUTRAL', desc: 'Netral' }); }
    }

    // MFI
    const mfi = indicators.mfi[last];
    if (mfi !== null) {
        if (mfi < 20)      { buy += 1;  details.push({ name: 'MFI', value: mfi.toFixed(1), signal: 'BUY',     desc: 'Oversold' }); }
        else if (mfi > 80) { sell += 1; details.push({ name: 'MFI', value: mfi.toFixed(1), signal: 'SELL',    desc: 'Overbought' }); }
        else               {            details.push({ name: 'MFI', value: mfi.toFixed(1), signal: 'NEUTRAL', desc: 'Netral' }); }
    }

    // ADX
    const adxV = indicators.adx.adx[last];
    const pdi  = indicators.adx.plusDI[last];
    const mdi  = indicators.adx.minusDI[last];
    if (adxV !== null && pdi !== null && mdi !== null) {
        if (adxV > 25 && pdi > mdi)  { buy += 1;  details.push({ name: 'ADX', value: adxV.toFixed(1), signal: 'BUY',     desc: 'Tren kuat naik' }); }
        else if (adxV > 25 && mdi > pdi) { sell += 1; details.push({ name: 'ADX', value: adxV.toFixed(1), signal: 'SELL',    desc: 'Tren kuat turun' }); }
        else                         {            details.push({ name: 'ADX', value: adxV.toFixed(1), signal: 'NEUTRAL', desc: 'Tren lemah' }); }
    }

    // CCI
    const cci = indicators.cci?.[last];
    if (cci !== null && cci !== undefined) {
        if (cci < -100)      { buy += 1;  details.push({ name: 'CCI', value: cci.toFixed(1), signal: 'BUY',     desc: 'Oversold' }); }
        else if (cci > 100)  { sell += 1; details.push({ name: 'CCI', value: cci.toFixed(1), signal: 'SELL',    desc: 'Overbought' }); }
        else                 {            details.push({ name: 'CCI', value: cci.toFixed(1), signal: 'NEUTRAL', desc: 'Netral' }); }
    }

    // Williams %R
    const wr = indicators.williams_r?.[last];
    if (wr !== null && wr !== undefined) {
        if (wr < -80)      { buy += 1;  details.push({ name: 'Williams %R', value: wr.toFixed(1), signal: 'BUY',     desc: 'Oversold' }); }
        else if (wr > -20) { sell += 1; details.push({ name: 'Williams %R', value: wr.toFixed(1), signal: 'SELL',    desc: 'Overbought' }); }
        else               {            details.push({ name: 'Williams %R', value: wr.toFixed(1), signal: 'NEUTRAL', desc: 'Netral' }); }
    }

    const total = buy + sell;
    const score = total === 0 ? 0 : ((buy - sell) / total) * 100;

    let signal;
    if (score > 30) signal = 'STRONG BUY';
    else if (score > 10) signal = 'BUY';
    else if (score < -30) signal = 'STRONG SELL';
    else if (score < -10) signal = 'SELL';
    else signal = 'NEUTRAL';

    return { signal, score, buySignals: buy, sellSignals: sell, details };
}
