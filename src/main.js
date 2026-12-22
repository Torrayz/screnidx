// ============================================================
//  main.js — NexusQuant Pro Multi-Market Research Application (v4.0)
//  IDX Equities • Top-Tier Crypto • Stablecoins • Capital Flow & Macro
// ============================================================
import './style.css';
import {
  createChart,
  ColorType,
  CrosshairMode,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
} from 'lightweight-charts';
import {
  IDX_STOCKS,
  CRYPTO_ASSETS,
  STABLECOIN_ASSETS,
  ALL_ASSETS,
  LIVE_USD_IDR,
  loadUniverses,
  getAssetsByMarket,
  getSectorsByMarket,
  getAssetMeta,
  displaySymbolCode,
  fetchChartData,
  fetchQuote,
  fetchMultipleQuotes,
  fetchAnalysis,
  fetchServerScreener,
  fetchStablecoinOverview,
  fetchMacroOverview,
  fetchMarketNews,
  fetchMethodology,
  clearClientCache,
  formatAssetPrice,
  formatAssetDelta,
  formatMoneyCompact,
  formatVolume,
  searchStocks,
  fetchPaperPortfolios,
  fetchPaperPortfolio,
  fetchPaperTrades,
  fetchPaperOrders,
  cancelPaperOrder,
  createPaperPortfolio,
  submitPaperOrder,
  fetchResearchDesk,
  fetchAuthStatus,
  setupAccount,
  loginAccount,
  logoutAccount,
  isTauriRuntime,
  getApiBaseUrl,
  setApiBaseUrl,
} from './api.js';
import { calculateAllIndicators, getTechnicalSummary } from './indicators.js';
import { getBandarmologySummary } from './bandarmology.js';
import { screenStock, filterStocks, sortByPerspective } from './screening.js';
import { analyzeEOD } from './eod.js';
import {
  renderQuantScorecard,
  renderDerivativesCard,
  renderStablecoinTab,
  renderMacroNewsTab,
  renderMethodologyTab,
} from './panels.js';

// ── Application State ────────────────────────────────────────

const DEFAULT_SYMBOL_BY_MARKET = {
  idx: 'BBCA.JK',
  crypto: 'BTC-USD',
  stablecoin: 'USDC-USD',
};

let state = {
  activeMarket: 'idx',          // 'idx' | 'crypto' | 'stablecoin'
  selectedSymbol: 'BBCA.JK',
  chartRange: '6mo',
  showPriceLines: true,
  chartData: null,
  quote: null,
  analysis: null,               // Full Python v4 institutional analysis payload
  indicators: null,
  techSummary: null,
  bandar: null,
  entryPoint: null,
  eodData: null,
  screenedStocks: [],
  screenerMarket: 'idx',
  screenerPerspective: 'all',
  stablecoinOverview: null,
  stablecoinUpdatedAt: 0,
  macroOverview: null,
  macroUpdatedAt: 0,
  newsData: null,
  newsUpdatedAt: 0,
  activeNewsCategory: 'all',
  methodologies: null,
  customCapital: null,          // Optional user override in Position Sizing calculator
  customRiskPct: 1.0,
  chart: null,
  candleSeries: null,
  volumeSeries: null,
  chartResizeObserver: null,
  refreshInterval: null,
  macroRefreshInterval: null,
  activeTab: 'technical',
  activePage: 'market',
  paperPortfolio: null,
  paperPortfolios: [],
};

function updateSyncBadge() {
  const badge = document.getElementById('status-badge');
  if (!badge) return;
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, '0');
  const mm = String(now.getMinutes()).padStart(2, '0');
  const ss = String(now.getSeconds()).padStart(2, '0');
  badge.textContent = `LIVE • ${hh}:${mm}:${ss}`;
  badge.title = `Tersinkronisasi otomatis pada ${hh}:${mm}:${ss} (Aset/Watchlist tiap 45d • Makro/Rotasi/Berita tiap 3m)`;
}

function domKey(sym) {
  return String(sym || '').replace(/[^a-zA-Z0-9_-]/g, '_');
}

function currentAssetCurrency() {
  return state.analysis?.meta?.currency || state.chartData?.currency || getAssetMeta(state.selectedSymbol).currency || 'IDR';
}

function currentAssetMarket() {
  return state.analysis?.meta?.market || state.chartData?.market || getAssetMeta(state.selectedSymbol).market || 'idx';
}

function fmtPrice(val) {
  return formatAssetPrice(val, currentAssetCurrency(), currentAssetMarket());
}

// ── Initialize ───────────────────────────────────────────────

async function init() {
  const auth = await fetchAuthStatus();
  if (!auth.authenticated) {
    renderAuthGate(auth);
    return;
  }
  renderLayout();
  bindEvents();

  await loadUniverses();
  populateSectorDropdown(state.screenerMarket);
  renderWatchlist();

  const restorePage = () => {
    const [page, symbol] = location.hash.slice(1).split('/');
    if (page === 'market' && /^[A-Z0-9.^=-]{2,30}$/.test(symbol || '')) state.selectedSymbol = symbol;
    switchWorkspace(['market','discover','wallet','trading','flow','research'].includes(page) ? page : 'overview', false);
  };
  restorePage();
  window.addEventListener('popstate', () => { restorePage(); if (state.activePage === 'market') loadStockData(state.selectedSymbol); });

  // Load primary asset + macro ribbon in parallel
  syncMacroAndGlobal(true);

  try {
    await loadStockData(state.selectedSymbol);
  } catch (e) {
    console.error('Init load error:', e);
  }

  const loader = document.getElementById('loading-overlay');
  if (loader) {
    loader.classList.add('fade-out');
    setTimeout(() => loader.remove(), 450);
  }

  setTimeout(() => {
    if (state.chartData?.data) updateChart(state.chartData.data);
  }, 500);

  // Fast 45s loop: active chart/orderflow/derivatives + watchlist prices
  state.refreshInterval = setInterval(() => {
    loadStockData(state.selectedSymbol, true);
    const wlSyms = getAssetsByMarket(state.activeMarket).slice(0, 18).map(s => s.symbol);
    loadWatchlistPrices(wlSyms);
  }, 45_000);

  // 3-min loop: global macro benchmarks, IDX sector RRG rotation, stablecoins & news
  state.macroRefreshInterval = setInterval(() => {
    syncMacroAndGlobal(false);
  }, 180_000);
}

function renderAuthGate(auth) {
  const setup = Boolean(auth?.setupRequired);
  const tauri = isTauriRuntime();
  const serverValue = String(getApiBaseUrl()).replace(/"/g, '&quot;');
  const serverField = tauri
    ? `<label>Server API<input id="auth-server" type="url" value="${serverValue}" placeholder="https://domain-kamu/api" autocapitalize="off" autocomplete="off" spellcheck="false"></label>`
    : '';
  const statusNote = auth?.error
    ? `<div class="auth-error">${String(auth.error).replace(/</g, '&lt;')}${tauri ? ' — periksa Server API.' : ''}</div>`
    : '';
  document.querySelector('#app').innerHTML = `<main class="auth-shell"><section class="auth-card">
    <div class="header-logo auth-logo">NQ</div><div class="auth-kicker">PRIVATE MARKET WORKSPACE</div>
    <h1>${setup ? 'Buat akun pribadi' : 'Selamat datang kembali'}</h1>
    <p>${setup ? 'Akun lokal mengunci dashboard dan wallet virtual Anda.' : 'Login untuk membuka workspace riset pribadi.'}</p>
    ${statusNote}
    <form id="auth-form"><label>Username<input id="auth-user" autocomplete="username" required minlength="3"></label><label>Password<input id="auth-pass" type="password" autocomplete="current-password" required minlength="10"></label>${serverField}<button class="btn btn-primary" type="submit">${setup ? 'Buat akun & masuk' : 'Masuk ke dashboard'}</button><div id="auth-error" class="auth-error"></div></form>
    <small>${tauri ? 'Aplikasi Android terhubung ke backend Python FastAPI. Ubah Server API bila alamat server berubah.' : 'Password disimpan sebagai hash scrypt di SQLite lokal. Jangan bagikan link tunnel publik tanpa menambahkan HTTPS/auth proxy.'}</small>
  </section></main>`;
  document.getElementById('auth-form').addEventListener('submit', async (e) => {
    e.preventDefault(); const error = document.getElementById('auth-error');
    try {
      if (tauri) {
        const serverInput = document.getElementById('auth-server');
        const base = setApiBaseUrl(serverInput.value);
        serverInput.value = base;
      }
      const u=document.getElementById('auth-user').value, p=document.getElementById('auth-pass').value;
      setup ? await setupAccount(u,p) : await loginAccount(u,p);
      location.reload();
    }
    catch (err) { error.textContent = err.message; }
  });
}

async function syncMacroAndGlobal(forceInitial = false) {
  const jobs = [
    fetchMacroOverview().then(mac => {
      if (mac) {
        state.macroOverview = mac;
        state.macroUpdatedAt = Date.now();
        renderMacroRibbon();
      }
    }),
  ];

  if (!forceInitial && (state.stablecoinOverview || state.activeTab === 'stablecoins')) {
    jobs.push(
      fetchStablecoinOverview().then(st => {
        if (st) {
          state.stablecoinOverview = st;
          state.stablecoinUpdatedAt = Date.now();
        }
      })
    );
  }

  if (!forceInitial && (state.newsData || state.activeTab === 'macro')) {
    const symParam = state.activeNewsCategory === 'asset' ? state.selectedSymbol : '';
    const apiCat = state.activeNewsCategory === 'asset' ? currentAssetMarket() : state.activeNewsCategory;
    jobs.push(
      fetchMarketNews(apiCat, symParam).then(nws => {
        if (nws) {
          state.newsData = nws;
          state.newsUpdatedAt = Date.now();
        }
      })
    );
  }

  await Promise.allSettled(jobs);
  updateSyncBadge();

  if (state.activeTab === 'macro') renderTabContent('macro');
  if (state.activeTab === 'stablecoins') renderTabContent('stablecoins');
}

// ── Main Layout ──────────────────────────────────────────────

function renderLayout() {
  document.querySelector('#app').innerHTML = `
    <div id="loading-overlay" class="loading-overlay">
      <div class="loading-spinner"></div>
      <div class="loading-text">NexusQuant Pro v4.0</div>
      <div class="loading-subtext">Menghubungkan IDX • Global Crypto • Stablecoin Liquidity • Macro Engine...</div>
    </div>

    <header class="header">
      <div class="header-brand">
        <div class="header-logo">NQ</div>
        <div>
          <div class="header-title">NexusQuant Pro</div>
          <div class="header-subtitle">IDX Saham • Top Crypto • Stablecoin Flow • Macro & News</div>
        </div>
      </div>

       <div class="header-controls">
        <div class="search-container">
          <span class="search-icon">🔍</span>
          <input type="text" class="search-input" id="search-input" placeholder="Cari saham, crypto, stablecoin (BBCA, BTC, USDC...)" autocomplete="off">
          <div class="search-dropdown" id="search-dropdown"></div>
        </div>
        <div class="status-badge status-live" id="status-badge">LIVE v4</div>
        <button class="btn" id="btn-refresh" title="Muat Ulang Data">
          <span class="icon">🔄</span> Refresh
        </button>
        <button class="btn btn-account" id="btn-logout" title="Keluar dari akun">Keluar</button>
      </div>
    </header>

    <!-- Global Cross-Asset Macro Ribbon -->
    <div class="macro-ribbon" id="macro-ribbon">
      <span style="color:var(--text-muted)">🌍 Memuat indikator makro lintas-pasar (IHSG, USD/IDR, DXY, US10Y, VIX, Gold, BTC)...</span>
    </div>

    <nav class="workspace-nav" aria-label="Workspace navigation">
      <button class="workspace-btn" data-page="overview"><span>⌂</span><b>Overview</b><small>Ringkasan akun</small></button>
      <button class="workspace-btn" data-page="discover"><span>◈</span><b>Pasar</b><small>Watchlist & screener</small></button>
      <button class="workspace-btn" data-page="market"><span>⌁</span><b>Detail aset</b><small>Chart & analisis</small></button>
      <button class="workspace-btn" data-page="wallet"><span>▣</span><b>Dompet</b><small>Equity & posisi</small></button>
      <button class="workspace-btn" data-page="trading"><span>⌁</span><b>Virtual Trading</b><small>Order terminal</small></button>
      <button class="workspace-btn" data-page="flow"><span>≋</span><b>Money Flow</b><small>Capital & orderflow</small></button>
      <button class="workspace-btn" data-page="research"><span>✦</span><b>Research Desk</b><small>Multi-agent brief</small></button>
    </nav>

    <div class="main-layout">
      <!-- Sidebar -->
      <aside class="sidebar" id="sidebar">
        <div class="market-context-switcher">
          <div class="sidebar-title">🌐 Pilih pasar</div>
          <div class="market-switcher" id="market-switcher">
            <button class="market-pill active" data-market="idx">🇮🇩 Saham IDX</button>
            <button class="market-pill" data-market="crypto">🪙 Top Crypto</button>
            <button class="market-pill" data-market="stablecoin">💵 Stablecoin & Peg</button>
          </div>
          <small class="market-context-hint">Filter dan watchlist di bawah mengikuti pasar yang dipilih.</small>
        </div>
        <div class="sidebar-section">
          <div class="sidebar-title" id="watchlist-title">📋 Watchlist — Saham IDX</div>
          <div id="watchlist"></div>
        </div>

        <div class="sidebar-section">
          <div class="sidebar-title">🔍 Multi-Market Screener</div>
          <div class="filter-group">
            <label class="filter-label">Pasar Aset</label>
            <select class="filter-select" id="filter-market">
              <option value="idx">🇮🇩 Saham Indonesia (IDX)</option>
              <option value="crypto">🪙 Top-Tier Crypto</option>
              <option value="stablecoin">💵 Stablecoin & Safe Haven</option>
              <option value="all">🌐 Semua Pasar Sekaligus</option>
            </select>
          </div>
          <div class="filter-group">
            <label class="filter-label">Perspektif Kuantitatif</label>
            <select class="filter-select" id="filter-perspective">
              <option value="all">📊 Semua Perspektif</option>
              <option value="momentum">📈 Momentum & Hurst Trend</option>
              <option value="reversal">↩️ Mean-Reversion / Oversold</option>
              <option value="breakout">🚀 Volume Breakout</option>
              <option value="bandarmology">🏦 Smart Money & Orderflow</option>
              <option value="value">💎 Statistical Value</option>
            </select>
          </div>
          <div class="filter-group">
            <label class="filter-label">Sinyal Ensemble</label>
            <select class="filter-select" id="filter-signal">
              <option value="">Semua Sinyal</option>
              <option value="BUY">Buy / Strong Buy</option>
              <option value="SELL">Sell / Strong Sell</option>
              <option value="NEUTRAL">Netral</option>
            </select>
          </div>
          <div class="filter-group">
            <label class="filter-label">Sektor / Kategori</label>
            <select class="filter-select" id="filter-sector">
              <option value="">Semua Sektor</option>
            </select>
          </div>
          <div class="filter-group">
            <label class="filter-label">Wilder RSI Maksimal</label>
            <input type="number" class="filter-input" id="filter-rsi" placeholder="Misal: 40" min="0" max="100">
          </div>
          <div class="filter-group">
            <label class="filter-label">Siklus Arus Uang (Wyckoff)</label>
            <select class="filter-select" id="filter-bandar">
              <option value="">Semua Fase</option>
              <option value="ACCUMULATION">Akumulasi / Markup</option>
              <option value="DISTRIBUTION">Distribusi / Markdown</option>
            </select>
          </div>
          <div class="filter-group">
            <label class="filter-label" style="display:flex;align-items:center;gap:6px;cursor:pointer">
              <input type="checkbox" id="filter-entry-only"> Hanya Sinyal Layak Entry
            </label>
          </div>
          <button class="btn btn-primary" id="btn-screen" style="width:100%;justify-content:center;margin-top:var(--space-md)">
            🔍 Jalankan Screener
          </button>
        </div>
      </aside>
      <section id="discover-results" aria-label="Hasil screener" hidden></section>

      <!-- Content -->
      <main class="content" id="content">
        <!-- Asset Header -->
        <div class="stock-header animate-in" id="stock-header">
          <div class="stock-info">
            <h1 id="stock-symbol">—</h1>
            <div class="stock-name" id="stock-name">Memuat instrumen...</div>
            <div class="meta-badges" id="stock-meta-badges"></div>
          </div>
          <div class="stock-price-main">
            <div class="stock-price-value" id="stock-price">—</div>
            <div class="stock-price-change" id="stock-change">—</div>
            <div id="stock-subprice" style="font-size:0.74rem;color:var(--text-muted);font-family:var(--font-mono);margin-top:4px"></div>
          </div>
        </div>

        <p id="asset-context" class="asset-context"></p>

        <!-- Interactive Candlestick + VWAP/BB/POC Chart -->
        <div class="card animate-in delay-1">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:var(--space-sm)">
            <div class="card-title" style="margin:0">
              📊 Chart Harga & Struktur Institusi
              <span style="font-size:0.68rem;font-weight:400;text-transform:none;color:var(--text-muted)">
                (SMA20 Biru • SMA50 Kuning • VWAP20 Cyan • BB Ungu • Garis POC/Entry/SL)
              </span>
            </div>
            <div class="chart-controls" id="chart-controls" style="margin:0">
              <button class="chart-range-btn" data-range="1mo">1B</button>
              <button class="chart-range-btn" data-range="3mo">3B</button>
              <button class="chart-range-btn active" data-range="6mo">6B</button>
              <button class="chart-range-btn" data-range="1y">1T</button>
              <button class="chart-range-btn" data-range="2y">2T</button>
              <button class="chart-range-btn ${state.showPriceLines ? 'active' : ''}" id="btn-toggle-lines" title="Tampilkan Garis POC, Entry & Stop Loss">🎯 Level</button>
            </div>
          </div>
          <div class="chart-container" id="chart-container" style="height:410px"></div>
        </div>

        <!-- Multi-Dimensional Research Tabs -->
        <div class="tabs" id="main-tabs">
          <button class="tab-btn active" data-tab="technical">Teknikal</button>
          <button class="tab-btn" data-tab="entry">Entry & Risiko</button>
          <button class="tab-btn" data-tab="flow">Money Flow</button>
          <button class="tab-btn" data-tab="stablecoins">💵 Likuiditas Stablecoin</button>
          <button class="tab-btn" data-tab="macro">🌍 Makro, Rotasi & Berita</button>
          <button class="tab-btn" data-tab="eod">🔮 Multi-Faktor Forecast</button>
          <button class="tab-btn" data-tab="methodology">📚 Rumus & Metodologi</button>
        </div>

        <div id="tab-content"></div>
      </main>
    </div>
    <section id="workspace-page" class="workspace-page" hidden></section>
    <nav class="mobile-bottom-nav" aria-label="Navigasi utama">
      <button data-page="overview"><span>⌂</span><small>Home</small></button>
      <button data-page="discover"><span>◈</span><small>Pasar</small></button>
      <button data-page="wallet"><span>▣</span><small>Portfolio</small></button>
      <button data-page="trading"><span>⌁</span><small>Trade</small></button>
      <button data-page="research"><span>✦</span><small>Riset</small></button>
    </nav>
  `;
}

// ── Macro Ribbon ─────────────────────────────────────────────

function renderMacroRibbon() {
  const el = document.getElementById('macro-ribbon');
  if (!el || !state.macroOverview) return;
  const m = state.macroOverview;
  const riskColor = m.macroRiskScore >= 62 ? 'var(--green)' : m.macroRiskScore <= 38 ? 'var(--red)' : 'var(--yellow)';

  const chips = (m.benchmarks || []).map(b => {
    const cls = b.change1dPct >= 0 ? 'positive' : 'negative';
    const valStr = b.unit === 'IDR'
      ? `Rp${Math.round(b.price).toLocaleString('id-ID')}`
      : b.unit === 'USD'
        ? `$${b.price.toLocaleString('en-US')}`
        : `${b.price.toLocaleString('en-US')}${b.unit === '%' ? '%' : ''}`;
    return `
      <span class="macro-chip">
        <span class="macro-chip-label">${b.label}</span>
        <span>${valStr}</span>
        <span class="${cls}">${b.change1dPct >= 0 ? '+' : ''}${b.change1dPct}%</span>
      </span>
    `;
  }).join('');

  const fng = m.cryptoFearGreed ? `
    <span class="macro-chip">
      <span class="macro-chip-label">Fear&Greed</span>
      <span style="color:var(--accent-cyan)">${m.cryptoFearGreed.value} (${m.cryptoFearGreed.classification})</span>
    </span>
  ` : '';

  el.innerHTML = `
    <span class="macro-chip" style="border-color:${riskColor}66;cursor:pointer" id="macro-regime-jump" title="Klik untuk buka tab Makro, Rotasi & Berita">
      <strong style="color:${riskColor}">⚡ ${m.macroRegime} (${m.macroRiskScore}/100)</strong>
    </span>
    ${chips}
    ${fng}
  `;

  document.getElementById('macro-regime-jump')?.addEventListener('click', () => {
    switchTab('macro');
  });
}

// ── Watchlist & Market Switching ─────────────────────────────

function populateSectorDropdown(market = 'idx') {
  const sel = document.getElementById('filter-sector');
  if (!sel) return;
  const sectors = getSectorsByMarket(market);
  sel.innerHTML = `<option value="">Semua Sektor (${sectors.length})</option>` +
    sectors.map(s => `<option value="${s}">${s}</option>`).join('');
}

function renderWatchlist() {
  const container = document.getElementById('watchlist');
  const titleEl = document.getElementById('watchlist-title');
  if (!container) return;

  const titles = {
    idx: '📋 Watchlist — Saham IDX',
    crypto: '📋 Watchlist — Top Crypto',
    stablecoin: '📋 Watchlist — Stablecoin & Peg',
  };
  if (titleEl) titleEl.textContent = titles[state.activeMarket] || '📋 Watchlist';

  const list = getAssetsByMarket(state.activeMarket).slice(0, 18);
  container.innerHTML = list.map(s => {
    const dk = domKey(s.symbol);
    return `
      <div class="watchlist-item ${s.symbol === state.selectedSymbol ? 'active' : ''}" data-symbol="${s.symbol}">
        <div>
          <div class="watchlist-symbol">${displaySymbolCode(s.symbol)}</div>
          <div style="font-size:0.64rem;color:var(--text-muted);max-width:135px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${s.sector}</div>
        </div>
        <div style="text-align:right">
          <div class="watchlist-price" id="wp-${dk}">—</div>
          <div class="watchlist-change" id="wc-${dk}">—</div>
        </div>
      </div>
    `;
  }).join('');

  loadWatchlistPrices(list.map(s => s.symbol));
}

async function loadWatchlistPrices(symbols) {
  const quotes = await fetchMultipleQuotes(symbols);
  quotes.forEach(q => {
    const dk = domKey(q.symbol);
    const priceEl = document.getElementById(`wp-${dk}`);
    const changeEl = document.getElementById(`wc-${dk}`);
    if (priceEl) priceEl.textContent = formatAssetPrice(q.price, q.currency, q.market);
    if (changeEl) {
      if (q.market === 'stablecoin' && q.pegDeviationBps !== null && q.pegDeviationBps !== undefined) {
        const bps = Number(q.pegDeviationBps);
        changeEl.textContent = `${bps >= 0 ? '+' : ''}${bps.toFixed(1)} bps`;
        changeEl.className = `watchlist-change ${Math.abs(bps) < 15 ? 'positive' : 'negative'}`;
      } else {
        changeEl.textContent = `${q.changePercent >= 0 ? '+' : ''}${q.changePercent.toFixed(2)}%`;
        changeEl.className = `watchlist-change ${q.changePercent >= 0 ? 'positive' : 'negative'}`;
      }
    }
  });
}

function setActiveMarket(market, autoLoadSymbol = true) {
  state.activeMarket = market;
  document.querySelectorAll('#market-switcher .market-pill').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.market === market);
  });

  const filterMarketEl = document.getElementById('filter-market');
  if (filterMarketEl) {
    filterMarketEl.value = market;
    state.screenerMarket = market;
    populateSectorDropdown(market);
  }

  renderWatchlist();

  if (autoLoadSymbol) {
    const currentMeta = getAssetMeta(state.selectedSymbol);
    if (currentMeta.market !== market) {
      const targetSym = DEFAULT_SYMBOL_BY_MARKET[market] || getAssetsByMarket(market)[0]?.symbol;
      if (targetSym) loadStockData(targetSym);
    }
  }
}

// ── Load Instrument Data & Full Analysis ─────────────────────

async function loadStockData(symbol, silent = false) {
  if (!symbol) return;
  state.selectedSymbol = symbol;
  state.customCapital = null; // reset sizing default when switching asset currency

  const metaGuess = getAssetMeta(symbol);
  if (['idx', 'crypto', 'stablecoin'].includes(metaGuess.market) && metaGuess.market !== state.activeMarket) {
    setActiveMarket(metaGuess.market, false);
  }

  const analysisPeriod = ['1mo', '3mo'].includes(state.chartRange) ? '6mo' : state.chartRange;

  const [chartResult, quote, pyAnalysis] = await Promise.all([
    fetchChartData(symbol, state.chartRange),
    fetchQuote(symbol),
    fetchAnalysis(symbol, analysisPeriod),
  ]);

  if (symbol !== state.selectedSymbol || !chartResult || !chartResult.data?.length) return;

  state.chartData = chartResult;
  state.quote = quote;
  state.analysis = pyAnalysis;

  if (quote && quote.price) {
    chartResult.regularMarketPrice = quote.price;
    chartResult.previousClose = quote.previousClose || chartResult.previousClose;
  }

  if (pyAnalysis) {
    state.indicators = {
      sma: {
        sma5: pyAnalysis.indicators.sma5 || [],
        sma10: pyAnalysis.indicators.sma10 || [],
        sma20: pyAnalysis.indicators.sma20 || [],
        sma50: pyAnalysis.indicators.sma50 || [],
        sma200: pyAnalysis.indicators.sma200 || [],
      },
      ema: {
        ema12: pyAnalysis.indicators.ema12 || [],
        ema26: pyAnalysis.indicators.ema26 || [],
        ema50: pyAnalysis.indicators.ema50 || [],
      },
      rsi: pyAnalysis.indicators.rsi || [],
      macd: {
        macd: pyAnalysis.indicators.macd || [],
        signal: pyAnalysis.indicators.macd_signal || [],
        histogram: pyAnalysis.indicators.macd_histogram || [],
      },
      bb: {
        upper: pyAnalysis.indicators.bb_upper || [],
        middle: pyAnalysis.indicators.bb_middle || [],
        lower: pyAnalysis.indicators.bb_lower || [],
      },
      stoch: {
        k: pyAnalysis.indicators.stoch_k || [],
        d: pyAnalysis.indicators.stoch_d || [],
      },
      adx: {
        adx: pyAnalysis.indicators.adx || [],
        plusDI: pyAnalysis.indicators.adx_pos || [],
        minusDI: pyAnalysis.indicators.adx_neg || [],
      },
      mfi: pyAnalysis.indicators.mfi || [],
      cmf: pyAnalysis.indicators.cmf || [],
      obv: pyAnalysis.indicators.obv || [],
      vwap: pyAnalysis.indicators.vwap || [],
      vwap_z: pyAnalysis.indicators.vwap_z || [],
      atr: pyAnalysis.indicators.atr || [],
      cci: pyAnalysis.indicators.cci || [],
      williams_r: pyAnalysis.indicators.williams_r || [],
    };

    state.techSummary = pyAnalysis.techSummary;
    state.bandar = pyAnalysis.capitalFlow;

    const ep = pyAnalysis.entryPoint;
    state.entryPoint = {
      ...ep,
      pivots: {
        pp: ep.pivotPoint,
        r1: ep.r1,
        r2: ep.r2,
        r3: ep.r3,
        s1: ep.s1,
        s2: ep.s2,
        s3: ep.s3,
      },
    };

    state.eodData = {
      symbol: pyAnalysis.symbol,
      lastPrice: pyAnalysis.lastPrice,
      date: pyAnalysis.date,
      prediction: pyAnalysis.prediction,
      candlePatterns: pyAnalysis.candlePatterns || [],
      volumeProfile: pyAnalysis.volumeProfile,
      techSummary: pyAnalysis.techSummary,
    };
  } else {
    state.indicators = calculateAllIndicators(chartResult.data);
    state.techSummary = getTechnicalSummary(state.indicators, chartResult.data);
    state.bandar = getBandarmologySummary(chartResult.data);
    const screened = screenStock(chartResult);
    state.entryPoint = screened?.entryPoint;
    state.eodData = analyzeEOD(chartResult);
  }

  updateStockHeader();
  updateChart(chartResult.data);
  if (state.activePage === 'market') renderTabContent(state.activeTab);
  else if (state.activePage === 'flow') renderFlowPage(document.getElementById('workspace-page'));
  updateWatchlistActive(symbol);
  updateSyncBadge();
}

// ── Asset Header ─────────────────────────────────────────────

function updateStockHeader() {
  const q = state.quote;
  const meta = state.analysis?.meta || getAssetMeta(state.selectedSymbol);
  const quant = state.analysis?.quantMetrics;
  const currency = currentAssetCurrency();
  const market = currentAssetMarket();

  const sig = state.techSummary?.signal || '';
  const sigBadge = sig
    ? `<span class="signal-badge signal-${sig.toLowerCase().replace(/\s+/g, '-')}">${sig}</span>`
    : '';

  document.getElementById('stock-symbol').innerHTML = `
    ${displaySymbolCode(state.selectedSymbol)}
    ${sigBadge}
  `;

  document.getElementById('stock-name').textContent = meta.name || q?.name || state.selectedSymbol;

  const badges = [];
  const marketLabels = {
    idx: '🇮🇩 IDX • BEI (IDR)',
    crypto: '🪙 Global Crypto (Spot + Perp)',
    stablecoin: '💵 Stablecoin / Pegged Asset',
    macro: '🌍 Global Macro Index',
  };
  badges.push(`<span class="meta-tag cyan">${marketLabels[market] || market.toUpperCase()}</span>`);
  if (meta.sector) badges.push(`<span class="meta-tag">${meta.sector}</span>`);
  if (quant?.hurst !== undefined) {
    const hCls = quant.hurst > 0.55 ? 'green' : quant.hurst < 0.45 ? 'cyan' : '';
    badges.push(`<span class="meta-tag ${hCls}">Hurst ${quant.hurst.toFixed(2)} • ${quant.regime.replace('_', ' ')}</span>`);
  }
  if (quant?.liquidityTier) {
    badges.push(`<span class="meta-tag purple">${quant.liquidityTier}</span>`);
  }
  if (state.analysis?.capitalFlow?.wyckoffPhase) {
    badges.push(`<span class="meta-tag">Wyckoff: ${state.analysis.capitalFlow.wyckoffPhase}</span>`);
  }
  document.getElementById('stock-meta-badges').innerHTML = badges.join('');

  const lastData = state.chartData?.data || [];
  const fallbackClose = lastData.length ? lastData[lastData.length - 1].close : 0;
  const fallbackPrev = lastData.length > 1 ? lastData[lastData.length - 2].close : fallbackClose;

  const price = q?.price || state.analysis?.lastPrice || fallbackClose;
  const change = q ? q.change : (price - fallbackPrev);
  const changePct = q ? q.changePercent : (fallbackPrev ? ((price - fallbackPrev) / fallbackPrev) * 100 : 0);

  document.getElementById('stock-price').textContent = formatAssetPrice(price, currency, market);

  const isPositive = changePct >= 0;
  document.getElementById('stock-change').innerHTML = `
    <span class="${isPositive ? 'positive' : 'negative'}">
      ${isPositive ? '▲' : '▼'} ${formatAssetDelta(change, currency, market)} (${isPositive ? '+' : ''}${changePct.toFixed(market === 'stablecoin' ? 3 : 2)}%)
    </span>
  `;

  const subEl = document.getElementById('stock-subprice');
  if (subEl) {
    if (currency === 'USD') {
      const idrVal = price * (state.analysis?.usdIdrRate || LIVE_USD_IDR);
      const pegBps = state.analysis?.stablecoinPeg?.pegDeviationBps ?? q?.pegDeviationBps;
      const pegText = (pegBps !== null && pegBps !== undefined)
        ? ` • Deviasi Peg: ${pegBps >= 0 ? '+' : ''}${Number(pegBps).toFixed(1)} bps`
        : '';
      subEl.textContent = `≈ Rp${Math.round(idrVal).toLocaleString('id-ID')} (Kurs Rp${Math.round(state.analysis?.usdIdrRate || LIVE_USD_IDR).toLocaleString('id-ID')})${pegText}`;
    } else {
      subEl.textContent = `Fraksi Harga Resmi BEI • Benchmark Bebas Risiko BI-Rate 6.00%`;
    }
  }
  const context = document.getElementById('asset-context');
  const deviation = state.analysis?.stablecoinPeg?.pegDeviationBps ?? q?.pegDeviationBps;
  context.textContent = market === 'stablecoin'
    ? `Stabilitas peg · ${deviation == null ? 'Deviasi belum tersedia.' : `${Math.abs(deviation).toFixed(1)} basis poin ${deviation < 0 ? 'di bawah' : deviation > 0 ? 'di atas' : 'dari'} target.`} 100 basis poin = 1%.`
    : market === 'crypto' ? 'Kripto · Harga dalam USD. Buka Money Flow untuk melihat tekanan beli dan jual.' : 'Saham IDX · Harga per lembar dalam rupiah. Buka Entry & Risiko untuk melihat level harga dan ukuran posisi dalam lot.';
}

// ── Precision Interactive Chart ──────────────────────────────

function getChartPriceFormat(samplePrice, market, currency) {
  if (currency === 'IDR' || market === 'idx') {
    return { type: 'price', precision: 0, minMove: 1 };
  }
  if (market === 'stablecoin' && samplePrice < 10) {
    return { type: 'price', precision: 5, minMove: 0.00001 };
  }
  if (samplePrice >= 1000) return { type: 'price', precision: 2, minMove: 0.01 };
  if (samplePrice >= 10) return { type: 'price', precision: 3, minMove: 0.001 };
  if (samplePrice >= 0.5) return { type: 'price', precision: 4, minMove: 0.0001 };
  return { type: 'price', precision: 6, minMove: 0.000001 };
}

function updateChart(rawData) {
  const container = document.getElementById('chart-container');
  if (!container || !rawData?.length) return;

  if (container.clientWidth === 0) {
    setTimeout(() => updateChart(rawData), 200);
    return;
  }

  if (state.chartResizeObserver) {
    state.chartResizeObserver.disconnect();
    state.chartResizeObserver = null;
  }
  if (state.chart) {
    try { state.chart.remove(); } catch { /* ignore */ }
    state.chart = null;
  }
  container.innerHTML = '';

  const seen = new Set();
  const data = rawData.filter(d => {
    if (seen.has(d.date)) return false;
    seen.add(d.date);
    return true;
  }).sort((a, b) => a.date.localeCompare(b.date));

  const samplePrice = data[data.length - 1]?.close || 100;
  const pFormat = getChartPriceFormat(samplePrice, currentAssetMarket(), currentAssetCurrency());

  const chart = createChart(container, {
    width: container.clientWidth,
    height: container.clientHeight,
    layout: {
      background: { type: ColorType.Solid, color: 'transparent' },
      textColor: '#9ca3af',
      fontFamily: "'Inter', sans-serif",
    },
    grid: {
      vertLines: { color: 'rgba(55, 65, 81, 0.25)' },
      horzLines: { color: 'rgba(55, 65, 81, 0.25)' },
    },
    crosshair: { mode: CrosshairMode.Normal },
    rightPriceScale: { borderColor: 'rgba(55, 65, 81, 0.5)' },
    timeScale: { borderColor: 'rgba(55, 65, 81, 0.5)', timeVisible: false },
  });

  const candleSeries = chart.addSeries(CandlestickSeries, {
    upColor: '#10b981',
    downColor: '#ef4444',
    borderDownColor: '#ef4444',
    borderUpColor: '#10b981',
    wickDownColor: '#ef4444',
    wickUpColor: '#10b981',
    priceFormat: pFormat,
  });

  candleSeries.setData(data.map(d => ({
    time: d.date,
    open: d.open,
    high: d.high,
    low: d.low,
    close: d.close,
  })));

  const volumeSeries = chart.addSeries(HistogramSeries, {
    priceFormat: { type: 'volume' },
    priceScaleId: 'vol',
  });
  chart.priceScale('vol').applyOptions({
    scaleMargins: { top: 0.84, bottom: 0 },
  });
  volumeSeries.setData(data.map(d => ({
    time: d.date,
    value: d.volume,
    color: d.close >= d.open ? 'rgba(16, 185, 129, 0.28)' : 'rgba(239, 68, 68, 0.28)',
  })));

  // Overlays: SMA20, SMA50, Rolling Institutional VWAP, Bollinger Bands
  if (state.indicators) {
    const indLen = state.indicators.sma.sma20.length;
    const offset = Math.max(0, indLen - data.length);
    const mapInd = (arr) => (arr || [])
      .slice(offset)
      .map((v, i) => (v !== null && v !== undefined && i < data.length) ? { time: data[i].date, value: v } : null)
      .filter(Boolean);

    const overlays = [
      { arr: state.indicators.sma.sma20, color: '#3b82f6', width: 1, style: 0 },
      { arr: state.indicators.sma.sma50, color: '#f59e0b', width: 1, style: 0 },
      { arr: state.indicators.vwap, color: '#06b6d4', width: 2, style: 0 },
      { arr: state.indicators.bb.upper, color: 'rgba(139, 92, 246, 0.45)', width: 1, style: 2 },
      { arr: state.indicators.bb.lower, color: 'rgba(139, 92, 246, 0.45)', width: 1, style: 2 },
    ];

    for (const ov of overlays) {
      const pts = mapInd(ov.arr);
      if (pts.length) {
        const s = chart.addSeries(LineSeries, {
          color: ov.color,
          lineWidth: ov.width,
          lineStyle: ov.style,
          priceLineVisible: false,
          lastValueVisible: false,
          priceFormat: pFormat,
        });
        s.setData(pts);
      }
    }
  }

  // Institutional Horizontal Price Lines (POC, Entry, Stop Loss)
  if (state.showPriceLines && state.entryPoint) {
    const ep = state.entryPoint;
    if (ep.poc) {
      candleSeries.createPriceLine({
        price: ep.poc,
        color: '#06b6d4',
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: 'POC (Fair Value)',
      });
    }
    if (ep.entryPrice) {
      candleSeries.createPriceLine({
        price: ep.entryPrice,
        color: '#10b981',
        lineWidth: 1,
        lineStyle: 1,
        axisLabelVisible: true,
        title: 'Entry',
      });
    }
    if (ep.stopLoss && currentAssetMarket() !== 'stablecoin') {
      candleSeries.createPriceLine({
        price: ep.stopLoss,
        color: '#ef4444',
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: 'Chandelier SL',
      });
    }
  }

  const ro = new ResizeObserver(() => {
    if (container.clientWidth && container.clientHeight) chart.resize(container.clientWidth, container.clientHeight);
  });
  ro.observe(container);
  state.chartResizeObserver = ro;

  chart.timeScale().fitContent();
  state.chart = chart;
  state.candleSeries = candleSeries;
  state.volumeSeries = volumeSeries;
}

// ── Tab Router ───────────────────────────────────────────────

function switchTab(tab) {
  if (state.activePage !== 'market') switchWorkspace('market');
  document.querySelectorAll('.tab-btn').forEach(b => {
    b.classList.toggle('active', b.dataset.tab === tab);
  });
  renderTabContent(tab);
}

function switchWorkspace(page, push = true) {
  const hash = '#' + page + (page === 'market' ? '/' + state.selectedSymbol : '');
  if (push && location.hash !== hash) history.pushState(null, '', hash);
  document.body.dataset.page = page;
  window.scrollTo(0, 0);
  state.activePage = page;
  document.querySelectorAll('.workspace-btn').forEach(btn => btn.classList.toggle('active', btn.dataset.page === page));
  document.querySelectorAll('.mobile-bottom-nav button').forEach(btn => btn.classList.toggle('active', btn.dataset.page === page));
  const market = document.querySelector('.main-layout');
  const workspace = document.getElementById('workspace-page');
  if (!market || !workspace) return;
  const isMarket = page === 'market';
  market.hidden = !isMarket && page !== 'discover';
  workspace.hidden = !market.hidden;
  if (page === 'discover') return;
  if (isMarket) {
    renderTabContent(state.activeTab);
    return;
  }
  const outlet = document.createElement('div');
  workspace.replaceChildren(outlet);
  renderWorkspaceContent(page, outlet);
}

function renderWorkspaceContent(page, workspace) {
  workspace.innerHTML = '<div class="workspace-loading"><div class="loading-spinner"></div><span>Menyiapkan workspace...</span></div>';
  if (page === 'overview') renderOverviewPage(workspace);
  if (page === 'wallet') renderWalletPage(workspace);
  if (page === 'trading') renderTradingPage(workspace);
  if (page === 'flow') renderFlowPage(workspace);
  if (page === 'research') renderResearchPage(workspace);
}

async function renderOverviewPage(container) {
  container.innerHTML = `<div class="overview-shell animate-in">
    <div class="workspace-heading"><div><span class="eyebrow">PERSONAL MARKET HOME</span><h1>Overview</h1><p>Ringkasan pasar, watchlist, dan akses cepat ke workspace Anda.</p></div><button class="btn btn-primary" data-page="trading">＋ Buat order virtual</button></div>
    <div class="overview-grid">
      <section class="card overview-hero"><span class="eyebrow">MARKET PULSE</span><h2 id="overview-regime">Membaca kondisi pasar...</h2><p id="overview-regime-copy">Data makro dan watchlist sedang disinkronkan.</p><button class="btn" data-page="market">Buka Market Lab →</button></section>
      <section class="card overview-quick"><div class="card-title">Akses cepat</div><button class="quick-action" data-page="wallet"><b>▣ Portfolio</b><small>Lihat equity, posisi, dan riwayat</small></button><button class="quick-action" data-page="flow"><b>≋ Money Flow</b><small>Baca tekanan modal instrumen aktif</small></button><button class="quick-action" data-page="research"><b>✦ Research Desk</b><small>Ringkasan faktor dan risiko</small></button></section>
    </div>
    <div class="overview-section-title"><div><span class="eyebrow">PASAR</span><h2>Watchlist aktif</h2></div><button class="btn btn-small" data-page="discover">Lihat semua aset</button></div>
    <div class="card overview-watchlist" id="overview-watchlist"></div>
    <div class="overview-section-title"><div><span class="eyebrow">NEXT STEP</span><h2>Mulai dari instrumen aktif</h2></div></div>
    <div class="card overview-tip"><span>💡</span><div><b>Gunakan satu alur sederhana</b><p>Pilih aset di Market Lab → baca Overview → cek risiko → simulasikan order. Detail indikator tersedia di tab aset, bukan menumpuk di halaman awal.</p></div></div>
  </div>`;
  container.querySelectorAll('[data-page]').forEach(el => el.addEventListener('click', () => switchWorkspace(el.dataset.page)));
  const list = getAssetsByMarket(state.activeMarket).slice(0, 6).map(asset => asset.symbol);
  const target = container.querySelector('#overview-watchlist');
  if (!list.length) { target.innerHTML = '<div class="empty-state">Watchlist belum tersedia.</div>'; return; }
  target.innerHTML = list.map(sym => `<button class="overview-symbol" data-symbol="${sym}"><b>${displaySymbolCode(sym)}</b><small>Ketuk untuk membuka analisis</small></button>`).join('');
  target.querySelectorAll('[data-symbol]').forEach(el => el.addEventListener('click', () => { loadStockData(el.dataset.symbol); switchWorkspace('market'); }));
  const macro = state.macroOverview;
  if (macro) { container.querySelector('#overview-regime').textContent = `${macro.macroRegime} · Risiko ${macro.macroRiskScore}/100`; container.querySelector('#overview-regime-copy').textContent = 'Snapshot lintas pasar terbaru tersedia di Market Lab.'; }
}

async function renderTabContent(tab) {
  state.activeTab = tab;
  const container = document.getElementById('tab-content');
  if (!container) return;

  switch (tab) {
    case 'technical':
      renderTechnicalTab(container);
      break;
    case 'entry':
      renderEntryTab(container);
      break;
    case 'flow':
      renderCapitalFlowTab(container);
      break;
    case 'stablecoins':
      renderStablecoinTab(container, state.stablecoinOverview, (sym) => {
        loadStockData(sym);
        switchTab('technical');
      });
      if (!state.stablecoinOverview || (Date.now() - state.stablecoinUpdatedAt > 120_000)) {
        state.stablecoinOverview = await fetchStablecoinOverview();
        state.stablecoinUpdatedAt = Date.now();
        updateSyncBadge();
        if (state.activeTab === 'stablecoins') {
          renderStablecoinTab(container, state.stablecoinOverview, (sym) => {
            loadStockData(sym);
            switchTab('technical');
          });
        }
      }
      break;
    case 'macro':
      renderMacroNewsTab(container, state.macroOverview, state.newsData, state.activeNewsCategory, state.selectedSymbol, {
        onFilterNews: async (cat) => {
          state.activeNewsCategory = cat;
          const symParam = cat === 'asset' ? state.selectedSymbol : '';
          const apiCat = cat === 'asset' ? currentAssetMarket() : cat;
          state.newsData = await fetchMarketNews(apiCat, symParam);
          state.newsUpdatedAt = Date.now();
          updateSyncBadge();
          if (state.activeTab === 'macro') renderTabContent('macro');
        },
        onSelectSymbol: (sym) => {
          loadStockData(sym);
          switchTab('technical');
        },
      });
      {
        const macroStale = !state.macroOverview || (Date.now() - state.macroUpdatedAt > 120_000);
        const newsStale = !state.newsData || (Date.now() - state.newsUpdatedAt > 120_000);
        if (macroStale || newsStale) {
          const symParam = state.activeNewsCategory === 'asset' ? state.selectedSymbol : '';
          const apiCat = state.activeNewsCategory === 'asset' ? currentAssetMarket() : state.activeNewsCategory;
          const [mac, nws] = await Promise.all([
            macroStale ? fetchMacroOverview() : Promise.resolve(state.macroOverview),
            newsStale ? fetchMarketNews(apiCat, symParam) : Promise.resolve(state.newsData),
          ]);
          if (mac) { state.macroOverview = mac; state.macroUpdatedAt = Date.now(); }
          if (nws) { state.newsData = nws; state.newsUpdatedAt = Date.now(); }
          renderMacroRibbon();
          updateSyncBadge();
          if (state.activeTab === 'macro') renderTabContent('macro');
        }
      }
      break;
    case 'eod':
      renderEODTab(container);
      break;
    case 'screener':
      renderScreenerTab(container);
      break;
    case 'methodology':
      if (!state.methodologies) {
        container.innerHTML = '<div class="empty-state">Memuat katalog metodologi kuantitatif...</div>';
        const res = await fetchMethodology();
        state.methodologies = res?.methodologies || [];
      }
      renderMethodologyTab(container, state.methodologies);
      break;
  }
}

// ── Tab 1: Technical & Quantitative Scorecard ────────────────

function renderTechnicalTab(container) {
  if (!state.indicators || !state.chartData) {
    container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">📊</div>Memuat data indikator...</div>';
    return;
  }

  const data = state.chartData.data;
  const last = data.length - 1;
  const ind = state.indicators;
  const summary = state.techSummary;
  const indLast = ind.rsi.length - 1;
  const fmtInd = (v, d = 2) => (v === null || v === undefined || !Number.isFinite(v)) ? 'N/A' : (Math.abs(v) < 1 ? v.toFixed(4) : v.toFixed(d));

  container.innerHTML = `
    <div class="grid-2 animate-in">
      <div class="card">
        <div class="card-title" style="justify-content:space-between;flex-wrap:wrap">
          <span>📊 Ensemble Teknikal Adaptif-Regime</span>
          ${summary.regimeUsed ? `<span class="meta-tag cyan">${summary.regimeUsed}</span>` : ''}
        </div>
        <div style="text-align:center;margin-bottom:var(--space-lg)">
          <div class="signal-badge signal-${summary.signal.toLowerCase().replace(/\s+/g, '-')}" style="font-size:1rem;padding:var(--space-sm) var(--space-xl)">
            ${summary.signal} (Skor: ${summary.score >= 0 ? '+' : ''}${summary.score})
          </div>
          <div style="margin-top:var(--space-md)">
            <span class="positive" style="font-size:0.85rem">Bobot Beli: ${summary.buySignals}</span>
            &nbsp;|&nbsp;
            <span class="negative" style="font-size:0.85rem">Bobot Jual: ${summary.sellSignals}</span>
          </div>
          <div style="margin-top:var(--space-sm)">
            <div style="width:100%;height:8px;background:var(--red);border-radius:4px;overflow:hidden">
              <div style="width:${Math.max(2, Math.min(98, 50 + summary.score / 2))}%;height:100%;background:var(--green);transition:width 0.5s"></div>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.65rem;color:var(--text-muted);margin-top:2px">
              <span>Strong Sell</span><span>Netral</span><span>Strong Buy</span>
            </div>
          </div>
        </div>

        ${summary.details.map(d => `
          <div class="indicator-row">
            <span class="indicator-name">${d.name}</span>
            <span class="indicator-value ${d.signal === 'BUY' ? 'positive' : d.signal === 'SELL' ? 'negative' : ''}">${d.value}</span>
            <span class="signal-badge signal-${d.signal.toLowerCase()}" style="font-size:0.6rem">${d.desc}</span>
          </div>
        `).join('')}
      </div>

      <div class="card">
        <div class="card-title">📏 Nilai Osilator, Volatilitas & Moving Averages</div>
        <div class="indicator-row">
          <span class="indicator-name">Wilder RSI (14)</span>
          <span class="indicator-value ${getColorClass(ind.rsi[indLast], 30, 70)}">${ind.rsi[indLast]?.toFixed(1) ?? 'N/A'}</span>
        </div>
        <div class="indicator-row">
          <span class="indicator-name">MACD (12, 26, 9)</span>
          <span class="indicator-value ${(ind.macd.macd[indLast] ?? 0) >= 0 ? 'positive' : 'negative'}">${fmtInd(ind.macd.macd[indLast])}</span>
        </div>
        <div class="indicator-row">
          <span class="indicator-name">MACD Histogram</span>
          <span class="indicator-value ${(ind.macd.histogram[indLast] ?? 0) >= 0 ? 'positive' : 'negative'}">${fmtInd(ind.macd.histogram[indLast])}</span>
        </div>
        <div class="indicator-row">
          <span class="indicator-name">Wilder ADX (14)</span>
          <span class="indicator-value">${ind.adx.adx[indLast]?.toFixed(1) ?? 'N/A'}</span>
        </div>
        <div class="indicator-row">
          <span class="indicator-name">Stochastic %K / %D</span>
          <span class="indicator-value">${ind.stoch.k[indLast]?.toFixed(1) ?? 'N/A'} / ${ind.stoch.d[indLast]?.toFixed(1) ?? 'N/A'}</span>
        </div>
        <div class="indicator-row">
          <span class="indicator-name">Wilder ATR (14)</span>
          <span class="indicator-value" style="color:var(--accent-cyan)">${fmtPrice(ind.atr?.[indLast])}</span>
        </div>
        <div class="indicator-row">
          <span class="indicator-name">Rolling VWAP (20) & Z-Score</span>
          <span class="indicator-value">
            ${fmtPrice(ind.vwap?.[indLast])}
            <span style="font-size:0.74rem;color:var(--text-muted)">(${ind.vwap_z?.[indLast]?.toFixed(2) ?? '0.00'}σ)</span>
          </span>
        </div>

        <div style="margin-top:var(--space-md)">
          <div class="card-title">📐 Struktur Moving Averages</div>
          ${['sma5', 'sma10', 'sma20', 'sma50', 'sma200'].map(key => {
            const arr = ind.sma[key] || [];
            const val = arr[arr.length - 1];
            const price = data[last].close;
            return `
              <div class="indicator-row">
                <span class="indicator-name">${key.toUpperCase()}</span>
                <span class="indicator-value">${val ? fmtPrice(val) : 'N/A'}</span>
                <span class="signal-badge ${val && price > val ? 'signal-buy' : val ? 'signal-sell' : 'signal-neutral'}" style="font-size:0.6rem">
                  ${val && price > val ? 'Di Atas' : val ? 'Di Bawah' : 'N/A'}
                </span>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    </div>

    ${renderQuantScorecard(state.analysis?.quantMetrics, currentAssetCurrency())}
  `;
}

// ── Tab 2: Entry, Position Sizing & Steidlmayer Volume Profile ──

function renderEntryTab(container) {
  const ep = state.entryPoint;
  if (!ep) {
    container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">🎯</div>Memuat level entry & manajemen risiko...</div>';
    return;
  }

  const currency = currentAssetCurrency();
  const market = currentAssetMarket();
  const vpBins = state.analysis?.volumeProfile?.bins || [];

  const defaultCap = currency === 'IDR' ? 100_000_000 : 10_000;
  const cap = state.customCapital !== null ? state.customCapital : (ep.positionSizing?.sampleCapital || defaultCap);
  const riskPct = state.customRiskPct || 1.0;

  // Dynamic Position Sizing computation
  const maxRiskAmt = cap * (riskPct / 100);
  const unitRisk = Math.max(1e-8, Math.abs(ep.entryPrice - ep.stopLoss));
  const rawUnits = maxRiskAmt / unitRisk;
  const maxUnitsCap = (cap * 0.30) / Math.max(ep.entryPrice, 1e-8); // 30% max single-asset concentration guard
  const finalUnits = Math.min(rawUnits, maxUnitsCap);
  const lots = market === 'idx' ? Math.max(1, Math.floor(finalUnits / 100)) : null;
  const posVal = market === 'idx' ? lots * 100 * ep.entryPrice : finalUnits * ep.entryPrice;
  const weightPct = cap > 0 ? (posVal / cap * 100) : 0;

  const rec = ep.recommendation || 'WAIT';
  const recCls = (rec.includes('ENTRY') || rec.includes('ACCUMULATE') || rec.includes('HEALTHY'))
    ? 'signal-buy'
    : (rec.includes('AVOID') || rec.includes('DEPEG'))
      ? 'signal-sell'
      : 'signal-neutral';

  container.innerHTML = `
    <div class="grid-2 animate-in">
      <div class="card horizon-thesis-card" style="grid-column:1/-1">
        <div class="card-title">🧭 Tesis lintas horizon <span class="meta-tag cyan">Bukan prediksi pasti</span></div>
        <p class="text-muted thesis-note">Satu indikator tidak cukup. Setiap tesis memakai horizon berbeda; konflik antar tesis adalah sinyal untuk menurunkan ukuran posisi atau menunggu konfirmasi.</p>
        <div class="thesis-grid">${(state.analysis?.horizonTheses?.theses || []).map(t => `<article class="thesis-item"><div><b>${t.name}</b><span>${t.horizon}</span></div><strong>${t.score}</strong><em class="thesis-${t.status.toLowerCase().replaceAll(' ','-')}">${t.status}</em><small>${t.reasons.join(' · ')}</small><small>Invalidasi: ${t.invalidation ? fmtPrice(t.invalidation) : 'belum tersedia'} · Risk grade ${t.riskGrade}</small></article>`).join('')}</div>
        <div class="thesis-method-note">${state.analysis?.horizonTheses?.methodNote || ''}</div>
      </div>
      <!-- Institutional Entry & Net R:R -->
      <div class="card">
        <div class="card-title">🎯 Eksekusi Entry, Chandelier ATR Stop & Net R:R</div>
        <div style="text-align:center;margin-bottom:var(--space-lg)">
          <span class="signal-badge ${recCls}" style="font-size:1rem;padding:var(--space-sm) var(--space-xl)">
            ${rec}
          </span>
          <div style="font-size:0.78rem;color:var(--text-secondary);margin-top:var(--space-sm)">
            ${ep.entryReason}
          </div>
        </div>

        <div class="entry-price-row entry-buy">
          <div>
            <div class="entry-label">Zona Entry Institusi</div>
            <div class="entry-value positive">${fmtPrice(ep.entryPrice)}</div>
          </div>
          <div style="text-align:right">
            <div class="entry-label">Harga Pasar Saat Ini</div>
            <div class="entry-value">${fmtPrice(ep.currentPrice)}</div>
          </div>
        </div>

        <div class="entry-price-row entry-stop">
          <div>
            <div class="entry-label">Stop Loss (2x Wilder ATR / Struktur)</div>
            <div class="entry-value negative">${fmtPrice(ep.stopLoss)}</div>
          </div>
          <div style="text-align:right">
            <div class="entry-percent negative">-${ep.stopLossPercent}%</div>
          </div>
        </div>

        <div class="entry-price-row entry-target">
          <div>
            <div class="entry-label">Target 1 (VAH / Swing High)</div>
            <div class="entry-value" style="color:var(--accent-blue)">${fmtPrice(ep.target1)}</div>
          </div>
          <div style="text-align:right">
            <div class="entry-percent positive">+${ep.target1Percent}%</div>
          </div>
        </div>

        <div class="entry-price-row entry-target">
          <div>
            <div class="entry-label">Target 2 (Ekstensi R2 / 50D)</div>
            <div class="entry-value" style="color:var(--accent-purple)">${fmtPrice(ep.target2)}</div>
          </div>
          <div style="text-align:right">
            <div class="entry-percent positive">+${ep.target2Percent}%</div>
          </div>
        </div>

        <div class="grid-2" style="margin-top:var(--space-md);gap:var(--space-sm)">
          <div style="padding:var(--space-md);background:rgba(59,130,246,0.1);border-radius:var(--radius-sm);text-align:center">
            <div style="font-size:0.66rem;color:var(--text-muted);text-transform:uppercase">Gross Risk / Reward</div>
            <div style="font-size:1.45rem;font-weight:800;font-family:var(--font-mono);color:var(--text-primary)">1 : ${ep.riskReward}</div>
          </div>
          <div style="padding:var(--space-md);background:rgba(6,182,212,0.12);border:1px solid rgba(6,182,212,0.28);border-radius:var(--radius-sm);text-align:center">
            <div style="font-size:0.66rem;color:var(--accent-cyan);text-transform:uppercase">Net R:R (Setelah Fee ${ep.roundTripFeePct ?? 0.3}%)</div>
            <div style="font-size:1.45rem;font-weight:800;font-family:var(--font-mono);color:var(--accent-cyan)">1 : ${ep.netRiskReward ?? ep.riskReward}</div>
          </div>
        </div>

        <!-- Interactive Position Sizing & Quarter-Kelly -->
        <div style="margin-top:var(--space-lg);padding:var(--space-md);background:rgba(17,24,39,0.7);border:1px solid var(--border-glass);border-radius:var(--radius-md)">
          <div class="card-title" style="margin-bottom:8px">🧮 Kalkulator Ukuran Posisi & Quarter-Kelly (Kelly, 1956)</div>
          <div class="grid-2" style="gap:8px;margin-bottom:10px">
            <div>
              <label class="filter-label">Modal Portofolio (${currency})</label>
              <input type="number" class="filter-input" id="sizing-capital" value="${cap}" step="${currency === 'IDR' ? 5000000 : 500}">
            </div>
            <div>
              <label class="filter-label">Batas Risiko / Trade (%)</label>
              <input type="number" class="filter-input" id="sizing-risk" value="${riskPct}" min="0.2" max="5" step="0.25">
            </div>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Ukuran Posisi Optimal (Maks 30% Ekuitas)</span>
            <span class="indicator-value positive">
              ${market === 'idx' ? `${lots.toLocaleString('id-ID')} Lot (${(lots * 100).toLocaleString('id-ID')} lbr)` : `${finalUnits.toFixed(4)} ${displaySymbolCode(state.selectedSymbol)}`}
            </span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Nilai Alokasi & Bobot Portofolio</span>
            <span class="indicator-value">${formatMoneyCompact(posVal, currency)} (${weightPct.toFixed(1)}%)</span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Risiko Terukur Jika Kena Stop Loss</span>
            <span class="indicator-value negative">-${formatMoneyCompact(maxRiskAmt, currency)}</span>
          </div>
          <div class="indicator-row">
            <span class="indicator-name">Rekomendasi Quarter-Kelly (0.25 f*)</span>
            <span class="indicator-value" style="color:var(--accent-cyan)">${ep.positionSizing?.quarterKellyPct ?? 0}% Ekuitas</span>
          </div>
        </div>
      </div>

      <!-- Steidlmayer Volume Profile & Floor Pivots -->
      <div class="card">
        <div class="card-title">📊 Steidlmayer Market/Volume Profile (POC, VAH, VAL)</div>
        <div class="grid-3" style="gap:8px;margin-bottom:var(--space-md)">
          <div class="stat-card" style="padding:10px">
            <div style="font-size:0.65rem;color:var(--text-muted)">VAH (70% High)</div>
            <div style="font-size:0.95rem;font-weight:700;font-family:var(--font-mono);color:var(--accent-purple)">${fmtPrice(ep.vah || ep.resistance)}</div>
          </div>
          <div class="stat-card" style="padding:10px;border-color:rgba(6,182,212,0.5)">
            <div style="font-size:0.65rem;color:var(--accent-cyan)">POC (Fair Value)</div>
            <div style="font-size:0.95rem;font-weight:800;font-family:var(--font-mono);color:var(--accent-cyan)">${fmtPrice(ep.poc || ep.currentPrice)}</div>
          </div>
          <div class="stat-card" style="padding:10px">
            <div style="font-size:0.65rem;color:var(--text-muted)">VAL (70% Low)</div>
            <div style="font-size:0.95rem;font-weight:700;font-family:var(--font-mono);color:var(--green)">${fmtPrice(ep.val || ep.support)}</div>
          </div>
        </div>

        ${vpBins.length ? `
          <div style="margin-bottom:var(--space-lg);max-height:290px;overflow-y:auto;padding-right:4px">
            ${[...vpBins].reverse().map(b => {
              const fillClr = b.isPOC
                ? 'linear-gradient(90deg, #06b6d4, #3b82f6)'
                : b.inValueArea
                  ? 'rgba(139, 92, 246, 0.65)'
                  : 'rgba(75, 85, 99, 0.45)';
              return `
                <div class="vp-row">
                  <span style="${b.isPOC ? 'color:var(--accent-cyan);font-weight:700' : 'color:var(--text-secondary)'}">
                    ${fmtPrice(b.price)} ${b.isPOC ? '★' : ''}
                  </span>
                  <div class="vp-bar-track">
                    <div class="vp-bar-fill" style="width:${b.pctOfMax}%;background:${fillClr}"></div>
                  </div>
                  <span style="text-align:right;color:var(--text-muted)">${formatVolume(b.volume)}</span>
                </div>
              `;
            }).join('')}
          </div>
        ` : ''}

        ${ep.pivots ? `
          <div class="card-title">🔄 Standard Institutional Floor Pivots</div>
          ${['r3', 'r2', 'r1', 'pp', 's1', 's2', 's3'].map(k => {
            const isPP = k === 'pp';
            const isR = k.startsWith('r');
            return `
              <div class="indicator-row" style="${isPP ? 'background:rgba(59,130,246,0.12);padding:6px 8px;border-radius:4px' : ''}">
                <span class="indicator-name" style="${isPP ? 'font-weight:700;color:var(--accent-blue)' : ''}">${k.toUpperCase()}</span>
                <span class="indicator-value ${isR ? 'positive' : isPP ? '' : 'negative'}" style="${isPP ? 'color:var(--accent-blue)' : ''}">
                  ${fmtPrice(ep.pivots[k])}
                </span>
              </div>
            `;
          }).join('')}
        ` : ''}
      </div>
    </div>
  `;

  document.getElementById('sizing-capital')?.addEventListener('change', (e) => {
    const v = parseFloat(e.target.value);
    if (v > 0) {
      state.customCapital = v;
      renderEntryTab(container);
    }
  });
  document.getElementById('sizing-risk')?.addEventListener('change', (e) => {
    const v = parseFloat(e.target.value);
    if (v > 0 && v <= 10) {
      state.customRiskPct = v;
      renderEntryTab(container);
    }
  });
}

// ── Tab 3: Capital Flow, Orderflow CVD, Derivatives & Wyckoff VSA ──

function renderCapitalFlowTab(container) {
  const flow = state.analysis?.capitalFlow;
  const ind = state.indicators;
  if (!flow && !state.bandar) {
    container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">💸</div>Memuat analisis pergerakan uang & orderflow...</div>';
    return;
  }

  const currency = currentAssetCurrency();
  const indLast = ind?.mfi ? ind.mfi.length - 1 : 0;
  const mfiVal = ind?.mfi?.[indLast];
  const vwapVal = ind?.vwap?.[indLast];

  // If Python v4 capitalFlow is present, render full institutional Orderflow + Wyckoff VSA + Derivatives
  if (flow) {
    const oflow = flow.orderflow || {};
    const buyPct5d = oflow.takerBuyPct5d ?? 50;
    const sellPct5d = Math.max(0, 100 - buyPct5d);
    const phaseCls = flow.overallPhase === 'ACCUMULATION'
      ? 'phase-accumulation'
      : flow.overallPhase === 'DISTRIBUTION'
        ? 'phase-distribution'
        : 'phase-neutral';

    const netDelta5d = oflow.isExactAggressor ? oflow.netDeltaUsd5d : oflow.netDeltaValue5d;
    const netDeltaCur = oflow.isExactAggressor ? 'USD' : currency;

    container.innerHTML = `
      <div class="grid-4 animate-in" style="margin-bottom:var(--space-lg)">
        <div class="stat-card">
          <div class="stat-value" style="color:${flow.bandarMeter >= 58 ? 'var(--green)' : flow.bandarMeter <= 42 ? 'var(--red)' : 'var(--yellow)'}">
            ${flow.bandarMeter}/100
          </div>
          <div class="stat-label">Smart Money Meter</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">${flow.wyckoffPhase}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${flow.cmf20 > 0 ? 'positive' : flow.cmf20 < 0 ? 'negative' : ''}">
            ${flow.cmf20 >= 0 ? '+' : ''}${flow.cmf20.toFixed(3)}
          </div>
          <div class="stat-label">Chaikin Money Flow (20)</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">MFI(14): ${mfiVal?.toFixed(1) ?? 'N/A'}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${netDelta5d >= 0 ? 'positive' : 'negative'}">
            ${formatMoneyCompact(netDelta5d, netDeltaCur, true)}
          </div>
          <div class="stat-label">Net Capital Delta (5H)</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">${oflow.isExactAggressor ? 'Real Taker Orderflow' : 'CLV Money-Flow Proxy'}</div>
        </div>
        <div class="stat-card">
          <div class="stat-value ${flow.vwapZScore >= 0 ? 'positive' : 'negative'}">
            ${flow.vwapZScore >= 0 ? '+' : ''}${flow.vwapZScore}σ
          </div>
          <div class="stat-label">VWAP Z-Score (20H)</div>
          <div style="font-size:0.66rem;color:var(--text-muted);margin-top:3px">VWAP: ${fmtPrice(vwapVal)}</div>
        </div>
      </div>

      <div class="grid-2 animate-in">
        <!-- Wyckoff Cycle & Orderflow Aggressor -->
        <div class="card">
          <div class="card-title" style="justify-content:space-between;flex-wrap:wrap">
            <span>🏦 Siklus Wyckoff & Mikrostruktur Orderflow</span>
            <span class="phase-badge ${phaseCls}">${flow.wyckoffPhase}</span>
          </div>
          <div style="font-size:0.8rem;color:var(--text-secondary);margin-bottom:var(--space-md)">
            ${flow.wyckoffDesc}
          </div>

          <div class="bandar-meter-bar">
            <div class="bandar-meter-indicator" style="left:calc(${flow.bandarMeter}% - 10px)"></div>
          </div>
          <div style="display:flex;justify-content:space-between;font-size:0.68rem;color:var(--text-muted);margin-bottom:var(--space-lg)">
            <span>Distribusi Kuat (0)</span><span>Ekuilibrium (50)</span><span>Akumulasi Institusi (100)</span>
          </div>

          <div style="padding:var(--space-md);background:rgba(31,41,55,0.45);border-radius:var(--radius-sm)">
            <div style="display:flex;justify-content:space-between;font-size:0.75rem;margin-bottom:6px">
              <span class="positive">🟢 Tekanan Beli (5H): <strong>${buyPct5d.toFixed(1)}%</strong></span>
              <span class="negative">🔴 Tekanan Jual (5H): <strong>${sellPct5d.toFixed(1)}%</strong></span>
            </div>
            <div class="flow-bar">
              <div class="flow-bar-in" style="width:${buyPct5d}%">${buyPct5d.toFixed(0)}%</div>
              <div class="flow-bar-out" style="width:${sellPct5d}%">${sellPct5d.toFixed(0)}%</div>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.7rem;color:var(--text-muted);margin-top:6px">
              <span>Sumber: ${oflow.source}</span>
              <span>Tren CVD: <strong style="color:var(--accent-cyan)">${oflow.cvdTrend}</strong></span>
            </div>
          </div>

          ${flow.obvDivergence ? `
            <div style="margin-top:var(--space-md);padding:var(--space-md);border-left:3px solid ${flow.obvDivergence.type.includes('BULLISH') || flow.obvDivergence.type.includes('ABSORPTION') ? 'var(--green)' : 'var(--red)'};background:rgba(17,24,39,0.6);border-radius:4px">
              <div style="font-size:0.76rem;font-weight:700">${flow.obvDivergence.type.replace(/_/g, ' ')}</div>
              <div style="font-size:0.73rem;color:var(--text-secondary);margin-top:2px">${flow.obvDivergence.desc}</div>
            </div>
          ` : ''}
        </div>

        <!-- Tom Williams Volume Spread Analysis (VSA) -->
        <div class="card">
          <div class="card-title">🔬 Jejak Volume Spread Analysis (VSA — Tom Williams)</div>
          <div style="font-size:0.74rem;color:var(--text-muted);margin-bottom:var(--space-md)">
            Mendeteksi anomali Effort (Volume) vs Result (Spread Harga) 25 sesi terakhir: Stopping Volume, Wyckoff Spring, Upthrust, & Markup.
          </div>

          ${!flow.vsaSignals?.length ? `
            <div style="text-align:center;color:var(--text-muted);padding:var(--space-xl)">
              Belum ada anomali VSA ekstrem pada sesi terkini (pasar bergerak dalam ritme volume normal).
            </div>
          ` : flow.vsaSignals.map(s => {
            const isBull = s.bias === 'bullish';
            return `
              <div class="signal-item ${isBull ? 'smart-buy' : 'smart-sell'}">
                <div class="signal-item-header">
                  <span class="signal-item-date">${s.date}</span>
                  <span class="signal-item-type" style="color:${isBull ? 'var(--green)' : 'var(--red)'}">${s.signal.replace(/_/g, ' ')}</span>
                </div>
                <div class="signal-item-desc">${s.description}</div>
                <div style="font-size:0.66rem;color:var(--text-muted);margin-top:4px;font-family:var(--font-mono)">
                  Vol: ${s.volRatio}x avg | Spread: ${s.spreadRatio}x | Δ Harga: ${s.priceChangePct >= 0 ? '+' : ''}${s.priceChangePct}%
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>

      ${renderDerivativesCard(state.analysis?.derivatives)}
    `;
    return;
  }
}

// ── Tab 6: Multi-Factor Forecast (EOD / Next Session) ────────

function renderEODTab(container) {
  const eod = state.eodData;
  if (!eod) {
    container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">🔮</div>Memuat proyeksi multi-faktor...</div>';
    return;
  }

  const pred = eod.prediction;
  const biasColor = pred.bias.includes('bullish') ? 'var(--green)' : pred.bias.includes('bearish') ? 'var(--red)' : 'var(--accent-blue)';
  const biasIcon = pred.bias.includes('bullish') ? '📈' : pred.bias.includes('bearish') ? '📉' : '➡️';

  container.innerHTML = `
    <div class="animate-in">
      <div class="card" style="text-align:center;border:1px solid ${biasColor}44">
        <div style="font-size:0.7rem;text-transform:uppercase;letter-spacing:2px;color:var(--text-muted);margin-bottom:var(--space-sm)">
          Proyeksi Sesi Berikutnya • Data Terakhir ${eod.date || 'Live'}
        </div>
        <div style="font-size:2.6rem;font-weight:900;margin:var(--space-md) 0;color:${biasColor}">
          ${biasIcon} ${pred.prediction}
        </div>
        <div style="display:flex;justify-content:center;gap:var(--space-xl);margin:var(--space-lg) 0">
          <div>
            <div style="font-size:0.7rem;color:var(--text-muted)">Bobot Bullish</div>
            <div style="font-size:1.5rem;font-weight:700;color:var(--green)">${pred.bullishScore}</div>
          </div>
          <div style="width:1px;background:var(--border-glass)"></div>
          <div>
            <div style="font-size:0.7rem;color:var(--text-muted)">Bobot Bearish</div>
            <div style="font-size:1.5rem;font-weight:700;color:var(--red)">${pred.bearishScore}</div>
          </div>
          <div style="width:1px;background:var(--border-glass)"></div>
          <div>
            <div style="font-size:0.7rem;color:var(--text-muted)">Konfidensi Model</div>
            <div style="font-size:1.5rem;font-weight:700;color:var(--accent-cyan)">${pred.confidence}%</div>
          </div>
        </div>

        <div style="width:100%;height:14px;background:rgba(239,68,68,0.3);border-radius:7px;overflow:hidden;position:relative">
          <div style="height:100%;width:${pred.bullishPct}%;background:linear-gradient(90deg,var(--green),#34d399);border-radius:7px"></div>
        </div>
        <div style="display:flex;justify-content:space-between;font-size:0.66rem;color:var(--text-muted);margin-top:4px">
          <span>🐻 Bearish</span><span>📊 Probabilitas Bullish ${pred.bullishPct}%</span><span>🐂 Bullish</span>
        </div>
      </div>

      <div class="grid-2" style="margin-top:var(--space-lg)">
        <div class="card">
          <div class="card-title">📐 Rentang Ekspektasi Volatilitas (Wilder ATR)</div>
          <div class="indicator-row" style="padding:var(--space-md)">
            <span class="indicator-name" style="color:var(--green)">▲ Ekspektasi Batas Atas</span>
            <span class="indicator-value positive" style="font-size:1.05rem">${fmtPrice(pred.expectedHigh)}</span>
          </div>
          <div class="indicator-row" style="padding:var(--space-md);background:rgba(59,130,246,0.1);border-radius:var(--radius-sm)">
            <span class="indicator-name" style="font-weight:700;color:var(--accent-blue)">Harga Acuan Saat Ini</span>
            <span class="indicator-value" style="font-size:1.05rem;color:var(--accent-blue)">${fmtPrice(pred.lastClose)}</span>
          </div>
          <div class="indicator-row" style="padding:var(--space-md)">
            <span class="indicator-name" style="color:var(--red)">▼ Ekspektasi Batas Bawah</span>
            <span class="indicator-value negative" style="font-size:1.05rem">${fmtPrice(pred.expectedLow)}</span>
          </div>
          <div style="margin-top:var(--space-md);padding:var(--space-md);background:rgba(55,65,81,0.3);border-radius:var(--radius-sm);text-align:center">
            <div style="font-size:0.7rem;color:var(--text-muted)">Wilder ATR (14) Harian</div>
            <div style="font-size:1.25rem;font-weight:700;font-family:var(--font-mono);color:var(--accent-cyan)">${fmtPrice(pred.expectedRange)}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-title">🕯️ Pola Candlestick & Kontributor Sinyal</div>
          ${eod.candlePatterns.length > 0 ? eod.candlePatterns.map(pat => `
            <div style="padding:var(--space-sm) var(--space-md);margin-bottom:8px;border-radius:var(--radius-sm);background:rgba(31,41,55,0.5);border-left:3px solid ${pat.type === 'bullish' ? 'var(--green)' : pat.type === 'bearish' ? 'var(--red)' : 'var(--accent-blue)'}">
              <div style="display:flex;justify-content:space-between">
                <strong style="font-size:0.82rem">${pat.name}</strong>
                <span style="font-size:0.68rem;color:var(--text-muted)">Kekuatan ${pat.strength}/10</span>
              </div>
              <div style="font-size:0.74rem;color:var(--text-secondary)">${pat.desc}</div>
            </div>
          `).join('') : '<div style="font-size:0.76rem;color:var(--text-muted);margin-bottom:10px">Tidak ada formasi reversal candlestick ekstrem pada bar terakhir.</div>'}

          <div class="card-title" style="margin-top:var(--space-md)">⚖️ Rincian Faktor Penentu</div>
          ${pred.factors.map(f => `
            <div class="indicator-row">
              <span class="indicator-name">${f.factor}</span>
              <span class="signal-badge signal-${f.bias === 'bullish' ? 'buy' : f.bias === 'bearish' ? 'sell' : 'neutral'}" style="font-size:0.6rem">
                +${f.weight} ${f.bias.toUpperCase()}
              </span>
            </div>
          `).join('')}
        </div>
      </div>
    </div>
  `;
}

// ── Tab 7: Multi-Market Institutional Screener ───────────────

function renderScreenerTab(container) {
  const stocks = state.screenedStocks;
  const persp = state.screenerPerspective;

  const perspLabels = {
    all: '📊 Semua',
    momentum: '📈 Momentum',
    reversal: '↩️ Reversal',
    breakout: '🚀 Breakout',
    bandarmology: '🏦 Smart Money',
    value: '💎 Value',
  };

  const scoreBar = (score) => {
    const s = score ?? 50;
    const color = s >= 70 ? 'var(--green)' : s >= 52 ? 'var(--yellow)' : 'var(--red)';
    return `
      <div style="display:flex;align-items:center;gap:5px">
        <div style="width:38px;height:6px;background:rgba(55,65,81,0.55);border-radius:3px;overflow:hidden">
          <div style="height:100%;width:${s}%;background:${color};border-radius:3px"></div>
        </div>
        <span style="font-size:0.68rem;font-family:var(--font-mono);color:${color}">${s}</span>
      </div>
    `;
  };

  container.innerHTML = `
    <div class="card animate-in">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:var(--space-md)">
        <div class="card-title" style="margin:0">
          📋 Hasil Multi-Market Institutional Screener — ${stocks.length} Aset
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${Object.entries(perspLabels).map(([k, v]) => `
            <button class="chart-range-btn ${persp === k ? 'active' : ''}" data-persp="${k}" style="font-size:0.7rem">
              ${v}
            </button>
          `).join('')}
        </div>
      </div>

      ${stocks.length === 0 ? `
        <div class="empty-state">
          <div class="empty-state-icon">🔍</div>
          <div>Pilih pasar di sidebar lalu klik <strong>"Jalankan Screener"</strong></div>
          <div style="font-size:0.75rem;color:var(--text-muted);margin-top:6px">
            Mendukung screening paralel cepat untuk Saham IDX, Top-Tier Crypto, dan Stablecoin dengan metrik Hurst, Sharpe, Wyckoff & Net R:R.
          </div>
        </div>
      ` : `
        <div style="overflow-x:auto">
          <table class="screener-table">
            <thead>
      <tr>
                <th>Aset</th>
                <th>Pasar</th>
                <th>Harga</th>
                <th>24H %</th>
                <th>RSI</th>
                <th>Hurst / Regime</th>
                <th>Sharpe</th>
                <th>Smart Money</th>
                <th>Sinyal</th>
                ${persp === 'all' ? `
                  <th>Mom</th>
                  <th>Rev</th>
                  <th>Bko</th>
                  <th>Flow</th>
                  <th>Val</th>
                ` : `<th>${perspLabels[persp]}</th><th>Alasan Kuantitatif</th>`}
                <th>Net R:R</th><th>Status tesis</th>
              </tr>
            </thead>
            <tbody>
              ${stocks.map(s => {
                const rsi = s.rsi;
                const sig = s.techSummary?.signal || 'NEUTRAL';
                const p = s.perspectives;
                return `
                  <tr data-symbol="${s.symbol}">
                    <td>
                      <strong style="font-family:var(--font-mono);color:var(--accent-cyan)">${displaySymbolCode(s.symbol)}</strong>
                      <div style="font-size:0.65rem;color:var(--text-muted);max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${s.name || s.sector || ''}</div>
                    </td>
                    <td><span class="meta-tag">${(s.market || 'idx').toUpperCase()}</span></td>
                    <td style="font-family:var(--font-mono);font-weight:600">${formatAssetPrice(s.lastPrice, s.currency, s.market)}</td>
                    <td class="${s.change >= 0 ? 'positive' : 'negative'}" style="font-family:var(--font-mono)">${s.change >= 0 ? '+' : ''}${Number(s.change).toFixed(2)}%</td>
                    <td class="${getColorClass(rsi, 30, 70)}" style="font-family:var(--font-mono)">${rsi !== null && rsi !== undefined ? rsi.toFixed(1) : '—'}</td>
                    <td style="font-family:var(--font-mono);font-size:0.72rem">${s.hurst?.toFixed(2) ?? '0.50'} <span style="color:var(--text-muted)">(${(s.regime || '').slice(0, 5)})</span></td>
                    <td class="${(s.sharpeRatio ?? 0) >= 0.6 ? 'positive' : (s.sharpeRatio ?? 0) < 0 ? 'negative' : ''}" style="font-family:var(--font-mono)">${s.sharpeRatio?.toFixed(2) ?? '0.00'}</td>
                    <td style="font-family:var(--font-mono)">${s.bandarMeter ?? 50}/100</td>
                    <td><span class="signal-badge signal-${sig.toLowerCase().replace(/\s+/g, '-')}" style="font-size:0.58rem">${sig}</span></td>
                    ${persp === 'all' ? `
                      <td>${p ? scoreBar(p.momentum?.score) : '—'}</td>
                      <td>${p ? scoreBar(p.reversal?.score) : '—'}</td>
                      <td>${p ? scoreBar(p.breakout?.score) : '—'}</td>
                      <td>${p ? scoreBar(p.bandarmology?.score) : '—'}</td>
                      <td>${p ? scoreBar(p.value?.score) : '—'}</td>
                    ` : `
                      <td>${p ? scoreBar(p[persp]?.score) : '—'}</td>
                      <td style="font-size:0.7rem;color:var(--text-secondary);max-width:210px">${p?.[persp]?.reasons?.slice(0, 2).join(' · ') || '—'}</td>
                    `}
                     <td style="font-family:var(--font-mono);color:var(--accent-cyan)">1:${s.entryPoint?.netRiskReward ?? '—'}</td>
                     <td><span class="thesis-status thesis-${String(s.recommendation || 'WAIT').toLowerCase().replaceAll(' ','-')}">${s.recommendation || 'WAIT'}</span></td>
                  </tr>
                `;
              }).join('')}
            </tbody>
          </table>
        </div>
      `}
    </div>
  `;

  container.querySelectorAll('[data-persp]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.screenerPerspective = btn.dataset.persp;
      state.screenedStocks = sortByPerspective(
        state.screenedStocks,
        btn.dataset.persp === 'all' ? 'overall' : btn.dataset.persp
      );
      renderScreenerTab(container);
    });
  });
}

async function renderPaperTab(container) {
  await renderTradingPage(container);
}

async function getPaperPortfolio(forTrade = false) {
  try {
    const list = await fetchPaperPortfolios();
    state.paperPortfolios = list.portfolios || [];
    const market = getAssetMeta(state.selectedSymbol).market === 'idx' ? 'idx' : 'crypto';
    if (!state.paperPortfolio || (forTrade && state.paperPortfolio.market !== market)) state.paperPortfolio = state.paperPortfolios.find(x => x.market === market);
    if (!state.paperPortfolio) {
      state.paperPortfolio = await createPaperPortfolio(`${state.activeMarket === 'idx' ? 'IDX' : 'Crypto'} Paper Portfolio`, market === 'idx' ? 100_000_000 : 10_000, market);
    }
    return fetchPaperPortfolio(state.paperPortfolio.id);
  } catch (err) { throw err; }
}

async function renderWalletPage(container) {
  try {
    const p = await getPaperPortfolio();
    const trades = (await fetchPaperTrades(state.paperPortfolio.id)).trades || [];
    const baseMeta = getAssetMeta(state.selectedSymbol);
    const positionsValue = p.positions.reduce((sum, x) => sum + x.market_value, 0);
    const allocation = positionsValue + p.cash > 0 ? Math.round((positionsValue / (positionsValue + p.cash)) * 100) : 0;
    container.innerHTML = `<div class="wallet-shell animate-in">
      <div class="workspace-heading"><div><span class="eyebrow">PRIVATE PAPER ACCOUNT</span><h1>Dompet Virtual</h1><p>Kelola saldo, exposure, dan hasil simulasi dalam satu ruang.</p></div><div class="wallet-heading-actions"><select id="wallet-portfolio-select" class="wallet-select">${state.paperPortfolios.map(x => `<option value="${x.id}" ${x.id === state.paperPortfolio.id ? 'selected' : ''}>${x.name} · ${x.currency}</option>`).join('')}</select><button class="btn btn-small" id="wallet-new-portfolio">+ Portfolio</button><button class="btn btn-primary" data-page="trading">+ Buat order</button></div></div>
      <div class="wallet-kpis"><article class="wallet-kpi wallet-kpi-main"><span>Total equity</span><strong>${formatMoneyCompact(p.equity, p.currency)}</strong><em class="${p.return_pct >= 0 ? 'positive' : 'negative'}">${p.return_pct >= 0 ? '+' : ''}${p.return_pct.toFixed(2)}% return</em></article><article class="wallet-kpi"><span>Available cash</span><strong>${formatMoneyCompact(p.cash, p.currency)}</strong><small>Siap digunakan</small></article><article class="wallet-kpi"><span>Invested</span><strong>${allocation}%</strong><small>${formatMoneyCompact(positionsValue, p.currency)} posisi</small></article><article class="wallet-kpi"><span>Unrealized P&amp;L</span><strong class="${p.unrealized_pnl >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(p.unrealized_pnl, p.currency, true)}</strong><small>Mark-to-last price</small></article><article class="wallet-kpi"><span>Realized / win rate</span><strong class="${p.realized_pnl >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(p.realized_pnl, p.currency, true)}</strong><small>${p.closed_trades} closed · ${p.win_rate.toFixed(0)}% win rate</small></article></div>
      <div class="wallet-main-grid"><section class="card wallet-allocation"><div class="section-head"><div><span class="eyebrow">ALLOCATION</span><h2>Komposisi aset</h2></div><span class="wallet-ring-label">${allocation}% invested</span></div><div class="allocation-bar"><i style="width:${allocation}%"></i></div><div class="allocation-legend"><span><i class="legend-dot invested"></i>Posisi ${allocation}%</span><span><i class="legend-dot cash"></i>Cash ${100 - allocation}%</span></div><div class="wallet-note">Wallet tidak melakukan eksekusi broker. Semua nilai merupakan simulasi dengan fee dan slippage.</div></section><section class="card wallet-quick"><div class="section-head"><div><span class="eyebrow">QUICK ACTION</span><h2>Mulai dari market</h2></div></div><button class="quick-asset" data-page="trading"><span class="quick-symbol">${displaySymbolCode(state.selectedSymbol)}</span><span>${baseMeta.name || 'Aset terpilih'}</span><b>Trade →</b></button><button class="quick-asset" data-page="market"><span class="quick-symbol">◈</span><span>Lihat analisis & screener</span><b>Buka →</b></button></section></div>
      <section class="card wallet-positions"><div class="section-head"><div><span class="eyebrow">PORTFOLIO</span><h2>Posisi terbuka</h2></div><span class="muted-small">${p.positions.length} aset</span></div>${p.positions.length ? `<div class="wallet-table wallet-table-head"><span>Asset</span><span>Quantity</span><span>Last price</span><span>Market value</span><span>P&amp;L</span></div>${p.positions.map(x => { const m = getAssetMeta(x.symbol); return `<div class="wallet-table"><span><b>${displaySymbolCode(x.symbol)}</b><small>${m.name || x.symbol}</small></span><span>${x.market === 'idx' ? `${x.lots} lot` : `${x.units} unit`}</span><span>${formatAssetPrice(x.last_price, m.currency, x.market)}</span><span>${formatMoneyCompact(x.market_value, m.currency)}</span><span class="${x.unrealized_pnl >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(x.unrealized_pnl, m.currency, true)}</span></div>`; }).join('')}` : '<div class="wallet-empty">Belum ada posisi terbuka. Pilih aset lalu buat order dari halaman Virtual Trading.</div>'}</section>
      <section class="card wallet-history"><div class="section-head"><div><span class="eyebrow">LEDGER</span><h2>Aktivitas terbaru</h2></div><span class="muted-small">Fee & slippage tercatat</span></div>${trades.length ? trades.slice(0, 8).map(t => `<div class="ledger-row"><span class="ledger-icon ${t.side}">${t.side === 'buy' ? '↗' : '↘'}</span><span><b>${t.side.toUpperCase()} ${displaySymbolCode(t.symbol)}</b><small>${t.market === 'idx' ? `${t.quantity / 100} lot` : `${t.quantity} unit`} · ${new Date(t.created_at).toLocaleString('id-ID')}</small></span><strong class="${t.side === 'buy' ? '' : 'positive'}">${formatMoneyCompact(t.fill_price * t.quantity, getAssetMeta(t.symbol).currency)}</strong></div>`).join('') : '<div class="wallet-empty">Belum ada aktivitas transaksi.</div>'}</section>
    </div>`;
    container.querySelectorAll('[data-page]').forEach(el => el.addEventListener('click', () => switchWorkspace(el.dataset.page)));
    container.querySelector('#wallet-portfolio-select')?.addEventListener('change', async (event) => {
      state.paperPortfolio = state.paperPortfolios.find(x => String(x.id) === event.target.value) || state.paperPortfolio;
      await renderWalletPage(container);
    });
    container.querySelector('#wallet-new-portfolio')?.addEventListener('click', () => {
      const actions = container.querySelector('.wallet-heading-actions');
      const market = state.activeMarket === 'idx' ? 'idx' : 'crypto'; const currency = market === 'idx' ? 'IDR' : 'USD';
      actions.innerHTML = `<input class="wallet-inline-input" id="wallet-name" placeholder="Nama portfolio" maxlength="80"><select class="wallet-inline-input" id="wallet-market"><option value="idx">IDX · IDR</option><option value="crypto">Crypto · USD</option></select><input class="wallet-inline-input wallet-cash-input" id="wallet-cash" type="number" min="1" value="${market === 'idx' ? 100000000 : 10000}"><button class="btn btn-primary btn-small" id="wallet-create-confirm">Simpan</button><button class="btn btn-small" id="wallet-create-cancel">Batal</button>`;
      const select = container.querySelector('#wallet-market'); select.value = market; select.onchange = () => { container.querySelector('#wallet-cash').value = select.value === 'idx' ? 100000000 : 10000; };
      container.querySelector('#wallet-create-cancel').addEventListener('click', () => renderWalletPage(container));
      container.querySelector('#wallet-create-confirm').addEventListener('click', async () => {
      try { const selectedMarket = container.querySelector('#wallet-market').value; state.paperPortfolio = await createPaperPortfolio(container.querySelector('#wallet-name').value || 'Paper Portfolio', Number(container.querySelector('#wallet-cash').value), selectedMarket); await renderWalletPage(container); }
        catch (err) { actions.insertAdjacentHTML('beforeend', `<small class="negative wallet-form-error">${err.message}</small>`); }
      });
    });
  } catch (err) { container.innerHTML = `<div class="empty-state negative">${err.message}</div>`; }
}

async function renderTradingPage(container) {
  container.innerHTML = '<div class="workspace-loading"><div class="loading-spinner"></div><span>Memuat trading terminal...</span></div>';
  try {
    const p = await getPaperPortfolio(true);
    const pendingOrders = (await fetchPaperOrders(state.paperPortfolio.id)).orders.filter(x => x.status === 'pending');
    const meta = getAssetMeta(state.selectedSymbol);
    const price = state.quote?.price || state.analysis?.lastPrice || '';
    container.innerHTML = `<div class="trading-shell animate-in"><div class="workspace-heading"><div><span class="eyebrow">PAPER EXECUTION</span><h1>Virtual Trading</h1><p>Simulasikan setup tanpa menyentuh dana nyata.</p></div><div class="terminal-account"><span>Portfolio</span><b>${state.paperPortfolio.name}</b><span>Equity</span><strong>${formatMoneyCompact(p.equity, meta.currency)}</strong><button class="btn btn-small" data-page="wallet">Lihat dompet</button></div></div><div class="terminal-grid"><section class="card terminal-ticket"><div class="terminal-top"><div><span class="eyebrow">ORDER TICKET</span><h2>${displaySymbolCode(state.selectedSymbol)}</h2><small>${meta.name || ''}</small></div><span class="market-status-dot">● SIMULASI</span></div><div class="terminal-side"><button class="paper-side active" data-side="buy">BUY</button><button class="paper-side" data-side="sell">SELL</button></div><div class="terminal-fields"><label>Symbol<input id="paper-symbol" value="${state.selectedSymbol}" readonly></label><label>Tipe order<select id="paper-order-type"><option value="market">Market fill</option><option value="limit">Limit / pending</option></select></label><label>${meta.market === 'idx' ? 'Lot' : 'Unit'}<input id="paper-qty" type="number" min="${meta.market === 'idx' ? 1 : 0.0001}" step="${meta.market === 'idx' ? 1 : 'any'}" value="1"></label><label>Harga<input id="paper-price" type="number" min="0" step="any" value="${price}"></label><label>Stop loss<input id="paper-sl" type="number" min="0" step="any" placeholder="Opsional"></label><label>Take profit<input id="paper-tp" type="number" min="0" step="any" placeholder="Opsional"></label></div><div class="terminal-estimate"><span>Notional estimasi</span><b id="paper-notional">—</b></div><button class="btn btn-primary terminal-submit" id="paper-submit">Konfirmasi order virtual</button><div id="paper-message" class="paper-message"></div><p class="terminal-hint">${meta.market === 'idx' ? 'IDX: 1 lot = 100 lembar. Lot harus bilangan bulat.' : 'Crypto/stablecoin dapat menggunakan pecahan unit.'}</p></section><section class="card terminal-overview"><div class="section-head"><div><span class="eyebrow">ACCOUNT SNAPSHOT</span><h2>Saldo & exposure</h2></div></div><div class="terminal-balance"><span>Cash available</span><strong>${formatMoneyCompact(p.cash, meta.currency)}</strong></div><div class="terminal-stat"><span>Open positions</span><b>${p.positions.length} aset</b></div><div class="terminal-stat"><span>Unrealized P&amp;L</span><b class="${p.unrealized_pnl >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(p.unrealized_pnl, meta.currency, true)}</b></div><div class="terminal-stat"><span>Pending orders</span><b>${pendingOrders.length}</b></div><div class="terminal-callout">Market fill langsung dieksekusi. Limit order menunggu quote menyentuh level.</div></section></div><section class="card terminal-positions"><div class="section-head"><div><span class="eyebrow">OPEN POSITIONS</span><h2>Posisi yang bisa ditutup</h2></div><button class="btn btn-small" data-page="wallet">Riwayat lengkap</button></div>${p.positions.length ? p.positions.map(x => `<div class="terminal-position"><b>${displaySymbolCode(x.symbol)}</b><span>${x.market === 'idx' ? `${x.lots} lot` : `${x.units} unit`}</span><span>${formatAssetPrice(x.last_price, getAssetMeta(x.symbol).currency, x.market)}</span><span class="${x.unrealized_pnl >= 0 ? 'positive' : 'negative'}">${formatMoneyCompact(x.unrealized_pnl, getAssetMeta(x.symbol).currency, true)}</span></div>`).join('') : '<div class="wallet-empty">Belum ada posisi terbuka.</div>'}</section><section class="card pending-orders"><div class="section-head"><div><span class="eyebrow">ORDER BOOK</span><h2>Pending limit orders</h2></div></div>${pendingOrders.length ? pendingOrders.map(o => `<div class="pending-row"><span><b>${o.side.toUpperCase()} ${displaySymbolCode(o.symbol)}</b><small>${o.market === 'idx' ? `${o.quantity / 100} lot` : `${o.quantity} unit`} @ ${o.requested_price}</small></span><button class="btn btn-small cancel-order" data-order-id="${o.id}">Cancel</button></div>`).join('') : '<div class="wallet-empty">Tidak ada pending order.</div>'}</section></div>`;
    let side = 'buy';
    const updateNotional = () => { const q = Number(container.querySelector('#paper-qty')?.value || 0); const px = Number(container.querySelector('#paper-price')?.value || 0); const units = meta.market === 'idx' ? q * 100 : q; const el = container.querySelector('#paper-notional'); if (el) el.textContent = formatMoneyCompact(units * px, meta.currency); };
    container.querySelectorAll('.paper-side').forEach(btn => btn.addEventListener('click', () => { side = btn.dataset.side; container.querySelectorAll('.paper-side').forEach(x => x.classList.toggle('active', x === btn)); }));
    container.querySelectorAll('#paper-qty, #paper-price').forEach(el => el.addEventListener('input', updateNotional)); updateNotional();
    container.querySelectorAll('[data-page]').forEach(el => el.addEventListener('click', () => switchWorkspace(el.dataset.page)));
    container.querySelectorAll('.cancel-order').forEach(btn => btn.addEventListener('click', async () => { await cancelPaperOrder(state.paperPortfolio.id, btn.dataset.orderId); await renderTradingPage(container); }));
  container.querySelector('#paper-submit').addEventListener('click', async () => {
    const msg = container.querySelector('#paper-message');
    const qty = Number(container.querySelector('#paper-qty').value);
    const price = Number(container.querySelector('#paper-price').value);
    const orderType = container.querySelector('#paper-order-type').value;
    const sl = Number(container.querySelector('#paper-sl').value) || null;
    const tp = Number(container.querySelector('#paper-tp').value) || null;
    const meta = getAssetMeta(state.selectedSymbol);
    const shownQty = meta.market === 'idx' ? `${qty} lot / ${qty * 100} lembar` : `${qty} unit`;
    if (!(qty > 0 && price > 0) || (meta.market === 'idx' && !Number.isInteger(qty))) {
      msg.textContent = 'Harga dan jumlah harus positif. Gunakan lot bulat untuk saham IDX.';
      msg.className = 'paper-message negative'; return;
    }
    const confirmed = await showOrderConfirmation({ side, symbol: state.selectedSymbol, shownQty, price, orderType, sl, tp, currency: meta.currency });
    if (!confirmed) return;
    const button = container.querySelector('#paper-submit'); button.disabled = true; button.textContent = 'Mengirim order...';
    try {
      await submitPaperOrder(state.paperPortfolio.id, { symbol: state.selectedSymbol, side, quantity: qty, price, orderType, stopLoss: sl, takeProfit: tp, analysisSnapshot: state.analysis });
      await renderTradingPage(container);
      const receipt = container.querySelector('#paper-message');
      if (receipt) receipt.textContent = orderType === 'limit' ? 'Limit order tersimpan. Status: pending.' : 'Order virtual berhasil dieksekusi.';
    } catch (err) { msg.textContent = err.message; msg.className = 'paper-message negative'; button.disabled = false; button.textContent = 'Konfirmasi order virtual'; }
  });
  } catch (err) { container.innerHTML = `<div class="empty-state negative">${err.message}</div>`; }
}

function showOrderConfirmation(order) {
  return new Promise(resolve => {
    const old = document.getElementById('order-confirm-modal'); old?.remove();
    const money = formatAssetPrice(order.price, order.currency, getAssetMeta(order.symbol).market);
    const modal = document.createElement('div'); modal.id = 'order-confirm-modal'; modal.className = 'modal-backdrop';
    modal.innerHTML = `<div class="modal-card" role="dialog" aria-modal="true"><span class="eyebrow">KONFIRMASI PAPER ORDER</span><h2>${order.side === 'buy' ? 'Beli' : 'Jual'} ${displaySymbolCode(order.symbol)}</h2><div class="confirm-grid"><span>Jumlah</span><b>${order.shownQty}</b><span>Harga</span><b>${money}</b><span>Tipe</span><b>${order.orderType === 'limit' ? 'Limit / pending' : 'Market fill'}</b><span>Stop loss</span><b>${order.sl ? formatAssetPrice(order.sl, order.currency, getAssetMeta(order.symbol).market) : 'Tidak diatur'}</b><span>Take profit</span><b>${order.tp ? formatAssetPrice(order.tp, order.currency, getAssetMeta(order.symbol).market) : 'Tidak diatur'}</b></div><p class="modal-note">Ini simulasi paper trading. Fee, slippage, dan validasi saldo akan diterapkan oleh sistem.</p><div class="modal-actions"><button class="btn" data-cancel>Batalkan</button><button class="btn btn-primary" data-confirm>Konfirmasi order</button></div></div>`;
    document.body.appendChild(modal);
    const close = value => { modal.remove(); resolve(value); };
    modal.querySelector('[data-cancel]').onclick = () => close(false); modal.querySelector('[data-confirm]').onclick = () => close(true); modal.onclick = e => { if (e.target === modal) close(false); };
  });
}

async function renderResearchPage(container) {
  container.innerHTML = '<div class="empty-state"><div class="loading-spinner"></div>Menjalankan Quant, Macro, News, dan Risk agents...</div>';
  try {
    const desk = await fetchResearchDesk(state.selectedSymbol);
    const verdictClass = desk.verdict.includes('BULLISH') ? 'positive' : desk.verdict.includes('BEARISH') ? 'negative' : '';
    container.innerHTML = `<div class="research-layout animate-in"><div class="workspace-heading"><div><span class="eyebrow">MULTI-AGENT INTELLIGENCE</span><h1>AI Research Desk</h1><p>Brief terstruktur berbasis data internal, tanpa panggilan LLM otomatis.</p></div><button class="btn" data-page="market">Kembali ke market</button></div><div class="card research-hero"><div class="card-title">🤖 Research synthesis <span class="meta-tag cyan">Token efficient</span></div><div class="research-verdict ${verdictClass}">${desk.verdict}</div><div class="research-confidence">Confidence ${desk.confidence}% · ${new Date(desk.generatedAt).toLocaleString('id-ID')}</div><div class="research-riskline">${desk.risks.length ? '⚠️ ' + desk.risks.join(' · ') : '✅ Tidak ada risiko utama terdeteksi'}</div></div><div class="agent-grid">${desk.reports.map(r => `<article class="card agent-card"><div class="card-title">${r.agent}</div><div class="agent-verdict">${r.verdict} · ${r.confidence}%</div><ul>${r.findings.map(x => `<li>${x}</li>`).join('')}</ul><div class="agent-risks">${r.risks.map(x => `⚠ ${x}`).join('<br>')}</div></article>`).join('')}</div><div class="card"><small class="text-muted">${desk.disclaimer}</small></div></div>`;
    container.querySelectorAll('[data-page]').forEach(el => el.addEventListener('click', () => switchWorkspace(el.dataset.page)));
  } catch (err) { container.innerHTML = `<div class="empty-state negative">${err.message}</div>`; }
}

function renderFlowPage(container) {
  container.innerHTML = `<div class="flow-workspace animate-in"><div class="workspace-heading"><div><span class="eyebrow">CAPITAL INTELLIGENCE</span><h1>Money Flow Lab</h1><p>${displaySymbolCode(state.selectedSymbol)} · baca tekanan modal, mikrostruktur, dan fase Wyckoff dalam satu workspace.</p></div><button class="btn" data-page="market">Kembali ke Market Lab</button></div><div class="flow-context"><span class="flow-context-symbol">${displaySymbolCode(state.selectedSymbol)}</span><span>${state.analysis?.meta?.name || getAssetMeta(state.selectedSymbol).name || 'Instrumen aktif'}</span><span class="flow-context-time">${state.analysis?.date || 'Live snapshot'}</span></div><div id="flow-workspace-content"></div></div>`;
  container.querySelector('[data-page]')?.addEventListener('click', () => switchWorkspace('market'));
  renderCapitalFlowTab(container.querySelector('#flow-workspace-content'));
}

async function renderResearchTab(container) {
  container.innerHTML = '<div class="empty-state"><div class="loading-spinner"></div>Menjalankan Quant, Macro, News, dan Risk agents...</div>';
  try {
    const desk = await fetchResearchDesk(state.selectedSymbol);
    const verdictClass = desk.verdict.includes('BULLISH') ? 'positive' : desk.verdict.includes('BEARISH') ? 'negative' : '';
    container.innerHTML = `<div class="research-layout animate-in">
      <div class="card research-hero"><div class="card-title">🤖 AI Research Desk <span class="meta-tag cyan">Deterministic / Token Efficient</span></div>
        <div class="research-verdict ${verdictClass}">${desk.verdict}</div><div class="research-confidence">Confidence ${desk.confidence}% · ${new Date(desk.generatedAt).toLocaleString('id-ID')}</div>
        <div class="research-riskline">${desk.risks.length ? '⚠️ ' + desk.risks.join(' · ') : '✅ Tidak ada risiko utama terdeteksi'}</div></div>
      <div class="agent-grid">${desk.reports.map(r => `<article class="card agent-card"><div class="card-title">${r.agent}</div><div class="agent-verdict">${r.verdict} · ${r.confidence}%</div><ul>${r.findings.map(x => `<li>${x}</li>`).join('')}</ul><div class="agent-risks">${r.risks.map(x => `⚠ ${x}`).join('<br>')}</div></article>`).join('')}</div>
      <div class="card"><small class="text-muted">${desk.disclaimer}</small></div></div>`;
  } catch (err) { container.innerHTML = `<div class="empty-state negative">${err.message}</div>`; }
}

async function loadScreenerData() {
  const btn = document.getElementById('btn-screen');
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '⏳ Memindai Pasar...';
  }

  const market = document.getElementById('filter-market')?.value || state.activeMarket;
  const sector = document.getElementById('filter-sector')?.value || '';
  const filters = {
    signal: document.getElementById('filter-signal')?.value || '',
    rsiBelow: parseFloat(document.getElementById('filter-rsi')?.value) || null,
    bandarPhase: document.getElementById('filter-bandar')?.value || '',
    entryOnly: document.getElementById('filter-entry-only')?.checked || false,
    perspective: document.getElementById('filter-perspective')?.value || 'all',
  };

  const limit = market === 'all' ? 65 : 55;
  const serverRes = await fetchServerScreener(market, sector, limit);
  const rawItems = serverRes?.items || [];

  const filtered = filterStocks(rawItems, {
    ...filters,
    perspective: filters.perspective === 'all' ? null : filters.perspective,
  });

  state.screenerPerspective = filters.perspective || 'all';
  state.screenedStocks = sortByPerspective(
    filtered,
    filters.perspective === 'all' ? 'overall' : filters.perspective
  );

  if (btn) {
    btn.disabled = false;
    btn.innerHTML = '🔍 Jalankan Screener';
  }

  const results = document.getElementById('discover-results');
  results.hidden = false;
  renderScreenerTab(results);
  if (state.activePage === 'discover') results.scrollIntoView({block:'start'});
}

// ── Search Dropdown ──────────────────────────────────────────

function renderSearchResults(results, container) {
  const mBadge = { idx: 'IDX', crypto: 'CRYPTO', stablecoin: 'STABLE' };
  container.innerHTML = results.map(s => `
    <div class="search-item" data-symbol="${s.symbol}">
      <div>
        <div class="search-item-symbol">
          ${displaySymbolCode(s.symbol)}
          <span class="meta-tag" style="margin-left:6px;font-size:0.58rem">${mBadge[s.market] || 'ASSET'}</span>
        </div>
        <div class="search-item-name">${s.name}</div>
      </div>
      <div style="font-size:0.68rem;color:var(--text-muted)">${s.sector || ''}</div>
    </div>
  `).join('');
}

// ── Event Bindings ───────────────────────────────────────────

function bindEvents() {
  const searchInput = document.getElementById('search-input');
  const searchDropdown = document.getElementById('search-dropdown');

  let searchTimeout = null;
  searchInput?.addEventListener('input', (e) => {
    const query = e.target.value.trim();
    if (query.length < 1) {
      searchDropdown.classList.remove('active');
      return;
    }

    const qUp = query.toUpperCase();
    const localMatches = ALL_ASSETS.filter(s =>
      s.symbol.toUpperCase().includes(qUp) ||
      (s.code && s.code.toUpperCase().includes(qUp)) ||
      s.name.toUpperCase().includes(qUp)
    ).slice(0, 8);

    if (localMatches.length) {
      renderSearchResults(localMatches, searchDropdown);
      searchDropdown.classList.add('active');
    }

    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(async () => {
      const results = await searchStocks(query, 'all');
      if (results.length && searchInput.value.trim()) {
        renderSearchResults(results, searchDropdown);
        searchDropdown.classList.add('active');
      }
    }, 250);
  });

  searchInput?.addEventListener('blur', () => {
    setTimeout(() => searchDropdown?.classList.remove('active'), 220);
  });

  document.getElementById('filter-market')?.addEventListener('change', (e) => {
    state.screenerMarket = e.target.value;
    populateSectorDropdown(e.target.value);
  });

  document.getElementById('btn-toggle-lines')?.addEventListener('click', (e) => {
    state.showPriceLines = !state.showPriceLines;
    e.currentTarget.classList.toggle('active', state.showPriceLines);
    if (state.chartData?.data) updateChart(state.chartData.data);
  });

  document.addEventListener('click', (e) => {
    // Market switcher pills
    const marketBtn = e.target.closest('#market-switcher .market-pill');
    if (marketBtn) {
      setActiveMarket(marketBtn.dataset.market, true);
      return;
    }

    // Search result click
    const searchItem = e.target.closest('.search-item');
    if (searchItem) {
      const symbol = searchItem.dataset.symbol;
      loadStockData(symbol);
      switchTab('technical');
      if (searchInput) searchInput.value = '';
      searchDropdown?.classList.remove('active');
      return;
    }

    // Watchlist item click
    const watchlistItem = e.target.closest('.watchlist-item');
    if (watchlistItem) {
      loadStockData(watchlistItem.dataset.symbol);
      switchTab('technical');
      return;
    }

    // Chart range buttons (strictly only buttons with data-range!)
    const rangeBtn = e.target.closest('#chart-controls .chart-range-btn[data-range]');
    if (rangeBtn && rangeBtn.dataset.range) {
      document.querySelectorAll('#chart-controls .chart-range-btn[data-range]').forEach(b => b.classList.remove('active'));
      rangeBtn.classList.add('active');
      state.chartRange = rangeBtn.dataset.range;
      loadStockData(state.selectedSymbol);
      return;
    }

    // Main research tabs
    const tabBtn = e.target.closest('.tab-btn');
    if (tabBtn && tabBtn.dataset.tab) {
      switchTab(tabBtn.dataset.tab);
      return;
    }

    // Screener row click (exclude RRG or Stablecoin rows which have their own handlers)
    const tableRow = e.target.closest('.screener-table tbody tr[data-symbol]');
    if (tableRow && tableRow.dataset.symbol) {
      loadStockData(tableRow.dataset.symbol);
      switchTab('technical');
    }
  });

  document.getElementById('btn-refresh')?.addEventListener('click', () => {
    clearClientCache();
    loadStockData(state.selectedSymbol);
    const wlSyms = getAssetsByMarket(state.activeMarket).slice(0, 18).map(s => s.symbol);
    loadWatchlistPrices(wlSyms);
    syncMacroAndGlobal(false);
  });

  document.getElementById('btn-screen')?.addEventListener('click', () => {
    loadScreenerData();
  });

  document.querySelectorAll('.workspace-btn, .mobile-bottom-nav button').forEach(btn => {
    btn.addEventListener('click', () => switchWorkspace(btn.dataset.page));
  });
  document.getElementById('btn-logout')?.addEventListener('click', async () => {
    await logoutAccount();
    window.location.reload();
  });
}

function updateWatchlistActive(symbol) {
  document.querySelectorAll('.watchlist-item').forEach(el => {
    el.classList.toggle('active', el.dataset.symbol === symbol);
  });
}

function getColorClass(value, low, high) {
  if (value === null || value === undefined) return '';
  if (value <= low) return 'positive';
  if (value >= high) return 'negative';
  return '';
}

if ('serviceWorker' in navigator && import.meta.env.PROD && !isTauriRuntime()) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(err => console.warn('Service worker registration failed:', err.message));
  });
}

init();
