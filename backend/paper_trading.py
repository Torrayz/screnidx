"""SQLite-backed paper trading engine for the private research desk."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from backend.universes import classify_symbol, round_asset_price, snap_idx_tick

DB_PATH = Path(os.environ.get("NQ_DB_PATH", Path(__file__).resolve().parent.parent / "data" / "nexusquant.db"))
_lock = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init_db() -> None:
    with _lock, _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS portfolios (
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
          initial_cash REAL NOT NULL, cash REAL NOT NULL, market TEXT NOT NULL DEFAULT 'idx', currency TEXT NOT NULL DEFAULT 'IDR',
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS positions (
          portfolio_id INTEGER NOT NULL, symbol TEXT NOT NULL, market TEXT NOT NULL,
          quantity REAL NOT NULL, avg_price REAL NOT NULL, invested REAL NOT NULL,
           stop_loss REAL, take_profit REAL, updated_at TEXT NOT NULL, PRIMARY KEY (portfolio_id, symbol),
          FOREIGN KEY(portfolio_id) REFERENCES portfolios(id)
        );
        CREATE TABLE IF NOT EXISTS trades (
          id INTEGER PRIMARY KEY AUTOINCREMENT, portfolio_id INTEGER NOT NULL,
          symbol TEXT NOT NULL, market TEXT NOT NULL, side TEXT NOT NULL,
          quantity REAL NOT NULL, requested_price REAL NOT NULL, fill_price REAL NOT NULL,
           fee REAL NOT NULL, slippage REAL NOT NULL, stop_loss REAL, take_profit REAL, realized_pnl REAL DEFAULT 0,
          note TEXT, analysis_snapshot TEXT, created_at TEXT NOT NULL,
          FOREIGN KEY(portfolio_id) REFERENCES portfolios(id)
        );
        CREATE TABLE IF NOT EXISTS portfolio_snapshots (
          id INTEGER PRIMARY KEY AUTOINCREMENT, portfolio_id INTEGER NOT NULL,
          equity REAL NOT NULL, cash REAL NOT NULL, unrealized_pnl REAL NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pending_orders (
          id INTEGER PRIMARY KEY AUTOINCREMENT, portfolio_id INTEGER NOT NULL,
          symbol TEXT NOT NULL, market TEXT NOT NULL, side TEXT NOT NULL,
          quantity REAL NOT NULL, requested_price REAL NOT NULL,
          fee_pct REAL NOT NULL, slippage_pct REAL NOT NULL,
          stop_loss REAL, take_profit REAL, note TEXT, analysis_snapshot TEXT,
          status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL, FOREIGN KEY(portfolio_id) REFERENCES portfolios(id)
        );
        """)
        # Lightweight migrations for databases created by earlier versions.
        for table, column in (("portfolios", "market TEXT NOT NULL DEFAULT 'idx'"), ("portfolios", "currency TEXT NOT NULL DEFAULT 'IDR'"), ("positions", "stop_loss REAL"), ("positions", "take_profit REAL"), ("trades", "realized_pnl REAL DEFAULT 0")):
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
            except sqlite3.OperationalError:
                pass
        if c.execute("SELECT COUNT(*) FROM portfolios").fetchone()[0] == 0:
            now = _now()
            c.execute("INSERT INTO portfolios(name,initial_cash,cash,created_at,updated_at) VALUES(?,?,?,?,?)",
                      ("Paper Portfolio", 100_000_000, 100_000_000, now, now))


def _portfolio(c, pid: int):
    row = c.execute("SELECT * FROM portfolios WHERE id=?", (pid,)).fetchone()
    if not row:
        raise ValueError("Portfolio tidak ditemukan")
    return row


def list_portfolios() -> list[dict]:
    init_db()
    with _conn() as c:
        return [dict(x) for x in c.execute("SELECT * FROM portfolios ORDER BY id")]


def create_portfolio(name: str, initial_cash: float, market: str = 'idx') -> dict:
    if initial_cash <= 0: raise ValueError("Modal awal harus positif")
    market = 'crypto' if market == 'stablecoin' else market
    if market not in ('idx', 'crypto'): raise ValueError('Pasar tidak didukung')
    currency = 'IDR' if market == 'idx' else 'USD'
    now = _now()
    with _lock, _conn() as c:
        cur = c.execute("INSERT INTO portfolios(name,initial_cash,cash,market,currency,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                        (name.strip() or "Paper Portfolio", initial_cash, initial_cash, market, currency, now, now))
        return dict(c.execute("SELECT * FROM portfolios WHERE id=?", (cur.lastrowid,)).fetchone())


def portfolio_detail(pid: int, prices: dict[str, float] | None = None) -> dict:
    init_db(); prices = prices or {}
    with _conn() as c:
        p = dict(_portfolio(c, pid))
        positions = []
        for row in c.execute("SELECT * FROM positions WHERE portfolio_id=? AND quantity > 0", (pid,)):
            x = dict(row); price = float(prices.get(x["symbol"], x["avg_price"]))
            meta = classify_symbol(x["symbol"])
            display_qty = x["quantity"] / 100 if x["market"] == "idx" else x["quantity"]
            x.update(last_price=price, market_value=price*x["quantity"], unrealized_pnl=(price-x["avg_price"])*x["quantity"], lots=display_qty if x["market"] == "idx" else None, units=display_qty)
            positions.append(x)
        equity = p["cash"] + sum(x["market_value"] for x in positions)
        unreal = sum(x["unrealized_pnl"] for x in positions)
        realized = float(c.execute("SELECT COALESCE(SUM(realized_pnl), 0) FROM trades WHERE portfolio_id=?", (pid,)).fetchone()[0])
        fees = float(c.execute("SELECT COALESCE(SUM(fee), 0) FROM trades WHERE portfolio_id=?", (pid,)).fetchone()[0])
        sells = c.execute("SELECT realized_pnl FROM trades WHERE portfolio_id=? AND side='sell'", (pid,)).fetchall()
        wins = sum(1 for row in sells if float(row[0] or 0) > 0)
        p.update(equity=equity, unrealized_pnl=unreal, realized_pnl=realized, total_fees=fees,
                 closed_trades=len(sells), winning_trades=wins,
                 win_rate=(wins / len(sells) * 100) if sells else 0,
                 return_pct=(equity/p["initial_cash"]-1)*100, positions=positions)
        return p


def position_symbols(pid: int) -> list[str]:
    init_db()
    with _conn() as c:
        return [row[0] for row in c.execute("SELECT symbol FROM positions WHERE portfolio_id=? AND quantity > 0", (pid,))]


def _normalise_order(symbol: str, order: dict) -> tuple[str, dict, str, float, float, float, float]:
    symbol = symbol.strip().upper(); meta = classify_symbol(symbol)
    side = str(order.get("side", "")).lower(); qty_input = float(order.get("quantity", 0))
    if side not in {"buy", "sell"} or qty_input <= 0:
        raise ValueError("Order tidak valid")
    qty = qty_input
    if meta["market"] == "idx":
        if qty_input < 1 or not qty_input.is_integer():
            raise ValueError("Jumlah saham IDX wajib berupa lot bulat (minimal 1 lot)")
        qty = int(qty_input) * 100
    raw_price = float(order.get("price") or 0)
    if raw_price <= 0: raise ValueError("Harga wajib diisi")
    if meta["market"] == "idx": raw_price = snap_idx_tick(raw_price)
    fee_pct = float(order.get("feePct") if order.get("feePct") is not None else (0.15 if meta["market"] == "idx" else 0.10))
    slippage_pct = float(order.get("slippagePct") if order.get("slippagePct") is not None else (0.05 if meta["market"] == "idx" else 0.10))
    return symbol, meta, side, qty, raw_price, fee_pct, slippage_pct


def create_pending_order(pid: int, order: dict) -> dict:
    symbol, meta, side, qty, raw_price, fee_pct, slippage_pct = _normalise_order(order["symbol"], order)
    now = _now()
    with _lock, _conn() as c:
        portfolio = _portfolio(c, pid)
        if portfolio['market'] != ('idx' if meta['market'] == 'idx' else 'crypto'):
            raise ValueError(f"Portfolio {portfolio['market'].upper()} hanya menerima aset {portfolio['market'].upper()}")
        cur = c.execute("""INSERT INTO pending_orders
          (portfolio_id,symbol,market,side,quantity,requested_price,fee_pct,slippage_pct,stop_loss,take_profit,note,analysis_snapshot,status,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (pid,symbol,meta["market"],side,qty,raw_price,fee_pct,slippage_pct,order.get("stopLoss"),order.get("takeProfit"),order.get("note"),json.dumps(order.get("analysisSnapshot"), default=str),"pending",now,now))
        return dict(c.execute("SELECT * FROM pending_orders WHERE id=?", (cur.lastrowid,)).fetchone())


def pending_order_history(pid: int, active_only: bool = False) -> list[dict]:
    init_db()
    with _conn() as c:
        query = "SELECT * FROM pending_orders WHERE portfolio_id=?"
        args: list = [pid]
        if active_only: query += " AND status='pending'"
        query += " ORDER BY id DESC LIMIT 100"
        return [dict(row) for row in c.execute(query, args)]


def cancel_pending_order(pid: int, order_id: int) -> dict:
    with _lock, _conn() as c:
        row = c.execute("SELECT * FROM pending_orders WHERE id=? AND portfolio_id=?", (order_id, pid)).fetchone()
        if not row: raise ValueError("Pending order tidak ditemukan")
        if row["status"] != "pending": raise ValueError("Order sudah tidak aktif")
        now = _now(); c.execute("UPDATE pending_orders SET status='cancelled',updated_at=? WHERE id=?", (now, order_id))
        return dict(c.execute("SELECT * FROM pending_orders WHERE id=?", (order_id,)).fetchone())


def evaluate_pending_orders(pid: int, prices: dict[str, float]) -> list[dict]:
    """Fill limit orders when the latest quote crosses their requested level."""
    filled = []
    for order in pending_order_history(pid, active_only=True):
        live = prices.get(order["symbol"])
        if live is None: continue
        fillable = (order["side"] == "buy" and live <= order["requested_price"]) or (order["side"] == "sell" and live >= order["requested_price"])
        if not fillable: continue
        with _lock, _conn() as c:
            c.execute("UPDATE pending_orders SET status='filled',updated_at=? WHERE id=? AND status='pending'", (_now(), order["id"]))
        try:
            result = execute_trade(pid, {"symbol":order["symbol"],"side":order["side"],"quantity":order["quantity"] / 100 if order["market"] == "idx" else order["quantity"],"price":order["requested_price"],"feePct":order["fee_pct"],"slippagePct":order["slippage_pct"],"stopLoss":order["stop_loss"],"takeProfit":order["take_profit"],"note":order["note"],"analysisSnapshot":json.loads(order["analysis_snapshot"] or "null")}, prices)
            filled.append({"order_id": order["id"], "symbol": order["symbol"], "status": "filled", "portfolio": result})
        except Exception:
            with _lock, _conn() as c: c.execute("UPDATE pending_orders SET status='pending',updated_at=? WHERE id=?", (_now(), order["id"]))
    return filled


def execute_trade(pid: int, order: dict, prices: dict[str, float] | None = None) -> dict:
    symbol, meta, side, qty, raw_price, fee_pct, slippage_pct = _normalise_order(order["symbol"], order)
    fill = round_asset_price(raw_price, meta["market"], meta.get("pegTarget"))
    slippage_pct = float(order.get("slippagePct") if order.get("slippagePct") is not None else (0.05 if meta["market"] == "idx" else 0.10))
    fill *= 1 + (slippage_pct/100 if side == "buy" else -slippage_pct/100)
    fee_pct = float(order.get("feePct") if order.get("feePct") is not None else (0.15 if meta["market"] == "idx" else 0.10))
    gross = fill * qty; fee = gross * fee_pct/100
    with _lock, _conn() as c:
        p = _portfolio(c, pid); cash = float(p["cash"])
        if p['market'] != ('idx' if meta['market'] == 'idx' else 'crypto'):
            raise ValueError(f"Portfolio {p['market'].upper()} hanya menerima aset {p['market'].upper()}")
        pos = c.execute("SELECT * FROM positions WHERE portfolio_id=? AND symbol=?", (pid,symbol)).fetchone()
        old_qty = float(pos["quantity"]) if pos else 0; old_avg = float(pos["avg_price"]) if pos else 0
        realized_pnl = 0.0
        if side == "buy":
            if cash < gross + fee: raise ValueError("Saldo cash tidak cukup")
            new_qty = old_qty + qty; new_avg = ((old_qty*old_avg)+gross)/new_qty
            cash -= gross + fee
        else:
            if old_qty < qty: raise ValueError("Jumlah posisi tidak cukup")
            new_qty = old_qty - qty; new_avg = old_avg; cash += gross - fee
            realized_pnl = (fill - old_avg) * qty - fee
        now = _now()
        if new_qty > 0:
            stop_loss = order.get("stopLoss") if order.get("stopLoss") is not None else (pos["stop_loss"] if pos and "stop_loss" in pos.keys() else None)
            take_profit = order.get("takeProfit") if order.get("takeProfit") is not None else (pos["take_profit"] if pos and "take_profit" in pos.keys() else None)
            c.execute("INSERT OR REPLACE INTO positions(portfolio_id,symbol,market,quantity,avg_price,invested,stop_loss,take_profit,updated_at) VALUES(?,?,?,?,?,?,?,?,?)", (pid,symbol,meta["market"],new_qty,new_avg,new_qty*new_avg,stop_loss,take_profit,now))
        else: c.execute("DELETE FROM positions WHERE portfolio_id=? AND symbol=?", (pid,symbol))
        c.execute("UPDATE portfolios SET cash=?,updated_at=? WHERE id=?", (cash,now,pid))
        c.execute("INSERT INTO trades(portfolio_id,symbol,market,side,quantity,requested_price,fill_price,fee,slippage,stop_loss,take_profit,note,analysis_snapshot,created_at,realized_pnl) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (pid,symbol,meta["market"],side,qty,raw_price,fill,fee,gross*slippage_pct/100,order.get("stopLoss"),order.get("takeProfit"),order.get("note"),json.dumps(order.get("analysisSnapshot"), default=str),now,realized_pnl))
    return portfolio_detail(pid, prices)


def trade_history(pid: int) -> list[dict]:
    init_db()
    with _conn() as c: return [dict(x) for x in c.execute("SELECT * FROM trades WHERE portfolio_id=? ORDER BY id DESC LIMIT 100", (pid,))]


def monitor_positions(pid: int, prices: dict[str, float]) -> list[dict]:
    """Evaluate stored stop/target levels against the latest available prices."""
    init_db(); triggered = []
    with _conn() as c:
        rows = c.execute("SELECT * FROM positions WHERE portfolio_id=? AND quantity > 0", (pid,)).fetchall()
    for row in rows:
        price = prices.get(row["symbol"])
        if price is None:
            continue
        stop = row["stop_loss"]; target = row["take_profit"]
        reason = ""
        if stop is not None and price <= float(stop): reason = "stop_loss"
        elif target is not None and price >= float(target): reason = "take_profit"
        if reason:
            execute_trade(pid, {"symbol": row["symbol"], "side": "sell", "quantity": float(row["quantity"] / 100 if row["market"] == "idx" else row["quantity"]), "price": price, "note": f"Auto {reason}"}, prices)
            triggered.append({"symbol": row["symbol"], "reason": reason, "price": price})
    return triggered
