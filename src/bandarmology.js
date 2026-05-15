// ============================================================
//  bandarmology.js — Smart Money & Bandar Tracking (Enhanced)
// ============================================================

/**
 * Compute rolling average volume (true 20-bar rolling, no bias at start)
 */
function rollingAvgVol(volumes, period = 20) {
    return volumes.map((_, i) => {
        const start = Math.max(0, i - period + 1);
        const slice = volumes.slice(start, i + 1);
        return slice.reduce((a, b) => a + b, 0) / slice.length;
    });
}

/**
 * Detect unusual volume days (> multiplier × 20-bar avg)
 */
export function detectUnusualVolume(chartData, multiplier = 2) {
    const volumes = chartData.map(d => d.volume);
    const avg = rollingAvgVol(volumes, 20);
    return chartData.map((d, i) => ({
        date: d.date,
        volume: d.volume,
        avgVolume: avg[i],
        ratio: avg[i] > 0 ? d.volume / avg[i] : 0,
        isUnusual: avg[i] > 0 && d.volume > avg[i] * multiplier,
    }));
}

/**
 * Accumulation / Distribution Line (Williams AD)
 */
export function accumulationDistribution(chartData) {
    let cumAD = 0;
    return chartData.map(d => {
        const { high, low, close, volume } = d;
        const range = high - low;
        const clv = range === 0 ? 0 : ((close - low) - (high - close)) / range;
        const adValue = clv * volume;
        cumAD += adValue;
        return {
            date: d.date,
            clv,
            adValue,
            cumAD,
            phase: clv > 0.3 ? 'ACCUMULATION' : clv < -0.3 ? 'DISTRIBUTION' : 'NEUTRAL',
        };
    });
}

/**
 * Chaikin Money Flow (CMF) — more reliable than simple CLV
 * Period = 20 bars
 */
export function chaikinMoneyFlow(chartData, period = 20) {
    const result = [];
    for (let i = 0; i < chartData.length; i++) {
        if (i < period - 1) { result.push(null); continue; }
        let mfvSum = 0, volSum = 0;
        for (let j = i - period + 1; j <= i; j++) {
            const { high, low, close, volume } = chartData[j];
            const range = high - low;
            const clv = range === 0 ? 0 : ((close - low) - (high - close)) / range;
            mfvSum += clv * volume;
            volSum += volume;
        }
        result.push(volSum === 0 ? 0 : mfvSum / volSum);
    }
    return result;
}

/**
 * Price-Volume Trend (PVT)
 */
export function priceVolumeTrend(chartData) {
    const result = [0];
    for (let i = 1; i < chartData.length; i++) {
        const prev = chartData[i - 1].close;
        const curr = chartData[i].close;
        const pvt = result[i - 1] + ((curr - prev) / prev) * chartData[i].volume;
        result.push(pvt);
    }
    return result;
}

/**
 * Smart money detection — Enhanced with more signal types
 */
export function smartMoneyDetection(chartData) {
    const volumes = chartData.map(d => d.volume);
    const avgVol = rollingAvgVol(volumes, 20);

    return chartData.slice(1).map((curr, i) => {
        const prev = chartData[i]; // i is offset by 1
        const priceChange = ((curr.close - prev.close) / prev.close) * 100;
        const volChange = prev.volume > 0 ? ((curr.volume - prev.volume) / prev.volume) * 100 : 0;
        const volRatio = avgVol[i + 1] > 0 ? curr.volume / avgVol[i + 1] : 1;
        const range = curr.high - curr.low;
        const upperWick = range > 0 ? (curr.high - Math.max(curr.open, curr.close)) / range : 0;
        const lowerWick = range > 0 ? (Math.min(curr.open, curr.close) - curr.low) / range : 0;
        const bodyRatio = range > 0 ? Math.abs(curr.close - curr.open) / range : 0;
        const closeLocation = range > 0 ? (curr.close - curr.low) / range : 0.5; // 0=low, 1=high

        let signal = 'NEUTRAL';
        let description = '';

        // SMART BUY: harga turun/flat, volume tinggi, close dekat high (akumulasi bandar)
        if (priceChange <= 0.5 && volRatio > 1.8 && closeLocation > 0.6) {
            signal = 'SMART_BUY';
            description = `Volume ${volRatio.toFixed(1)}x avg saat harga turun, close dekat high — akumulasi bandar`;
        }
        // SMART SELL: harga naik, volume sangat tinggi, upper wick panjang (distribusi)
        else if (priceChange > 0 && volRatio > 1.8 && upperWick > 0.35) {
            signal = 'SMART_SELL';
            description = `Harga naik ${priceChange.toFixed(1)}% dgn upper wick panjang & vol ${volRatio.toFixed(1)}x — distribusi bandar`;
        }
        // QUIET ACCUMULATION: volume rendah, body kecil, lower wick dominan (diam-diam)
        else if (volRatio < 0.6 && bodyRatio < 0.25 && lowerWick > 0.45) {
            signal = 'QUIET_ACCUMULATION';
            description = `Vol rendah ${volRatio.toFixed(1)}x, body kecil, lower wick panjang — akumulasi diam-diam`;
        }
        // BREAKOUT: harga naik signifikan dengan volume meledak
        else if (priceChange > 2.5 && volRatio > 2.5) {
            signal = 'BREAKOUT';
            description = `Breakout +${priceChange.toFixed(1)}% dgn vol ${volRatio.toFixed(1)}x avg — momentum kuat`;
        }
        // PANIC SELL: harga turun signifikan dengan volume meledak
        else if (priceChange < -2.5 && volRatio > 2.5) {
            signal = 'PANIC_SELL';
            description = `Panic sell ${priceChange.toFixed(1)}% dgn vol ${volRatio.toFixed(1)}x avg — tekanan jual ekstrem`;
        }
        // REVERSAL SIGNAL: doji/hammer di area oversold volume tinggi
        else if (Math.abs(priceChange) < 0.5 && bodyRatio < 0.15 && volRatio > 1.5) {
            signal = 'REVERSAL_DOJI';
            description = `Doji/spinning top dgn vol ${volRatio.toFixed(1)}x — potensi pembalikan arah`;
        }

        return {
            date: curr.date,
            priceChange: priceChange.toFixed(2),
            volChange: volChange.toFixed(2),
            volRatio: volRatio.toFixed(2),
            signal,
            description,
        };
    });
}

/**
 * Estimasi aliran dana asing vs domestik (simplified model)
 * Real data butuh broker summary — ini estimasi via CLV + volume pattern
 */
export function estimateForeignFlow(chartData) {
    return chartData.map(d => {
        const { open, high, low, close, volume } = d;
        const range = high - low;
        const clv = range === 0 ? 0 : ((close - low) - (high - close)) / range;
        // Estimasi: CLV positif = lebih banyak foreign buy (simplifikasi)
        const foreignRatio = Math.max(0, Math.min(1, 0.5 + clv * 0.3));
        return {
            date: d.date,
            totalVolume: volume,
            estimatedForeignVol: Math.round(volume * foreignRatio),
            estimatedDomesticVol: Math.round(volume * (1 - foreignRatio)),
            foreignRatio: (foreignRatio * 100).toFixed(1),
            netFlow: close >= open ? 'INFLOW' : 'OUTFLOW',
        };
    });
}

/**
 * Detect stealth accumulation phase using OBV divergence
 * Harga turun/sideways tapi OBV naik = stealth accumulation
 */
export function detectOBVDivergence(chartData) {
    if (chartData.length < 10) return null;
    const recent = chartData.slice(-20);

    // Compute OBV for recent window
    let obv = 0;
    const obvArr = recent.map((d, i) => {
        if (i === 0) return 0;
        if (d.close > recent[i - 1].close) obv += d.volume;
        else if (d.close < recent[i - 1].close) obv -= d.volume;
        return obv;
    });

    const priceStart = recent[0].close;
    const priceEnd   = recent[recent.length - 1].close;
    const obvStart   = obvArr[0];
    const obvEnd     = obvArr[obvArr.length - 1];

    const priceTrend = (priceEnd - priceStart) / priceStart * 100;
    const obvTrend   = obvEnd - obvStart;

    if (priceTrend < -1 && obvTrend > 0)  return { type: 'BULLISH_DIVERGENCE',  desc: 'Harga turun tapi OBV naik — stealth accumulation' };
    if (priceTrend > 1  && obvTrend < 0)  return { type: 'BEARISH_DIVERGENCE',  desc: 'Harga naik tapi OBV turun — distribusi tersembunyi' };
    if (Math.abs(priceTrend) < 1 && obvTrend > 0) return { type: 'SIDEWAYS_ACCUMULATION', desc: 'Harga sideways tapi OBV naik — akumulasi diam-diam' };
    return null;
}

/**
 * Institutional footprint: deteksi hari dengan volume sangat besar + close kuat
 * Mengindikasikan pembelian institusional
 */
export function detectInstitutionalFootprint(chartData) {
    const volumes = chartData.map(d => d.volume);
    const avg = rollingAvgVol(volumes, 20);
    const signals = [];

    for (let i = 5; i < chartData.length; i++) {
        const d = chartData[i];
        const range = d.high - d.low;
        const closeLocation = range > 0 ? (d.close - d.low) / range : 0.5;
        const volRatio = avg[i] > 0 ? d.volume / avg[i] : 1;

        // Institutional buy: volume > 3x avg, close di atas 70% range (strong close)
        if (volRatio > 3 && closeLocation > 0.7 && d.close > d.open) {
            signals.push({
                date: d.date,
                type: 'INSTITUTIONAL_BUY',
                volRatio: volRatio.toFixed(1),
                closeLocation: (closeLocation * 100).toFixed(0),
                desc: `Vol ${volRatio.toFixed(1)}x avg, strong close — institutional buying`,
            });
        }
        // Institutional sell: volume > 3x avg, close di bawah 30% range (weak close)
        else if (volRatio > 3 && closeLocation < 0.3 && d.close < d.open) {
            signals.push({
                date: d.date,
                type: 'INSTITUTIONAL_SELL',
                volRatio: volRatio.toFixed(1),
                closeLocation: (closeLocation * 100).toFixed(0),
                desc: `Vol ${volRatio.toFixed(1)}x avg, weak close — institutional selling`,
            });
        }
    }
    return signals.slice(-10); // last 10 signals
}

/**
 * Generate bandarmology summary — Enhanced
 */
export function getBandarmologySummary(chartData) {
    if (!chartData || chartData.length < 10) return null;

    const unusualVol   = detectUnusualVolume(chartData);
    const ad           = accumulationDistribution(chartData);
    const cmf          = chaikinMoneyFlow(chartData, 20);
    const pvt          = priceVolumeTrend(chartData);
    const smartMoney   = smartMoneyDetection(chartData);
    const foreignFlow  = estimateForeignFlow(chartData);
    const obvDiv       = detectOBVDivergence(chartData);
    const institutional= detectInstitutionalFootprint(chartData);

    // Recent 10 days analysis
    const recent10AD    = ad.slice(-10);
    const recent10Smart = smartMoney.slice(-10);
    const recent10UV    = unusualVol.slice(-10);

    const accCount  = recent10AD.filter(a => a.phase === 'ACCUMULATION').length;
    const distCount = recent10AD.filter(a => a.phase === 'DISTRIBUTION').length;

    // Overall phase — also consider CMF
    const lastCMF = cmf.filter(v => v !== null).slice(-1)[0] ?? 0;
    let overallPhase = 'NEUTRAL';
    if (accCount >= 6 || lastCMF > 0.15)       overallPhase = 'ACCUMULATION';
    else if (distCount >= 6 || lastCMF < -0.15) overallPhase = 'DISTRIBUTION';
    else if (accCount > distCount || lastCMF > 0.05) overallPhase = 'EARLY_ACCUMULATION';
    else if (distCount > accCount || lastCMF < -0.05) overallPhase = 'EARLY_DISTRIBUTION';

    // Smart money counts
    const smartBuys  = recent10Smart.filter(s => s.signal === 'SMART_BUY' || s.signal === 'QUIET_ACCUMULATION').length;
    const smartSells = recent10Smart.filter(s => s.signal === 'SMART_SELL' || s.signal === 'PANIC_SELL').length;
    const breakouts  = recent10Smart.filter(s => s.signal === 'BREAKOUT').length;

    // Money flow days
    const recentFF = foreignFlow.slice(-10);
    const inflowDays = recentFF.filter(f => f.netFlow === 'INFLOW').length;

    // PVT trend
    const pvtLast5  = pvt.slice(-5);
    const pvtTrend  = pvtLast5[pvtLast5.length - 1] > pvtLast5[0] ? 'NAIK' : 'TURUN';

    // Bandar meter (0–100) — multi-factor
    let bandarMeter = 50;
    bandarMeter += (accCount - distCount) * 4;
    bandarMeter += (smartBuys - smartSells) * 8;
    bandarMeter += breakouts * 6;
    bandarMeter += (inflowDays - 5) * 3;
    bandarMeter += lastCMF * 30;                       // CMF factor
    if (obvDiv?.type === 'BULLISH_DIVERGENCE')  bandarMeter += 10;
    if (obvDiv?.type === 'BEARISH_DIVERGENCE')  bandarMeter -= 10;
    if (obvDiv?.type === 'SIDEWAYS_ACCUMULATION') bandarMeter += 7;
    bandarMeter += institutional.filter(s => s.type === 'INSTITUTIONAL_BUY').length  * 5;
    bandarMeter -= institutional.filter(s => s.type === 'INSTITUTIONAL_SELL').length * 5;
    bandarMeter = Math.max(0, Math.min(100, Math.round(bandarMeter)));

    return {
        overallPhase,
        bandarMeter,
        cmf: lastCMF,
        pvtTrend,
        obvDivergence: obvDiv,
        unusualVolumeCount: recent10UV.filter(v => v.isUnusual).length,
        smartBuys,
        smartSells,
        breakouts,
        inflowDays,
        outflowDays: 10 - inflowDays,
        institutionalSignals: institutional,
        recentSignals: recent10Smart
            .filter(s => s.signal !== 'NEUTRAL')
            .slice(-6)
            .map(s => ({ ...s })),
        unusualVolDays: recent10UV
            .filter(v => v.isUnusual)
            .slice(-5),
        adData: ad,
        foreignFlowData: foreignFlow,
    };
}
