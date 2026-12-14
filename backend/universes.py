"""
backend/universes.py — Multi-Market Asset Universes & Microstructure Rules
==========================================================================
Covers:
1. IDX Equities (Saham Indonesia) + Official BEI Fraksi Harga (SK Kep-00023/BEI/04-2016)
2. Top-Tier Global Crypto Assets (Spot + Perpetual Derivatives mapping)
3. Top-Tier Global Stablecoins & Pegged Safe-Haven Assets (DefiLlama + Spot Peg mapping)
4. Cross-Asset Macro Benchmarks (IHSG, USD/IDR, DXY, US10Y, VIX, Gold, S&P 500)
"""

from __future__ import annotations

SECTOR_MAP: dict[str, list[str]] = {
    "Finance": [
        "BBCA", "BBRI", "BMRI", "BBNI", "BRIS", "ARTO", "BNGA", "BDMN",
        "MEGA", "BTPS", "NISP", "BBTN", "BJTM", "BJBR", "PNBN",
    ],
    "Energy": [
        "ADRO", "PTBA", "ITMG", "PGAS", "MEDC", "AKRA", "PGEO", "CUAN",
        "HRUM", "BUMI", "ELSA", "RAJA", "INDY", "MBAP", "DSSA",
    ],
    "Basic Materials & Mining": [
        "AMMN", "ANTM", "INCO", "MDKA", "TPIA", "BRPT", "TINS", "MBMA",
        "NCKL", "ESSA", "INKP", "TKIM", "SMGR", "INTP",
    ],
    "Infrastruktur & Energi Baru": [
        "BREN", "JSMR", "TOWR", "TBIG", "MTEL", "PTPP", "ADHI", "WIKA", "WTON",
    ],
    "Telekomunikasi": [
        "TLKM", "ISAT", "EXCL",
    ],
    "Consumer Non-Cyclicals": [
        "ICBP", "INDF", "MYOR", "AMRT", "UNVR", "ULTJ", "CLEO", "CPIN",
        "JPFA", "AALI", "LSIP", "HMSP", "GGRM", "CMRY",
    ],
    "Retail & Consumer Cyclicals": [
        "MAPI", "MAPA", "ACES", "ERAA", "MIDI", "LPPF", "SCMA", "MNCN",
    ],
    "Healthcare & Farmasi": [
        "KLBF", "SIDO", "MIKA", "HEAL", "SILO", "TSPC", "DVLA", "KAEF",
    ],
    "Otomotif & Konglomerasi": [
        "ASII", "AUTO", "SMSM", "GJTL", "UNTR",
    ],
    "Technology": [
        "GOTO", "EMTK", "BUKA", "DCII", "MTDL",
    ],
    "Property": [
        "BSDE", "CTRA", "PWON", "SMRA", "DMAS", "MKPI", "LPKR",
    ],
    "Transportation & Logistics": [
        "BIRD", "ASSA", "SMDR", "TMAS", "GIAA",
    ],
}

STOCK_NAMES: dict[str, str] = {
    "BBCA": "Bank Central Asia Tbk",
    "BBRI": "Bank Rakyat Indonesia Tbk",
    "BMRI": "Bank Mandiri (Persero) Tbk",
    "BBNI": "Bank Negara Indonesia Tbk",
    "BRIS": "Bank Syariah Indonesia Tbk",
    "ARTO": "Bank Jago Tbk",
    "BNGA": "Bank CIMB Niaga Tbk",
    "BDMN": "Bank Danamon Indonesia Tbk",
    "MEGA": "Bank Mega Tbk",
    "BTPS": "Bank BTPN Syariah Tbk",
    "NISP": "Bank OCBC NISP Tbk",
    "BBTN": "Bank Tabungan Negara Tbk",
    "BJTM": "BPD Jawa Timur Tbk",
    "BJBR": "BPD Jawa Barat & Banten Tbk",
    "PNBN": "Bank Pan Indonesia Tbk",
    "ADRO": "Alamtri Resources Indonesia Tbk",
    "PTBA": "Bukit Asam Tbk",
    "ITMG": "Indo Tambangraya Megah Tbk",
    "PGAS": "Perusahaan Gas Negara Tbk",
    "MEDC": "Medco Energi Internasional Tbk",
    "AKRA": "AKR Corporindo Tbk",
    "PGEO": "Pertamina Geothermal Energy Tbk",
    "CUAN": "Petrindo Jaya Kreasi Tbk",
    "HRUM": "Harum Energy Tbk",
    "BUMI": "Bumi Resources Tbk",
    "ELSA": "Elnusa Tbk",
    "RAJA": "Rukun Raharja Tbk",
    "INDY": "Indika Energy Tbk",
    "MBAP": "Mitrabara Adiperdana Tbk",
    "DSSA": "Dian Swastika Sentosa Tbk",
    "AMMN": "Amman Mineral Internasional Tbk",
    "ANTM": "Aneka Tambang Tbk",
    "INCO": "Vale Indonesia Tbk",
    "MDKA": "Merdeka Copper Gold Tbk",
    "TPIA": "Chandra Asri Pacific Tbk",
    "BRPT": "Barito Pacific Tbk",
    "TINS": "Timah Tbk",
    "MBMA": "Merdeka Battery Materials Tbk",
    "NCKL": "Trimegah Bangun Persada Tbk",
    "ESSA": "ESSA Industries Indonesia Tbk",
    "INKP": "Indah Kiat Pulp & Paper Tbk",
    "TKIM": "Pabrik Kertas Tjiwi Kimia Tbk",
    "SMGR": "Semen Indonesia (Persero) Tbk",
    "INTP": "Indocement Tunggal Prakarsa Tbk",
    "BREN": "Barito Renewables Energy Tbk",
    "JSMR": "Jasa Marga (Persero) Tbk",
    "TOWR": "Sarana Menara Nusantara Tbk",
    "TBIG": "Tower Bersama Infrastructure Tbk",
    "MTEL": "Dayamitra Telekomunikasi Tbk",
    "PTPP": "PP (Persero) Tbk",
    "ADHI": "Adhi Karya (Persero) Tbk",
    "WIKA": "Wijaya Karya (Persero) Tbk",
    "WTON": "Wijaya Karya Beton Tbk",
    "TLKM": "Telkom Indonesia (Persero) Tbk",
    "ISAT": "Indosat Ooredoo Hutchison Tbk",
    "EXCL": "XLSmart Telecom Sejahtera Tbk",
    "ICBP": "Indofood CBP Sukses Makmur Tbk",
    "INDF": "Indofood Sukses Makmur Tbk",
    "MYOR": "Mayora Indah Tbk",
    "AMRT": "Sumber Alfaria Trijaya Tbk",
    "UNVR": "Unilever Indonesia Tbk",
    "ULTJ": "Ultra Jaya Milk Industry Tbk",
    "CLEO": "Sariguna Primatirta Tbk",
    "CPIN": "Charoen Pokphand Indonesia Tbk",
    "JPFA": "Japfa Comfeed Indonesia Tbk",
    "AALI": "Astra Agro Lestari Tbk",
    "LSIP": "PP London Sumatra Indonesia Tbk",
    "HMSP": "HM Sampoerna Tbk",
    "GGRM": "Gudang Garam Tbk",
    "CMRY": "Cisarua Mountain Dairy Tbk",
    "MAPI": "Mitra Adiperkasa Tbk",
    "MAPA": "Map Aktif Adiperkasa Tbk",
    "ACES": "Aspirasi Hidup Indonesia Tbk",
    "ERAA": "Erajaya Swasembada Tbk",
    "MIDI": "Midi Utama Indonesia Tbk",
    "LPPF": "Matahari Department Store Tbk",
    "SCMA": "Surya Citra Media Tbk",
    "MNCN": "Media Nusantara Citra Tbk",
    "KLBF": "Kalbe Farma Tbk",
    "SIDO": "Industri Jamu & Farmasi Sido Muncul Tbk",
    "MIKA": "Mitra Keluarga Karyasehat Tbk",
    "HEAL": "Medikaloka Hermina Tbk",
    "SILO": "Siloam International Hospitals Tbk",
    "TSPC": "Tempo Scan Pacific Tbk",
    "DVLA": "Darya-Varia Laboratoria Tbk",
    "KAEF": "Kimia Farma Tbk",
    "ASII": "Astra International Tbk",
    "AUTO": "Astra Otoparts Tbk",
    "SMSM": "Selamat Sempurna Tbk",
    "GJTL": "Gajah Tunggal Tbk",
    "UNTR": "United Tractors Tbk",
    "GOTO": "GoTo Gojek Tokopedia Tbk",
    "EMTK": "Elang Mahkota Teknologi Tbk",
    "BUKA": "Bukalapak.com Tbk",
    "DCII": "DCI Indonesia Tbk",
    "MTDL": "Metrodata Electronics Tbk",
    "BSDE": "Bumi Serpong Damai Tbk",
    "CTRA": "Ciputra Development Tbk",
    "PWON": "Pakuwon Jati Tbk",
    "SMRA": "Summarecon Agung Tbk",
    "DMAS": "Puradelta Lestari Tbk",
    "MKPI": "Metropolitan Kentjana Tbk",
    "LPKR": "Lippo Karawaci Tbk",
    "BIRD": "Blue Bird Tbk",
    "ASSA": "Adi Sarana Armada Tbk",
    "SMDR": "Samudera Indonesia Tbk",
    "TMAS": "Temas Tbk",
    "GIAA": "Garuda Indonesia (Persero) Tbk",
}

CRYPTO_ASSETS: list[dict] = [
    {"symbol": "BTC-USD",    "binance": "BTCUSDT",    "name": "Bitcoin",          "sector": "Layer 1 / Store of Value", "hasFutures": True},
    {"symbol": "ETH-USD",    "binance": "ETHUSDT",    "name": "Ethereum",         "sector": "Layer 1 / Smart Contract", "hasFutures": True},
    {"symbol": "SOL-USD",    "binance": "SOLUSDT",    "name": "Solana",           "sector": "Layer 1 High-Speed",       "hasFutures": True},
    {"symbol": "BNB-USD",    "binance": "BNBUSDT",    "name": "BNB",              "sector": "Exchange & Layer 1",       "hasFutures": True},
    {"symbol": "XRP-USD",    "binance": "XRPUSDT",    "name": "XRP",              "sector": "Global Settlement",        "hasFutures": True},
    {"symbol": "DOGE-USD",   "binance": "DOGEUSDT",   "name": "Dogecoin",         "sector": "PoW / Liquid Momentum",    "hasFutures": True},
    {"symbol": "ADA-USD",    "binance": "ADAUSDT",    "name": "Cardano",          "sector": "Layer 1",                  "hasFutures": True},
    {"symbol": "TRX-USD",    "binance": "TRXUSDT",    "name": "TRON",             "sector": "Stablecoin Settlement L1", "hasFutures": True},
    {"symbol": "AVAX-USD",   "binance": "AVAXUSDT",   "name": "Avalanche",        "sector": "Layer 1 Subnets",          "hasFutures": True},
    {"symbol": "LINK-USD",   "binance": "LINKUSDT",   "name": "Chainlink",        "sector": "Oracle & RWA Infra",       "hasFutures": True},
    {"symbol": "SUI-USD",    "binance": "SUIUSDT",    "name": "Sui",              "sector": "Layer 1 High-Speed",       "hasFutures": True},
    {"symbol": "TON-USD",    "binance": "TONUSDT",    "name": "Toncoin",          "sector": "Layer 1 Ecosystem",        "hasFutures": True},
    {"symbol": "DOT-USD",    "binance": "DOTUSDT",    "name": "Polkadot",         "sector": "Interoperability",         "hasFutures": True},
    {"symbol": "LTC-USD",    "binance": "LTCUSDT",    "name": "Litecoin",         "sector": "PoW / Payment",            "hasFutures": True},
    {"symbol": "BCH-USD",    "binance": "BCHUSDT",    "name": "Bitcoin Cash",     "sector": "PoW / Payment",            "hasFutures": True},
    {"symbol": "NEAR-USD",   "binance": "NEARUSDT",   "name": "NEAR Protocol",    "sector": "AI & Sharded L1",          "hasFutures": True},
    {"symbol": "UNI-USD",    "binance": "UNIUSDT",    "name": "Uniswap",          "sector": "DeFi Bluechip",            "hasFutures": True},
    {"symbol": "AAVE-USD",   "binance": "AAVEUSDT",   "name": "Aave",             "sector": "DeFi Bluechip",            "hasFutures": True},
    {"symbol": "INJ-USD",    "binance": "INJUSDT",    "name": "Injective",        "sector": "DeFi Finance L1",          "hasFutures": True},
    {"symbol": "RENDER-USD", "binance": "RENDERUSDT", "name": "Render Network",   "sector": "AI & DePIN Compute",       "hasFutures": True},
]

STABLECOIN_ASSETS: list[dict] = [
    {
        "symbol": "USDT-USD",
        "binance": None,  # Base quote on Binance; fetched via Yahoo USDT-USD + DefiLlama peg
        "yf": "USDT-USD",
        "llamaSymbol": "USDT",
        "name": "Tether USDt",
        "sector": "Fiat-Backed USD (Tier 1)",
        "mechanism": "Fiat-Backed (US T-Bills)",
        "pegTarget": 1.0,
    },
    {
        "symbol": "USDC-USD",
        "binance": "USDCUSDT",
        "yf": "USDC-USD",
        "llamaSymbol": "USDC",
        "name": "USD Coin (Circle)",
        "sector": "Fiat-Backed USD (Tier 1)",
        "mechanism": "Regulated Fiat-Backed",
        "pegTarget": 1.0,
    },
    {
        "symbol": "FDUSD-USD",
        "binance": "FDUSDUSDT",
        "yf": "FDUSD-USD",
        "llamaSymbol": "FDUSD",
        "name": "First Digital USD",
        "sector": "Fiat-Backed USD (Asia)",
        "mechanism": "Fiat-Backed (HK Trust)",
        "pegTarget": 1.0,
    },
    {
        "symbol": "DAI-USD",
        "binance": None,
        "yf": "DAI-USD",
        "llamaSymbol": "DAI",
        "name": "MakerDAO / Sky DAI",
        "sector": "Decentralized Stablecoin",
        "mechanism": "Crypto + RWA Overcollateralized",
        "pegTarget": 1.0,
    },
    {
        "symbol": "USDE-USD",
        "binance": "USDEUSDT",
        "yf": "USDE29470-USD",
        "llamaSymbol": "USDe",
        "name": "Ethena USDe",
        "sector": "Synthetic Yield Dollar",
        "mechanism": "Delta-Neutral Perp Basis",
        "pegTarget": 1.0,
    },
    {
        "symbol": "PYUSD-USD",
        "binance": None,
        "yf": "PYUSD-USD",
        "llamaSymbol": "PYUSD",
        "name": "PayPal USD",
        "sector": "Fintech Regulated USD",
        "mechanism": "Paxos Regulated Fiat-Backed",
        "pegTarget": 1.0,
    },
    {
        "symbol": "EURC-USD",
        "binance": "EURUSDT",
        "yf": "EURC-USD",
        "llamaSymbol": "EURC",
        "name": "Euro Coin / EUR Reference",
        "sector": "FX Stablecoin (EUR)",
        "mechanism": "Regulated Euro Fiat-Backed",
        "pegTarget": None,
    },
    {
        "symbol": "PAXG-USD",
        "binance": "PAXGUSDT",
        "yf": "PAXG-USD",
        "llamaSymbol": "PAXG",
        "name": "Paxos Gold (Tokenized XAU)",
        "sector": "Commodity-Backed Safe Haven",
        "mechanism": "1:1 LBMA Physical Gold oz",
        "pegTarget": None,
    },
]

MACRO_BENCHMARKS: list[dict] = [
    {"symbol": "^JKSE",    "label": "IHSG",        "name": "Indeks Harga Saham Gabungan", "category": "Equity ID",  "unit": "pts"},
    {"symbol": "USDIDR=X", "label": "USD/IDR",     "name": "Kurs Dollar AS ke Rupiah",    "category": "FX",         "unit": "IDR"},
    {"symbol": "DX-Y.NYB", "label": "DXY",         "name": "US Dollar Index",             "category": "Global FX",  "unit": "idx"},
    {"symbol": "^TNX",     "label": "US 10Y",      "name": "US 10-Year Treasury Yield",   "category": "Rates",      "unit": "%"},
    {"symbol": "^VIX",     "label": "VIX Fear",    "name": "CBOE Volatility Index",       "category": "Volatility", "unit": "pts"},
    {"symbol": "GC=F",     "label": "Gold (XAU)",  "name": "Gold Futures (Safe Haven)",   "category": "Commodity",  "unit": "USD"},
    {"symbol": "^GSPC",    "label": "S&P 500",     "name": "S&P 500 US Equity Index",     "category": "Equity US",  "unit": "pts"},
    {"symbol": "BTC-USD",  "label": "Bitcoin",     "name": "Bitcoin Global Liquidity",    "category": "Crypto",     "unit": "USD"},
]

CRYPTO_MAP: dict[str, dict] = {c["symbol"]: c for c in CRYPTO_ASSETS}
STABLE_MAP: dict[str, dict] = {s["symbol"]: s for s in STABLECOIN_ASSETS}
MACRO_MAP: dict[str, dict] = {m["symbol"]: m for m in MACRO_BENCHMARKS}


def get_idx_sector(symbol: str) -> str:
    sym = symbol.upper().replace(".JK", "")
    for sector, syms in SECTOR_MAP.items():
        if sym in syms:
            return sector
    return "Lainnya"


def snap_idx_tick(price: float) -> float:
    """
    Snap price to official Bursa Efek Indonesia (BEI) tick size (Fraksi Harga)
    per SK Kep-00023/BEI/04-2016:
      < Rp200         -> Rp1
      Rp200 - <Rp500  -> Rp2
      Rp500 - <Rp2000 -> Rp5
      Rp2000 - <Rp5000-> Rp10
      >= Rp5000       -> Rp25
    """
    if price <= 0:
        return 0.0
    if price < 200:
        tick = 1
    elif price < 500:
        tick = 2
    elif price < 2000:
        tick = 5
    elif price < 5000:
        tick = 10
    else:
        tick = 25
    return float(max(tick, round(price / tick) * tick))


def round_asset_price(price: float, market: str, peg_target: float | None = None) -> float:
    """Market-aware precision rounding (never rounds $1.0002 stablecoins or $0.35 crypto to integer!)."""
    if price is None or price <= 0:
        return 0.0
    if market == "idx":
        return snap_idx_tick(price)
    if market == "stablecoin" and peg_target == 1.0:
        return round(float(price), 5)
    if price >= 1000:
        return round(float(price), 2)
    if price >= 10:
        return round(float(price), 3)
    if price >= 0.5:
        return round(float(price), 4)
    return round(float(price), 6)


def classify_symbol(symbol: str) -> dict:
    """Return canonical metadata, market microstructure parameters, and data routing for any symbol."""
    sym = symbol.strip().upper()

    if sym in STABLE_MAP:
        meta = STABLE_MAP[sym]
        return {
            "symbol": sym,
            "market": "stablecoin",
            "name": meta["name"],
            "sector": meta["sector"],
            "currency": "USD",
            "exchange": "GLOBAL-STABLE",
            "tradingDays": 365,
            "riskFreeRate": 0.0425,
            "roundTripFeePct": 0.04,  # ~4 bps stable pair fee
            "binanceSymbol": meta["binance"],
            "yfSymbol": meta["yf"],
            "pegTarget": meta["pegTarget"],
            "mechanism": meta["mechanism"],
            "llamaSymbol": meta["llamaSymbol"],
            "hasFutures": False,
        }

    if sym in CRYPTO_MAP:
        meta = CRYPTO_MAP[sym]
        return {
            "symbol": sym,
            "market": "crypto",
            "name": meta["name"],
            "sector": meta["sector"],
            "currency": "USD",
            "exchange": "BINANCE/GLOBAL",
            "tradingDays": 365,
            "riskFreeRate": 0.0425,   # US 3M T-Bill benchmark
            "roundTripFeePct": 0.20,  # 0.10% maker/taker x 2
            "binanceSymbol": meta["binance"],
            "yfSymbol": sym,
            "pegTarget": None,
            "hasFutures": meta.get("hasFutures", False),
        }

    if sym in MACRO_MAP:
        meta = MACRO_MAP[sym]
        return {
            "symbol": sym,
            "market": "macro",
            "name": meta["name"],
            "sector": meta["category"],
            "currency": "IDR" if "IDR" in sym or sym == "^JKSE" else "USD",
            "exchange": "MACRO",
            "tradingDays": 252,
            "riskFreeRate": 0.0425,
            "roundTripFeePct": 0.10,
            "binanceSymbol": None,
            "yfSymbol": sym,
            "pegTarget": None,
            "hasFutures": False,
        }

    if sym.endswith("-USD") or sym.endswith("USDT"):
        clean_base = sym.replace("-USD", "").replace("USDT", "")
        return {
            "symbol": f"{clean_base}-USD",
            "market": "crypto",
            "name": clean_base,
            "sector": "Crypto Asset",
            "currency": "USD",
            "exchange": "BINANCE/GLOBAL",
            "tradingDays": 365,
            "riskFreeRate": 0.0425,
            "roundTripFeePct": 0.20,
            "binanceSymbol": f"{clean_base}USDT",
            "yfSymbol": f"{clean_base}-USD",
            "pegTarget": None,
            "hasFutures": True,
        }

    # Default to IDX Equity
    idx_code = sym.replace(".JK", "")
    yf_sym = sym if sym.endswith(".JK") or sym.startswith("^") or "=" in sym else f"{idx_code}.JK"
    return {
        "symbol": yf_sym,
        "market": "idx",
        "name": STOCK_NAMES.get(idx_code, idx_code),
        "sector": get_idx_sector(idx_code),
        "currency": "IDR",
        "exchange": "JKT",
        "tradingDays": 252,
        "riskFreeRate": 0.0600,   # BI-Rate / Indo SBN benchmark (~6.0%)
        "roundTripFeePct": 0.40,  # IDX standard broker fee ~0.15% buy + 0.25% sell
        "binanceSymbol": None,
        "yfSymbol": yf_sym,
        "pegTarget": None,
        "hasFutures": False,
    }


def build_universe_list(market: str = "all") -> list[dict]:
    """Return structured asset catalog for idx, crypto, stablecoin, or all."""
    items: list[dict] = []
    m = market.lower()

    if m in ("all", "idx"):
        for sector, syms in SECTOR_MAP.items():
            for sym in syms:
                items.append({
                    "symbol": f"{sym}.JK",
                    "code": sym,
                    "name": STOCK_NAMES.get(sym, sym),
                    "sector": sector,
                    "market": "idx",
                    "currency": "IDR",
                })

    if m in ("all", "crypto"):
        for c in CRYPTO_ASSETS:
            items.append({
                "symbol": c["symbol"],
                "code": c["symbol"].replace("-USD", ""),
                "name": c["name"],
                "sector": c["sector"],
                "market": "crypto",
                "currency": "USD",
                "binance": c["binance"],
            })

    if m in ("all", "stablecoin"):
        for s in STABLECOIN_ASSETS:
            items.append({
                "symbol": s["symbol"],
                "code": s["symbol"].replace("-USD", ""),
                "name": s["name"],
                "sector": s["sector"],
                "market": "stablecoin",
                "currency": "USD",
                "mechanism": s["mechanism"],
                "pegTarget": s["pegTarget"],
            })

    return items
