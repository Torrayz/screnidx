// ============================================================
//  api.js — Multi-Market Data Client (IDX • Crypto • Stablecoins • Macro)
// ============================================================

const ANDROID_DEFAULT_API_BASE = 'https://nato-wayne-early-filme.trycloudflare.com/api';
const DEFAULT_API_BASE = (
    import.meta.env.VITE_API_BASE
    || (typeof window !== 'undefined' && window.__TAURI_INTERNALS__ ? ANDROID_DEFAULT_API_BASE : '/api')
).replace(/\/+$/, '');
const API_BASE_KEY = 'nq_api_base';
const TOKEN_KEY = 'nq_token';
let memoryToken = null;
let tokenLoaded = false;

export function isTauriRuntime() {
    return typeof window !== 'undefined' && Boolean(window.__TAURI_INTERNALS__);
}

export function getApiBaseUrl() {
    try {
        const saved = localStorage.getItem(API_BASE_KEY);
        if (saved) return saved.replace(/\/+$/, '');
    } catch { /* ignore storage errors */ }
    return DEFAULT_API_BASE;
}

export function setApiBaseUrl(url) {
    const clean = String(url || '').trim().replace(/\/+$/, '');
    try {
        if (clean && clean !== DEFAULT_API_BASE) localStorage.setItem(API_BASE_KEY, clean);
        else localStorage.removeItem(API_BASE_KEY);
    } catch { /* ignore storage errors */ }
    backendAvailable = null;
    cache.clear();
    return getApiBaseUrl();
}

async function tauriInvoke(cmd, args) {
    if (!isTauriRuntime()) return null;
    try {
        const mod = await import('@tauri-apps/api/core');
        return await mod.invoke(cmd, args);
    } catch (err) {
        console.warn(`Tauri command ${cmd} failed:`, err);
        return null;
    }
}

export async function getAuthToken() {
    if (tokenLoaded) return memoryToken;
    let token = null;
    if (isTauriRuntime()) token = await tauriInvoke('load_token');
    if (!token) {
        try { token = localStorage.getItem(TOKEN_KEY); } catch { /* ignore */ }
    }
    memoryToken = token || null;
    tokenLoaded = true;
    return memoryToken;
}

export async function setAuthToken(token) {
    memoryToken = token || null;
    tokenLoaded = true;
    try {
        if (token) localStorage.setItem(TOKEN_KEY, token);
        else localStorage.removeItem(TOKEN_KEY);
    } catch { /* ignore */ }
    if (isTauriRuntime()) {
        if (token) await tauriInvoke('save_token', { token });
        else await tauriInvoke('clear_token');
    }
}

async function apiFetch(path, options = {}) {
    const base = getApiBaseUrl();
    const url = /^https?:\/\//i.test(path) ? path : `${base}${path}`;
    const headers = new Headers(options.headers || {});
    const token = await getAuthToken();
    if (token && !headers.has('Authorization')) headers.set('Authorization', `Bearer ${token}`);
    return fetch(url, { credentials: 'same-origin', ...options, headers });
}

export async function fetchAuthStatus() {
    try {
        const res = await apiFetch('/auth/status');
        if (!res.ok) return { setupRequired: false, authenticated: false, error: `HTTP ${res.status}` };
        return await res.json();
    } catch (err) {
        return { setupRequired: false, authenticated: false, error: err.message || 'Server API tidak dapat dihubungi' };
    }
}

async function persistAuthResponse(res, fallbackMessage) {
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || fallbackMessage);
    if (data.token) await setAuthToken(data.token);
    return data;
}

export async function setupAccount(username, password) {
    const res = await apiFetch('/auth/setup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
    });
    return persistAuthResponse(res, 'Setup akun gagal');
}

export async function loginAccount(username, password) {
    const res = await apiFetch('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
    });
    return persistAuthResponse(res, 'Login gagal');
}

export async function logoutAccount() {
    try {
        await apiFetch('/auth/logout', { method: 'POST' });
    } finally {
        await setAuthToken(null);
    }
}

const FALLBACK_IDX = [
    { symbol: 'BBCA.JK', code: 'BBCA', name: 'Bank Central Asia Tbk', sector: 'Finance', market: 'idx', currency: 'IDR' },
    { symbol: 'BBRI.JK', code: 'BBRI', name: 'Bank Rakyat Indonesia Tbk', sector: 'Finance', market: 'idx', currency: 'IDR' },
    { symbol: 'BMRI.JK', code: 'BMRI', name: 'Bank Mandiri (Persero) Tbk', sector: 'Finance', market: 'idx', currency: 'IDR' },
    { symbol: 'BBNI.JK', code: 'BBNI', name: 'Bank Negara Indonesia Tbk', sector: 'Finance', market: 'idx', currency: 'IDR' },
    { symbol: 'BRIS.JK', code: 'BRIS', name: 'Bank Syariah Indonesia Tbk', sector: 'Finance', market: 'idx', currency: 'IDR' },
    { symbol: 'TLKM.JK', code: 'TLKM', name: 'Telkom Indonesia (Persero) Tbk', sector: 'Telekomunikasi', market: 'idx', currency: 'IDR' },
    { symbol: 'ASII.JK', code: 'ASII', name: 'Astra International Tbk', sector: 'Otomotif & Konglomerasi', market: 'idx', currency: 'IDR' },
    { symbol: 'ADRO.JK', code: 'ADRO', name: 'Alamtri Resources Indonesia Tbk', sector: 'Energy', market: 'idx', currency: 'IDR' },
    { symbol: 'AMMN.JK', code: 'AMMN', name: 'Amman Mineral Internasional Tbk', sector: 'Basic Materials & Mining', market: 'idx', currency: 'IDR' },
    { symbol: 'ANTM.JK', code: 'ANTM', name: 'Aneka Tambang Tbk', sector: 'Basic Materials & Mining', market: 'idx', currency: 'IDR' },
    { symbol: 'BREN.JK', code: 'BREN', name: 'Barito Renewables Energy Tbk', sector: 'Infrastruktur & Energi Baru', market: 'idx', currency: 'IDR' },
    { symbol: 'ICBP.JK', code: 'ICBP', name: 'Indofood CBP Sukses Makmur Tbk', sector: 'Consumer Non-Cyclicals', market: 'idx', currency: 'IDR' },
    { symbol: 'AMRT.JK', code: 'AMRT', name: 'Sumber Alfaria Trijaya Tbk', sector: 'Consumer Non-Cyclicals', market: 'idx', currency: 'IDR' },
    { symbol: 'KLBF.JK', code: 'KLBF', name: 'Kalbe Farma Tbk', sector: 'Healthcare & Farmasi', market: 'idx', currency: 'IDR' },
    { symbol: 'GOTO.JK', code: 'GOTO', name: 'GoTo Gojek Tokopedia Tbk', sector: 'Technology', market: 'idx', currency: 'IDR' },
];

const FALLBACK_CRYPTO = [
    { symbol: 'BTC-USD', code: 'BTC', name: 'Bitcoin', sector: 'Layer 1 / Store of Value', market: 'crypto', currency: 'USD' },
    { symbol: 'ETH-USD', code: 'ETH', name: 'Ethereum', sector: 'Layer 1 / Smart Contract', market: 'crypto', currency: 'USD' },
    { symbol: 'SOL-USD', code: 'SOL', name: 'Solana', sector: 'Layer 1 High-Speed', market: 'crypto', currency: 'USD' },
    { symbol: 'BNB-USD', code: 'BNB', name: 'BNB', sector: 'Exchange & Layer 1', market: 'crypto', currency: 'USD' },
    { symbol: 'XRP-USD', code: 'XRP', name: 'XRP', sector: 'Global Settlement', market: 'crypto', currency: 'USD' },
    { symbol: 'DOGE-USD', code: 'DOGE', name: 'Dogecoin', sector: 'PoW / Liquid Momentum', market: 'crypto', currency: 'USD' },
    { symbol: 'ADA-USD', code: 'ADA', name: 'Cardano', sector: 'Layer 1', market: 'crypto', currency: 'USD' },
    { symbol: 'TRX-USD', code: 'TRX', name: 'TRON', sector: 'Stablecoin Settlement L1', market: 'crypto', currency: 'USD' },
    { symbol: 'AVAX-USD', code: 'AVAX', name: 'Avalanche', sector: 'Layer 1 Subnets', market: 'crypto', currency: 'USD' },
    { symbol: 'LINK-USD', code: 'LINK', name: 'Chainlink', sector: 'Oracle & RWA Infra', market: 'crypto', currency: 'USD' },
    { symbol: 'SUI-USD', code: 'SUI', name: 'Sui', sector: 'Layer 1 High-Speed', market: 'crypto', currency: 'USD' },
    { symbol: 'TON-USD', code: 'TON', name: 'Toncoin', sector: 'Layer 1 Ecosystem', market: 'crypto', currency: 'USD' },
];

const FALLBACK_STABLES = [
    { symbol: 'USDT-USD', code: 'USDT', name: 'Tether USDt', sector: 'Fiat-Backed USD (Tier 1)', market: 'stablecoin', currency: 'USD', pegTarget: 1.0 },
    { symbol: 'USDC-USD', code: 'USDC', name: 'USD Coin (Circle)', sector: 'Fiat-Backed USD (Tier 1)', market: 'stablecoin', currency: 'USD', pegTarget: 1.0 },
    { symbol: 'FDUSD-USD', code: 'FDUSD', name: 'First Digital USD', sector: 'Fiat-Backed USD (Asia)', market: 'stablecoin', currency: 'USD', pegTarget: 1.0 },
    { symbol: 'DAI-USD', code: 'DAI', name: 'MakerDAO / Sky DAI', sector: 'Decentralized Stablecoin', market: 'stablecoin', currency: 'USD', pegTarget: 1.0 },
    { symbol: 'USDE-USD', code: 'USDE', name: 'Ethena USDe', sector: 'Synthetic Yield Dollar', market: 'stablecoin', currency: 'USD', pegTarget: 1.0 },
    { symbol: 'PYUSD-USD', code: 'PYUSD', name: 'PayPal USD', sector: 'Fintech Regulated USD', market: 'stablecoin', currency: 'USD', pegTarget: 1.0 },
    { symbol: 'EURC-USD', code: 'EURC', name: 'Euro Coin / EUR Reference', sector: 'FX Stablecoin (EUR)', market: 'stablecoin', currency: 'USD', pegTarget: null },
    { symbol: 'PAXG-USD', code: 'PAXG', name: 'Paxos Gold (Tokenized XAU)', sector: 'Commodity-Backed Safe Haven', market: 'stablecoin', currency: 'USD', pegTarget: null },
];

export let IDX_STOCKS = [...FALLBACK_IDX];
export let CRYPTO_ASSETS = [...FALLBACK_CRYPTO];
export let STABLECOIN_ASSETS = [...FALLBACK_STABLES];
export let ALL_ASSETS = [...IDX_STOCKS, ...CRYPTO_ASSETS, ...STABLECOIN_ASSETS];
export let SECTORS = [...new Set(IDX_STOCKS.map(s => s.sector))];
export let LIVE_USD_IDR = 16250;

let backendAvailable = null;

const cache = new Map();
const CACHE_TTL = 25_000;

function getCached(key, ttl = CACHE_TTL) {
    const entry = cache.get(key);
    if (entry && Date.now() - entry.ts < ttl) return entry.data;
    return null;
}
function setCache(key, data) {
    cache.set(key, { data, ts: Date.now() });
}

export function clearClientCache() {
    cache.clear();
}

async function checkBackend() {
    if (backendAvailable !== null) return backendAvailable;
    try {
        const res = await apiFetch('/health', { signal: AbortSignal.timeout(4000) });
        if (res.ok) {
            const j = await res.json();
            if (j.usdIdrRate) LIVE_USD_IDR = j.usdIdrRate;
            backendAvailable = true;
        } else {
            backendAvailable = false;
        }
    } catch {
        backendAvailable = false;
    }
    return backendAvailable;
}

export async function loadUniverses() {
    if (!(await checkBackend())) return;
    try {
        const res = await apiFetch('/universes?market=all');
        if (!res.ok) return;
        const data = await res.json();
        if (data.usdIdrRate) LIVE_USD_IDR = data.usdIdrRate;
        if (Array.isArray(data.assets) && data.assets.length > 0) {
            ALL_ASSETS = data.assets;
            IDX_STOCKS = data.assets.filter(a => a.market === 'idx');
            CRYPTO_ASSETS = data.assets.filter(a => a.market === 'crypto');
            STABLECOIN_ASSETS = data.assets.filter(a => a.market === 'stablecoin');
            SECTORS = [...new Set(IDX_STOCKS.map(s => s.sector))].sort();
        }
    } catch (e) {
        console.warn('Universe load warning:', e);
    }
}

export async function loadIDXStocks() {
    return loadUniverses();
}

export function getAssetsByMarket(market = 'idx') {
    if (market === 'crypto') return CRYPTO_ASSETS;
    if (market === 'stablecoin') return STABLECOIN_ASSETS;
    if (market === 'all') return ALL_ASSETS;
    return IDX_STOCKS;
}

export function getSectorsByMarket(market = 'idx') {
    const list = getAssetsByMarket(market);
    return [...new Set(list.map(a => a.sector))].sort();
}

export function getAssetMeta(symbol) {
    if (!symbol) return { symbol: '', code: '', market: 'idx', currency: 'IDR', name: '' };
    const found = ALL_ASSETS.find(a => a.symbol === symbol);
    if (found) return found;
    if (symbol.endsWith('-USD')) {
        return {
            symbol,
            code: symbol.replace('-USD', ''),
            name: symbol.replace('-USD', ''),
            sector: 'Digital Asset',
            market: 'crypto',
            currency: 'USD',
        };
    }
    return {
        symbol,
        code: symbol.replace('.JK', ''),
        name: symbol.replace('.JK', ''),
        sector: 'IDX Equity',
        market: 'idx',
        currency: 'IDR',
    };
}

export function displaySymbolCode(symbol) {
    if (!symbol) return '—';
    return symbol.replace('.JK', '').replace('-USD', '');
}

/**
 * Search across IDX, Crypto, and Stablecoins
 */
export async function searchStocks(query, market = 'all') {
    if (!query || query.length < 1) return [];
    const q = query.toUpperCase().trim();
    const pool = market === 'all' ? ALL_ASSETS : getAssetsByMarket(market);

    const localResults = pool.filter(s =>
        s.symbol.toUpperCase().includes(q) ||
        (s.code && s.code.toUpperCase().includes(q)) ||
        s.name.toUpperCase().includes(q) ||
        s.sector.toUpperCase().includes(q)
    ).slice(0, 12);

    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/search?q=${encodeURIComponent(query)}&market=${encodeURIComponent(market)}`);
            if (res.ok) {
                const data = await res.json();
                const seen = new Set(localResults.map(s => s.symbol));
                const merged = [...localResults];
                for (const r of (data.quotes || [])) {
                    if (!seen.has(r.symbol)) {
                        seen.add(r.symbol);
                        merged.push(r);
                    }
                }
                return merged.slice(0, 16);
            }
        } catch {
            // ignore
        }
    }
    return localResults;
}

/**
 * Fetch OHLCV chart data
 */
export async function fetchChartData(symbol, range = '6mo', interval = '1d') {
    const cacheKey = `chart_${symbol}_${range}_${interval}`;
    const cached = getCached(cacheKey);
    if (cached) return cached;

    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/chart/${encodeURIComponent(symbol)}?range=${range}&interval=${interval}`);
            if (res.ok) {
                const json = await res.json();
                const result = json.chart?.result?.[0];
                if (result) {
                    const timestamps = result.timestamp || [];
                    const quote = result.indicators?.quote?.[0] || {};
                    const adjClose = result.indicators?.adjclose?.[0]?.adjclose || quote.close || [];

                    const data = timestamps.map((t, i) => ({
                        time: t,
                        date: new Date(t * 1000).toISOString().split('T')[0],
                        open: quote.open?.[i] ?? 0,
                        high: quote.high?.[i] ?? 0,
                        low: quote.low?.[i] ?? 0,
                        close: quote.close?.[i] ?? 0,
                        volume: quote.volume?.[i] ?? 0,
                        takerBuyVolume: quote.takerBuyVolume?.[i] ?? null,
                        adjClose: adjClose[i] ?? quote.close?.[i] ?? 0,
                    })).filter(d => d.open && d.high && d.low && d.close);

                    const meta = result.meta || {};
                    if (meta.usdIdrRate) LIVE_USD_IDR = meta.usdIdrRate;
                    const output = {
                        symbol: meta.symbol || symbol,
                        name: meta.name || symbol,
                        sector: meta.sector || '',
                        market: meta.market || getAssetMeta(symbol).market,
                        currency: meta.currency || getAssetMeta(symbol).currency,
                        exchangeName: meta.exchangeName || 'JKT',
                        regularMarketPrice: meta.regularMarketPrice || 0,
                        previousClose: meta.previousClose || 0,
                        data,
                        isDemo: false,
                    };
                    setCache(cacheKey, output);
                    return output;
                }
            }
        } catch (err) {
            console.warn(`Chart fetch failed for ${symbol}:`, err.message);
        }
    }
    return null;
}

export async function fetchQuote(symbol) {
    const cacheKey = `quote_${symbol}`;
    const cached = getCached(cacheKey);
    if (cached) return cached;

    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/quote?symbols=${encodeURIComponent(symbol)}`);
            if (res.ok) {
                const json = await res.json();
                if (json.usdIdrRate) LIVE_USD_IDR = json.usdIdrRate;
                const q = json.quoteResponse?.result?.[0];
                if (q) {
                    const output = {
                        symbol: q.symbol,
                        name: q.shortName || q.longName || symbol,
                        market: q.market || getAssetMeta(symbol).market,
                        sector: q.sector || '',
                        currency: q.currency || getAssetMeta(symbol).currency,
                        price: q.regularMarketPrice || 0,
                        priceIdr: q.priceIdr || 0,
                        change: q.regularMarketChange || 0,
                        changePercent: q.regularMarketChangePercent || 0,
                        volume: q.regularMarketVolume || 0,
                        high: q.regularMarketDayHigh || 0,
                        low: q.regularMarketDayLow || 0,
                        open: q.regularMarketOpen || 0,
                        previousClose: q.regularMarketPreviousClose || 0,
                        pegDeviationBps: q.pegDeviationBps ?? null,
                        isDemo: false,
                    };
                    setCache(cacheKey, output);
                    return output;
                }
            }
        } catch (err) {
            console.warn(`Quote fetch failed for ${symbol}:`, err.message);
        }
    }
    return null;
}

export async function fetchMultipleQuotes(symbols) {
    if (!symbols || symbols.length === 0) return [];
    const cacheKey = `multi_${symbols.join(',')}`;
    const cached = getCached(cacheKey);
    if (cached) return cached;

    if (await checkBackend()) {
        try {
            const batches = [];
            for (let i = 0; i < symbols.length; i += 20) {
                batches.push(symbols.slice(i, i + 20));
            }
            const batchResults = await Promise.allSettled(
                batches.map(batch =>
                    apiFetch(`/quote?symbols=${encodeURIComponent(batch.join(','))}`)
                        .then(r => r.ok ? r.json() : null)
                )
            );
            const allQuotes = [];
            for (const result of batchResults) {
                if (result.status !== 'fulfilled' || !result.value) continue;
                if (result.value.usdIdrRate) LIVE_USD_IDR = result.value.usdIdrRate;
                const results = result.value.quoteResponse?.result || [];
                allQuotes.push(...results.map(q => ({
                    symbol: q.symbol,
                    name: q.shortName || q.longName || q.symbol,
                    market: q.market || getAssetMeta(q.symbol).market,
                    currency: q.currency || getAssetMeta(q.symbol).currency,
                    price: q.regularMarketPrice || 0,
                    priceIdr: q.priceIdr || 0,
                    change: q.regularMarketChange || 0,
                    changePercent: q.regularMarketChangePercent || 0,
                    volume: q.regularMarketVolume || 0,
                    high: q.regularMarketDayHigh || 0,
                    low: q.regularMarketDayLow || 0,
                    open: q.regularMarketOpen || 0,
                    previousClose: q.regularMarketPreviousClose || 0,
                    pegDeviationBps: q.pegDeviationBps ?? null,
                })));
            }
            if (allQuotes.length > 0) {
                setCache(cacheKey, allQuotes);
                return allQuotes;
            }
        } catch (err) {
            console.warn('Multi-quote fetch failed:', err.message);
        }
    }
    return [];
}

export async function fetchAnalysis(symbol, period = '6mo') {
    const cacheKey = `analysis_v4_${symbol}_${period}`;
    const cached = getCached(cacheKey, 35_000);
    if (cached) return cached;

    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/analyze/${encodeURIComponent(symbol)}?period=${period}`);
            if (res.ok) {
                const data = await res.json();
                if (data.usdIdrRate) LIVE_USD_IDR = data.usdIdrRate;
                setCache(cacheKey, data);
                return data;
            }
        } catch (err) {
            console.warn(`Analysis fetch failed for ${symbol}:`, err.message);
        }
    }
    return null;
}

export async function fetchServerScreener(market = 'idx', sector = '', limit = 45) {
    const cacheKey = `screener_v4_${market}_${sector}_${limit}`;
    const cached = getCached(cacheKey, 45_000);
    if (cached) return cached;

    if (await checkBackend()) {
        try {
            const url = `/screener?market=${encodeURIComponent(market)}&sector=${encodeURIComponent(sector)}&limit=${limit}`;
            const res = await apiFetch(url);
            if (res.ok) {
                const data = await res.json();
                if (data.usdIdrRate) LIVE_USD_IDR = data.usdIdrRate;
                setCache(cacheKey, data);
                return data;
            }
        } catch (err) {
            console.warn('Server screener failed:', err.message);
        }
    }
    return null;
}

export async function fetchStablecoinOverview() {
    const cached = getCached('stablecoins_overview', 60_000);
    if (cached) return cached;
    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/stablecoins/overview`);
            if (res.ok) {
                const data = await res.json();
                setCache('stablecoins_overview', data);
                return data;
            }
        } catch (err) {
            console.warn('Stablecoin overview failed:', err.message);
        }
    }
    return null;
}

export async function fetchMacroOverview() {
    const cached = getCached('macro_overview', 60_000);
    if (cached) return cached;
    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/macro/overview`);
            if (res.ok) {
                const data = await res.json();
                setCache('macro_overview', data);
                return data;
            }
        } catch (err) {
            console.warn('Macro overview failed:', err.message);
        }
    }
    return null;
}

export async function fetchMarketNews(category = 'all', symbol = '') {
    const cacheKey = `news_${category}_${symbol}`;
    const cached = getCached(cacheKey, 60_000);
    if (cached) return cached;
    if (await checkBackend()) {
        try {
            const q = symbol ? `&symbol=${encodeURIComponent(symbol)}` : '';
            const res = await apiFetch(`/news?category=${encodeURIComponent(category)}${q}`);
            if (res.ok) {
                const data = await res.json();
                setCache(cacheKey, data);
                return data;
            }
        } catch (err) {
            console.warn('News fetch failed:', err.message);
        }
    }
    return null;
}

export async function fetchMethodology() {
    const cached = getCached('methodology_catalog', 300_000);
    if (cached) return cached;
    if (await checkBackend()) {
        try {
            const res = await apiFetch(`/methodology`);
            if (res.ok) {
                const data = await res.json();
                setCache('methodology_catalog', data);
                return data;
            }
        } catch {
            // ignore
        }
    }
    return null;
}

export async function fetchPaperPortfolios() {
    const res = await apiFetch('/paper/portfolios');
    if (!res.ok) throw new Error('Gagal memuat portfolio paper');
    return res.json();
}

export async function fetchPaperPortfolio(id) {
    const res = await apiFetch(`/paper/portfolios/${id}`);
    if (!res.ok) throw new Error('Gagal memuat detail portfolio');
    return res.json();
}

export async function fetchPaperTrades(id) {
    const res = await apiFetch(`/paper/portfolios/${id}/trades`);
    if (!res.ok) throw new Error('Gagal memuat riwayat transaksi');
    return res.json();
}

export async function fetchPaperOrders(id) {
    const res = await apiFetch(`/paper/portfolios/${id}/orders`);
    if (!res.ok) throw new Error('Gagal memuat pending orders');
    return res.json();
}

export async function cancelPaperOrder(portfolioId, orderId) {
    const res = await apiFetch(`/paper/portfolios/${portfolioId}/orders/${orderId}`, { method: 'DELETE' });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal membatalkan order');
    return data;
}

export async function createPaperPortfolio(name, initialCash, market = 'idx') {
    const res = await apiFetch('/paper/portfolios', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, initialCash, market }),
    });
    if (!res.ok) throw new Error((await res.json()).detail || 'Gagal membuat portfolio');
    return res.json();
}

export async function submitPaperOrder(portfolioId, order) {
    const res = await apiFetch(`/paper/portfolios/${portfolioId}/orders`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(order),
    });
    if (!res.ok) throw new Error((await res.json()).detail || 'Order virtual ditolak');
    return res.json();
}

export async function fetchResearchDesk(symbol, period = '6mo') {
    const res = await apiFetch(`/research/${encodeURIComponent(symbol)}?period=${period}`);
    if (!res.ok) throw new Error((await res.json()).detail || 'Research desk gagal');
    return res.json();
}

// ── Precision Asset-Class-Aware Formatters ───────────────────

export function formatIDR(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
    const v = Number(value);
    if (Math.abs(v) >= 1e12) return `Rp${(v / 1e12).toFixed(2)}T`;
    if (Math.abs(v) >= 1e9) return `Rp${(v / 1e9).toFixed(2)}M`;
    if (Math.abs(v) >= 1e7) return `Rp${(v / 1e6).toFixed(1)}Jt`;
    return `Rp${Math.round(v).toLocaleString('id-ID')}`;
}

export function formatAssetPrice(value, currency = 'IDR', market = 'idx') {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
    const v = Number(value);
    if (currency === 'IDR' || market === 'idx') {
        return `Rp${Math.round(v).toLocaleString('id-ID')}`;
    }
    if (market === 'stablecoin' && v < 10) {
        return `$${v.toFixed(5)}`;
    }
    if (v >= 1000) {
        return `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }
    if (v >= 10) {
        return `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 3 })}`;
    }
    if (v >= 0.5) {
        return `$${v.toFixed(4)}`;
    }
    return `$${v.toFixed(6)}`;
}

export function formatAssetDelta(change, currency = 'IDR', market = 'idx') {
    if (change === null || change === undefined || !Number.isFinite(Number(change))) return '0';
    const v = Math.abs(Number(change));
    if (currency === 'IDR' || market === 'idx') {
        return `Rp${Math.round(v).toLocaleString('id-ID')}`;
    }
    if (market === 'stablecoin' && v < 1) {
        return `$${v.toFixed(5)}`;
    }
    if (v >= 100) return `$${v.toFixed(2)}`;
    if (v >= 1) return `$${v.toFixed(3)}`;
    return `$${v.toFixed(5)}`;
}

export function formatMoneyCompact(value, currency = 'USD', signed = false) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
    const v = Number(value);
    const abs = Math.abs(v);
    const sign = signed ? (v > 0 ? '+' : v < 0 ? '-' : '') : (v < 0 ? '-' : '');
    if (currency === 'IDR') {
        if (abs >= 1e12) return `${sign}Rp${(abs / 1e12).toFixed(2)}T`;
        if (abs >= 1e9) return `${sign}Rp${(abs / 1e9).toFixed(2)}M`;
        if (abs >= 1e6) return `${sign}Rp${(abs / 1e6).toFixed(1)}Jt`;
        return `${sign}Rp${Math.round(abs).toLocaleString('id-ID')}`;
    }
    if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
    if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
    if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(2)}M`;
    if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(1)}K`;
    return `${sign}$${abs.toFixed(2)}`;
}

export function formatVolume(vol) {
    if (vol === null || vol === undefined || !Number.isFinite(Number(vol))) return '—';
    const v = Number(vol);
    if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
    if (v >= 1e6) return `${(v / 1e6).toFixed(2)}M`;
    if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
    return Math.round(v).toString();
}
