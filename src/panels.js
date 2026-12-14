// ============================================================
//  panels.js — Institutional Quant, Derivatives, Stablecoin,
//              Macro Rotation, News Catalyst & Methodology UI
// ============================================================

import {
  formatAssetPrice,
  formatMoneyCompact,
  displaySymbolCode,
  STABLECOIN_ASSETS,
} from './api.js';

function escapeHtml(str = '') {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function renderQuantScorecard(quant, currency = 'IDR') {
  if (!quant || Object.keys(quant).length === 0) return '';

  const hurstColor = quant.hurst > 0.55
    ? 'var(--green)'
    : quant.hurst < 0.45
      ? 'var(--accent-cyan)'
      : 'var(--yellow)';

  const liqClass = quant.liquidityScore >= 80
    ? 'green'
    : quant.liquidityScore >= 60
      ? 'cyan'
      : 'red';

  const ticketLabel = currency === 'IDR' ? 'per Rp1 Miliar' : 'per $100K order';

  return `
    <div class="card animate-in" style="margin-top:var(--space-lg)">
      <div class="card-title" style="justify-content:space-between;flex-wrap:wrap">
        <span>🧬 Metrik Kuantitatif Institusi, Tail-Risk & Mikrostruktur</span>
        <span class="meta-tag ${liqClass}">Likuiditas: ${quant.liquidityTier}</span>
      </div>

      <div class="grid-4" style="margin-bottom:var(--space-lg)">
        <div class="stat-card">
          <div class="stat-value" style="color:${hurstColor}">${quant.hurst?.toFixed(3) ?? '0.500'}</div>
          <div class="stat-label">Hurst Exponent (H)</div>
          <div style="font-size:0.68rem;color:var(--text-secondary);margin-top:4px">${quant.regimeLabel || ''}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${quant.sharpeRatio >= 0.8 ? 'positive' : quant.sharpeRatio < 0 ? 'negative' : ''}">
            ${quant.sharpeRatio?.toFixed(2) ?? '0.00'}
          </div>
          <div class="stat-label">Sharpe Ratio (Rf ${quant.riskFreeRatePct}%)</div>
          <div style="font-size:0.68rem;color:var(--text-secondary);margin-top:4px">Sortino: <strong>${quant.sortinoRatio?.toFixed(2)}</strong></div>
        </div>
        <div class="stat-card">
          <div class="stat-value negative">-${quant.var95Pct?.toFixed(2)}%</div>
          <div class="stat-label">VaR Harian (95%)</div>
          <div style="font-size:0.68rem;color:var(--red-light);margin-top:4px">CVaR / Tail Loss: -${quant.cvar95Pct?.toFixed(2)}%</div>
        </div>
        <div class="stat-card">
          <div class="stat-value" style="color:var(--accent-cyan)">${quant.parkinsonVolPct?.toFixed(1)}%</div>
          <div class="stat-label">Parkinson Vol (Thn)</div>
          <div style="font-size:0.68rem;color:var(--text-secondary);margin-top:4px">Close Vol: ${quant.annualizedVolPct?.toFixed(1)}%</div>
        </div>
      </div>

      <div class="grid-2">
        <div>
          <div class="indicator-row">
            <span class="indicator-name">Annualized Log Return (${quant.tradingDays}H)</span>
            <span class="indicator-value ${quant.annualizedReturnPct >= 0 ? 'positive' : 'negative'}">
              ${quant.annualizedReturnPct >= 0 ? '+' : ''}${quant.annualizedReturnPct}%
            </span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Maximum Drawdown & Calmar Ratio</span>
            <span class="indicator-value negative">
              ${quant.maxDrawdownPct}% <span style="color:var(--text-muted);font-weight:400">(Calmar ${quant.calmarRatio})</span>
            </span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Price Z-Score (20-Periode)</span>
            <span class="indicator-value ${quant.zScore20 <= -1.5 ? 'positive' : quant.zScore20 >= 1.8 ? 'negative' : ''}">
              ${quant.zScore20 >= 0 ? '+' : ''}${quant.zScore20}σ
            </span>
          </div>
        </div>

        <div>
          <div class="indicator-row">
            <span class="indicator-name">Distribusi Return (Skew / Kurtosis)</span>
            <span class="indicator-value">
              ${quant.skewness} / ${quant.excessKurtosis}
              ${quant.fatTailRisk ? '<span class="meta-tag red" style="margin-left:6px">FAT-TAIL</span>' : ''}
            </span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Rata-rata Nilai Transaksi Harian (20H)</span>
            <span class="indicator-value" style="color:var(--accent-cyan)">
              ${formatMoneyCompact(quant.avgDailyValue, currency)}
            </span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Amihud Price Impact (${ticketLabel})</span>
            <span class="indicator-value ${quant.amihudImpactPct < 0.25 ? 'positive' : 'negative'}">
              ~${quant.amihudImpactPct}%
            </span>
          </div>
        </div>
      </div>
    </div>
  `;
}

export function renderDerivativesCard(deriv) {
  if (!deriv) return '';

  const sig = deriv.positioningSignal || '';
  const badgeCls = sig.includes('WHALE LONG') || sig.includes('SHORT SQUEEZE')
    ? 'signal-buy'
    : sig.includes('CROWDED LONG') || sig.includes('HEDGING')
      ? 'signal-sell'
      : 'signal-neutral';

  return `
    <div class="card animate-in" style="margin-top:var(--space-lg);border:1px solid rgba(139,92,246,0.35)">
      <div class="card-title" style="justify-content:space-between;flex-wrap:wrap">
        <span>⚡ Posisi Derivatif & Perpetual Futures (${deriv.source})</span>
        <span class="signal-badge ${badgeCls}" style="font-size:0.65rem">${deriv.positioningSignal}</span>
      </div>
      <div style="font-size:0.78rem;color:var(--text-secondary);margin-bottom:var(--space-md)">
        ${escapeHtml(deriv.positioningDesc)}
      </div>

      <div class="grid-4" style="margin-bottom:var(--space-md)">
        <div class="stat-card">
          <div class="stat-value ${deriv.fundingRate8hPct >= 0 ? 'positive' : 'negative'}">
            ${deriv.fundingRate8hPct >= 0 ? '+' : ''}${deriv.fundingRate8hPct.toFixed(4)}%
          </div>
          <div class="stat-label">Funding Rate (8J)</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">Carry: ${deriv.annualizedFundingPct >= 0 ? '+' : ''}${deriv.annualizedFundingPct}%/thn</div>
        </div>
        <div class="stat-card">
          <div class="stat-value" style="color:var(--accent-cyan)">${formatMoneyCompact(deriv.openInterestUsd, 'USD')}</div>
          <div class="stat-label">Open Interest (USD)</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">${deriv.openInterestContracts.toLocaleString('en-US')} kontrak</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${deriv.basisBps >= 0 ? 'positive' : 'negative'}">
            ${deriv.basisBps >= 0 ? '+' : ''}${deriv.basisBps} bps
          </div>
          <div class="stat-label">Perp-Index Basis</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">Mark: $${deriv.markPrice}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${deriv.perpTakerBuySellRatio >= 1 ? 'positive' : 'negative'}">
            ${deriv.perpTakerBuySellRatio.toFixed(3)}
          </div>
          <div class="stat-label">Perp Taker Buy/Sell</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">${deriv.perpTakerBuySellRatio >= 1 ? 'Agresor Beli Dominan' : 'Agresor Jual Dominan'}</div>
        </div>
      </div>

      <div class="grid-2">
        <div style="padding:var(--space-md);background:rgba(31,41,55,0.45);border-radius:var(--radius-sm)">
          <div style="display:flex;justify-content:space-between;font-size:0.75rem;margin-bottom:6px">
            <span>🐋 <strong>Top Trader (Whale)</strong> Long: <strong class="positive">${deriv.whaleLongPct}%</strong></span>
            <span>Short: <strong class="negative">${deriv.whaleShortPct}%</strong> (L/S ${deriv.whaleLsRatio})</span>
          </div>
          <div class="flow-bar" style="height:14px;margin:0">
            <div class="flow-bar-in" style="width:${deriv.whaleLongPct}%"></div>
            <div class="flow-bar-out" style="width:${deriv.whaleShortPct}%"></div>
          </div>
        </div>
        <div style="padding:var(--space-md);background:rgba(31,41,55,0.45);border-radius:var(--radius-sm)">
          <div style="display:flex;justify-content:space-between;font-size:0.75rem;margin-bottom:6px">
            <span>👥 <strong>Global Ritel</strong> Long: <strong class="positive">${deriv.retailLongPct}%</strong></span>
            <span>Short: <strong class="negative">${deriv.retailShortPct}%</strong> (L/S ${deriv.retailLsRatio})</span>
          </div>
          <div class="flow-bar" style="height:14px;margin:0">
            <div class="flow-bar-in" style="width:${deriv.retailLongPct}%"></div>
            <div class="flow-bar-out" style="width:${deriv.retailShortPct}%"></div>
          </div>
        </div>
      </div>
    </div>
  `;
}

export function renderStablecoinTab(container, overview, onSelectSymbol) {
  if (!overview) {
    container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">💵</div>Memuat intelijen likuiditas stablecoin global...</div>';
    return;
  }

  const net7 = overview.netMint7dUsd || 0;
  const net30 = overview.netMint30dUsd || 0;
  const regimeCls = net7 > 100_000_000 ? 'signal-buy' : net7 < -300_000_000 ? 'signal-sell' : 'signal-neutral';

  container.innerHTML = `
    <div class="animate-in">
      <div class="card" style="margin-bottom:var(--space-lg);border-left:4px solid ${net7 >= 0 ? 'var(--green)' : 'var(--red)'}">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px">
          <div class="card-title" style="margin:0">💵 Global Stablecoin Liquidity & Mint/Burn Dry-Powder Monitor</div>
          <span class="signal-badge ${regimeCls}">${overview.liquidityRegime}</span>
        </div>
        <div style="font-size:0.83rem;color:var(--text-secondary)">
          ${escapeHtml(overview.liquidityNarrative)}
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">
          <span style="font-size:0.72rem;color:var(--text-muted);align-self:center">Klik untuk buka Chart & Analisis:</span>
          ${STABLECOIN_ASSETS.map(s => `
            <button class="chart-range-btn" data-stable-jump="${s.symbol}" style="font-family:var(--font-mono);font-size:0.72rem">
              ${s.code} (${s.pegTarget === 1.0 ? '$1 Peg' : 'Safe Haven'})
            </button>
          `).join('')}
        </div>
      </div>

      <div class="grid-4" style="margin-bottom:var(--space-lg)">
        <div class="stat-card">
          <div class="stat-value" style="color:var(--accent-cyan)">${formatMoneyCompact(overview.totalCirculatingUsd, 'USD')}</div>
          <div class="stat-label">Total Suplai Beredar</div>
          <div style="font-size:0.68rem;color:var(--text-muted);margin-top:4px">Global USD Pegged MCap</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${net7 >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(net7, 'USD', true)}</div>
          <div class="stat-label">7D Net Mint / Burn</div>
          <div style="font-size:0.68rem;color:var(--text-muted);margin-top:4px">1D: ${formatMoneyCompact(overview.netMint1dUsd, 'USD', true)}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${net30 >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(net30, 'USD', true)}</div>
          <div class="stat-label">30D Arus Likuiditas</div>
          <div style="font-size:0.68rem;color:var(--text-muted);margin-top:4px">${net30 >= 0 ? 'Ekspansi Modal Baru' : 'Redemption ke Fiat'}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${overview.usdtDominancePct}% / ${overview.usdcDominancePct}%</div>
          <div class="stat-label">Dominasi USDT / USDC</div>
          <div style="font-size:0.68rem;color:var(--text-muted);margin-top:4px">Kurs: Rp${Math.round(overview.usdIdrRate || 16250).toLocaleString('id-ID')}/USD</div>
        </div>
      </div>

      <div class="card">
        <div class="card-title">🏛️ Top-Tier Stablecoins — Paritas Peg (bps), Suplai & Arus Cetak/Bakar</div>
        <div style="overflow-x:auto">
          <table class="screener-table">
            <thead>
              <tr>
                <th>Aset</th>
                <th>Mekanisme</th>
                <th>Harga (USD)</th>
                <th>Ekuivalen IDR</th>
                <th>Deviasi Peg</th>
                <th>Status Peg</th>
                <th>Suplai Beredar</th>
                <th>Arus 7 Hari</th>
                <th>Arus 30 Hari</th>
                <th>Dominasi</th>
              </tr>
            </thead>
            <tbody>
              ${(overview.stablecoins || []).map(st => {
                const bps = st.pegDeviationBps;
                const bpsCls = Math.abs(bps) < 15 ? 'positive' : Math.abs(bps) < 50 ? '' : 'negative';
                const statusBadge = st.pegStatus === 'HEALTHY'
                  ? 'signal-buy'
                  : st.pegStatus === 'WATCH'
                    ? 'signal-neutral'
                    : 'signal-sell';
                return `
                  <tr data-stable-row="${st.appSymbol}">
                    <td>
                      <strong style="font-family:var(--font-mono);color:var(--accent-cyan)">${escapeHtml(st.symbol)}</strong>
                      <div style="font-size:0.68rem;color:var(--text-muted)">${escapeHtml(st.name)}</div>
                    </td>
                    <td style="font-size:0.72rem;color:var(--text-secondary)">${escapeHtml(st.mechanism)}</td>
                    <td style="font-family:var(--font-mono);font-weight:700">$${Number(st.price).toFixed(5)}</td>
                    <td style="font-family:var(--font-mono);color:var(--text-secondary)">Rp${Math.round(st.priceIdr).toLocaleString('id-ID')}</td>
                    <td class="${bpsCls}" style="font-family:var(--font-mono)">${bps >= 0 ? '+' : ''}${bps.toFixed(1)} bps</td>
                    <td><span class="signal-badge ${statusBadge}" style="font-size:0.6rem">${st.pegStatus}</span></td>
                    <td style="font-family:var(--font-mono)">${formatMoneyCompact(st.circulatingUsd, 'USD')}</td>
                    <td class="${st.flow7dUsd >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">
                      ${formatMoneyCompact(st.flow7dUsd, 'USD', true)} (${st.change7dPct >= 0 ? '+' : ''}${st.change7dPct}%)
                    </td>
                    <td class="${st.flow30dUsd >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">
                      ${formatMoneyCompact(st.flow30dUsd, 'USD', true)}
                    </td>
                    <td style="font-family:var(--font-mono)">${st.dominancePct}%</td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  container.querySelectorAll('[data-stable-jump], [data-stable-row]').forEach(el => {
    el.addEventListener('click', () => {
      const sym = el.dataset.stableJump || el.dataset.stableRow;
      if (sym && onSelectSymbol) onSelectSymbol(sym);
    });
  });
}

export function renderMacroNewsTab(container, macroData, newsData, activeNewsCat, selectedSymbol, handlers) {
  const m = macroData;
  const n = newsData;

  const riskScore = m?.macroRiskScore ?? 50;
  const riskColor = riskScore >= 62 ? 'var(--green)' : riskScore <= 38 ? 'var(--red)' : 'var(--yellow)';
  const fng = m?.cryptoFearGreed || { value: 50, classification: 'Neutral' };
  const pulse = n?.sentimentPulse || { score: 50, label: 'NETRAL', bullishCount: 0, bearishCount: 0, neutralCount: 0 };

  container.innerHTML = `
    <div class="animate-in">
      <!-- Macro Regime Hero -->
      <div class="card" style="margin-bottom:var(--space-lg);border:1px solid ${riskColor}44">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:var(--space-md)">
          <div style="flex:1;min-width:260px">
            <div style="font-size:0.7rem;text-transform:uppercase;letter-spacing:1.5px;color:var(--text-muted)">
              🌍 Global Cross-Asset Macro & Capital Flow Regime
            </div>
            <div style="font-size:1.45rem;font-weight:800;color:${riskColor};margin:6px 0">
              ${m ? escapeHtml(m.macroRegime) : 'Memuat Regime Makro...'}
            </div>
            <div style="font-size:0.82rem;color:var(--text-secondary)">
              ${m ? escapeHtml(m.allocationNarrative) : ''}
            </div>
          </div>

          <div style="display:flex;gap:var(--space-lg);align-items:center">
            <div style="text-align:center">
              <div style="font-size:0.68rem;color:var(--text-muted)">MACRO RISK-ON</div>
              <div style="font-size:2rem;font-weight:900;font-family:var(--font-mono);color:${riskColor}">${riskScore}/100</div>
            </div>
            <div style="width:1px;height:42px;background:var(--border-glass)"></div>
            <div style="text-align:center">
              <div style="font-size:0.68rem;color:var(--text-muted)">CRYPTO FEAR & GREED</div>
              <div style="font-size:1.6rem;font-weight:800;font-family:var(--font-mono);color:var(--accent-cyan)">${fng.value}</div>
              <div style="font-size:0.68rem;color:var(--text-secondary)">${escapeHtml(fng.classification)}</div>
            </div>
          </div>
        </div>

        ${m?.keyDrivers?.length ? `
          <div style="margin-top:var(--space-md);padding-top:var(--space-md);border-top:1px solid var(--border-subtle)">
            <div style="font-size:0.72rem;font-weight:700;color:var(--text-muted);text-transform:uppercase;margin-bottom:6px">
              🧭 Katalis Pergerakan Uang Lintas-Pasar Saat Ini:
            </div>
            ${m.keyDrivers.map(d => `
              <div style="font-size:0.78rem;color:var(--text-primary);margin-bottom:4px">• ${escapeHtml(d)}</div>
            `).join('')}
          </div>
        ` : ''}
      </div>

      <!-- Cross-Asset Benchmarks -->
      ${m?.benchmarks?.length ? `
        <div class="grid-4" style="margin-bottom:var(--space-lg)">
          ${m.benchmarks.map(b => `
            <div class="stat-card" style="text-align:left;padding:var(--space-md)">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <span style="font-size:0.78rem;font-weight:700;color:var(--text-primary)">${escapeHtml(b.label)}</span>
                <span class="meta-tag">${escapeHtml(b.category)}</span>
              </div>
              <div style="font-size:1.25rem;font-weight:800;font-family:var(--font-mono);margin:6px 0">
                ${b.unit === 'IDR' ? 'Rp' + Math.round(b.price).toLocaleString('id-ID') : b.unit === 'USD' ? '$' + b.price.toLocaleString('en-US') : b.price.toLocaleString('en-US') + (b.unit === '%' ? '%' : '')}
              </div>
              <div style="display:flex;justify-content:space-between;font-family:var(--font-mono);font-size:0.7rem">
                <span class="${b.change1dPct >= 0 ? 'positive' : 'negative'}">1H: ${b.change1dPct >= 0 ? '+' : ''}${b.change1dPct}%</span>
                <span class="${b.change5dPct >= 0 ? 'positive' : 'negative'}">5H: ${b.change5dPct >= 0 ? '+' : ''}${b.change5dPct}%</span>
                <span class="${b.change20dPct >= 0 ? 'positive' : 'negative'}">20H: ${b.change20dPct >= 0 ? '+' : ''}${b.change20dPct}%</span>
              </div>
            </div>
          `).join('')}
        </div>
      ` : ''}

      <!-- IDX Sector Relative Rotation (RRG) -->
      ${m?.idxSectorRotation?.length ? `
        <div class="card" style="margin-bottom:var(--space-lg)">
          <div class="card-title">🔄 Matriks Rotasi Sektor IDX terhadap IHSG (Relative Rotation Graph — RRG)</div>
          <div style="font-size:0.75rem;color:var(--text-secondary);margin-bottom:var(--space-md)">
            Melacak ke sektor mana uang institusi sedang berputar relatif terhadap indeks acuan IHSG (klik kode proxy untuk inspeksi saham utama).
          </div>
          <div style="overflow-x:auto">
            <table class="screener-table">
              <thead>
                <tr>
                  <th>Sektor IDX</th>
                  <th>Leader Proxy</th>
                  <th>Return 5H</th>
                  <th>Return 20H</th>
                  <th>RS vs IHSG (20H)</th>
                  <th>RS Momentum (5H)</th>
                  <th>Kuadran Rotasi</th>
                </tr>
              </thead>
              <tbody>
                ${m.idxSectorRotation.map(sec => {
                  const qCls = `rrg-${sec.quadrant.toLowerCase()}`;
                  return `
                    <tr data-rrg-sym="${sec.proxy}.JK">
                      <td style="font-weight:600">${escapeHtml(sec.sector)}</td>
                      <td><strong style="font-family:var(--font-mono);color:var(--accent-cyan)">${sec.proxy}</strong></td>
                      <td class="${sec.return5dPct >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">${sec.return5dPct >= 0 ? '+' : ''}${sec.return5dPct}%</td>
                      <td class="${sec.return20dPct >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">${sec.return20dPct >= 0 ? '+' : ''}${sec.return20dPct}%</td>
                      <td class="${sec.rsVsBenchmark20d >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">${sec.rsVsBenchmark20d >= 0 ? '+' : ''}${sec.rsVsBenchmark20d}%</td>
                      <td class="${sec.rsMomentum5d >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">${sec.rsMomentum5d >= 0 ? '+' : ''}${sec.rsMomentum5d}%</td>
                      <td><span class="rrg-quad ${qCls}">${sec.quadrant}</span></td>
                    </tr>
                  `;
                }).join('')}
              </tbody>
            </table>
          </div>
        </div>
      ` : ''}

      <!-- Live News & Catalyst NLP -->
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:var(--space-md);margin-bottom:var(--space-md)">
          <div>
            <div class="card-title" style="margin:0">📰 Intelijen Berita Pasar, Katalis & Sentimen NLP Real-Time</div>
            <div style="font-size:0.74rem;color:var(--text-muted);margin-top:4px">
              Sumber: CNBC Indonesia Market • CoinTelegraph • CoinDesk • Yahoo Finance (${n?.totalArticles || 0} artikel dianalisis)
            </div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${[
              ['all', '🌐 Semua Pasar'],
              ['idx', '🇮🇩 Saham IDX'],
              ['crypto', '🪙 Crypto & Global'],
              ['asset', `🎯 Khusus ${displaySymbolCode(selectedSymbol)}`],
            ].map(([k, label]) => `
              <button class="chart-range-btn ${activeNewsCat === k ? 'active' : ''}" data-news-cat="${k}" style="font-size:0.72rem">
                ${label}
              </button>
            `).join('')}
          </div>
        </div>

        <!-- News Sentiment Pulse -->
        <div style="padding:var(--space-md);background:rgba(17,24,39,0.65);border:1px solid var(--border-subtle);border-radius:var(--radius-sm);margin-bottom:var(--space-lg)">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px">
            <span style="font-size:0.78rem;font-weight:700">
              Sentimen Berita Agregat:
              <span class="${pulse.score >= 58 ? 'positive' : pulse.score <= 42 ? 'negative' : ''}">${escapeHtml(pulse.label)} (${pulse.score}/100)</span>
            </span>
            <span style="font-size:0.72rem;font-family:var(--font-mono)">
              <span class="positive">🟢 Bullish: ${pulse.bullishCount}</span> &nbsp;|&nbsp;
              <span style="color:var(--text-secondary)">⚪ Netral: ${pulse.neutralCount}</span> &nbsp;|&nbsp;
              <span class="negative">🔴 Bearish: ${pulse.bearishCount}</span>
            </span>
          </div>
          <div style="width:100%;height:8px;background:rgba(239,68,68,0.35);border-radius:4px;overflow:hidden">
            <div style="width:${pulse.score}%;height:100%;background:linear-gradient(90deg,var(--accent-blue),var(--green))"></div>
          </div>
        </div>

        ${!n?.articles?.length ? `
          <div class="empty-state" style="padding:var(--space-xl)">Memuat berita dan katalis terbaru...</div>
        ` : `
          <div class="news-grid">
            ${n.articles.map(art => {
              const sBadge = art.sentiment === 'BULLISH' ? 'signal-buy' : art.sentiment === 'BEARISH' ? 'signal-sell' : 'signal-neutral';
              return `
                <a class="news-card" href="${escapeHtml(art.link || '#')}" target="_blank" rel="noopener noreferrer">
                  <div>
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:8px">
                      <span style="font-size:0.68rem;color:var(--accent-cyan);font-weight:600">${escapeHtml(art.source)}</span>
                      <span class="signal-badge ${sBadge}" style="font-size:0.58rem;padding:2px 6px">${art.sentiment}</span>
                    </div>
                    <div style="font-size:0.86rem;font-weight:700;line-height:1.4;margin-bottom:6px;color:var(--text-primary)">
                      ${escapeHtml(art.title)}
                    </div>
                    ${art.summary ? `
                      <div style="font-size:0.74rem;color:var(--text-secondary);line-height:1.45;margin-bottom:10px">
                        ${escapeHtml(art.summary)}
                      </div>
                    ` : ''}
                  </div>
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;margin-top:6px;padding-top:8px;border-top:1px solid rgba(55,65,81,0.35)">
                    <div style="display:flex;gap:4px;flex-wrap:wrap">
                      ${(art.catalysts || []).map(c => `<span class="meta-tag purple" style="font-size:0.6rem">${escapeHtml(c)}</span>`).join('')}
                    </div>
                    <span style="font-size:0.64rem;color:var(--text-muted)">${escapeHtml((art.published || '').slice(0, 22))}</span>
                  </div>
                </a>
              `;
            }).join('')}
          </div>
        `}
      </div>
    </div>
  `;

  container.querySelectorAll('[data-news-cat]').forEach(btn => {
    btn.addEventListener('click', () => {
      if (handlers?.onFilterNews) handlers.onFilterNews(btn.dataset.newsCat);
    });
  });

  container.querySelectorAll('[data-rrg-sym]').forEach(row => {
    row.addEventListener('click', () => {
      if (handlers?.onSelectSymbol) handlers.onSelectSymbol(row.dataset.rrgSym);
    });
  });
}

export function renderMethodologyTab(container, methodologies) {
  const list = methodologies || [];
  container.innerHTML = `
    <div class="animate-in">
      <div class="card" style="margin-bottom:var(--space-lg)">
        <div class="card-title">📚 Dokumentasi Rumus Kuantitatif, Mikrostruktur & Sumber Akademis</div>
        <div style="font-size:0.82rem;color:var(--text-secondary);line-height:1.6">
          Seluruh sinyal pada <strong>NexusQuant Pro</strong> menggabungkan tiga pilar riset institusional:
          <strong>(1) Ekonometrika & Risiko Ekor (Tail-Risk)</strong>,
          <strong>(2) Mikrostruktur Orderflow, Likuiditas & Wyckoff VSA (Pergerakan Uang)</strong>, serta
          <strong>(3) Konteks Makro Lintas-Aset, Derivatif & Katalis Informasi Real-Time</strong>.
          Harga pada pasar saham Indonesia (IDX) dibulatkan otomatis mengikuti aturan resmi <strong>Fraksi Harga BEI (SK Kep-00023/BEI/04-2016)</strong>,
          sedangkan Crypto & Stablecoin menggunakan presisi desimal dinamis hingga basis poin (bps).
        </div>
      </div>

      <div class="grid-2">
        ${list.map(m => `
          <div class="card">
            <div style="font-size:0.92rem;font-weight:700;color:var(--text-primary)">${escapeHtml(m.name)}</div>
            <div style="font-size:0.7rem;color:var(--accent-purple);font-weight:600;margin-top:2px">📖 Sumber: ${escapeHtml(m.source)}</div>
            <div class="formula-box">${escapeHtml(m.formula)}</div>
            <div style="font-size:0.78rem;color:var(--text-secondary);line-height:1.5">${escapeHtml(m.interpretation)}</div>
          </div>
        `).join('')}
      </div>
    </div>
  `;
}
