# SPDX-License-Identifier: MIT
"""Replay the shipped main.py over a kit dataset directory.

Usage: python3 tools/backtest.py <kit-dir> [bars] [start]

Fills follow the harness model approximately: an order decided on bar k
fills at bar k+1's open, moved by 5 bps slippage and constant-product
impact against that bar's o_depth; 10 bps fee; positions flatten at the
last close against c_depth. Also reports the equal-weight buy-and-hold
baseline on the same window. Prices are used as ratios, so price scales
cancel; quantities are tracked in quote-value terms.
"""

import gzip
import json
import subprocess
import sys
from pathlib import Path

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
META = {  # price_scale, qty_scale from the kit manifest
    "FARTCOIN": (10, 6), "JITOSOL": (7, 9), "POPCAT": (11, 9),
    "RAY": (9, 6), "SOL": (7, 9), "WETH": (6, 8), "WIF": (10, 6),
}
CAPITAL = 10_000.0


def load(kit):
    data = {}
    for sym in SYMBOLS:
        path = Path(kit) / "dataset" / "bars" / (sym + ".ndjson.gz")
        rows = [json.loads(line) for line in gzip.open(path, "rt")]
        base = int(rows[0]["c"])
        data[sym] = [
            (int(r["o"]) / base, int(r["c"]) / base,
             [int(d) / 1e6 for d in r["o_depth"]],
             [int(d) / 1e6 for d in r["c_depth"]], r)
            for r in rows
        ]
    return data


def impact(amount, depths):
    return sum(amount / d for d in depths)


def run_bot(data, start, length):
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve().parent.parent / "main.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    hello = {
        "type": "hello", "protocol": "agent-fun/bars-replay/v1", "seed": "1",
        "symbols": [
            {"symbol": s, "mint": "So11111111111111111111111111111111111111112",
             "price_scale": META[s][0], "qty_scale": META[s][1]}
            for s in SYMBOLS
        ],
        "capital": {"quote": "USDC", "quote_scale": 6,
                    "quote_units": str(int(CAPITAL * 1e6))},
        "bar_interval": "1h", "first_close_ms": 0,
        "caps": {"max_open_positions": 10, "max_orders_per_bar": 16,
                 "max_weight_bps": 2500, "shorts": False, "leverage": False},
        "fees": {"fee_bps": 10, "slippage_bps": 5,
                 "min_notional_quote_units": "1000000"},
        "latency_bars": 1,
    }
    proc.stdin.write(json.dumps(hello) + "\n")
    cash = CAPITAL
    units = {}      # symbol -> normalized units
    qty_raw = {}    # symbol -> raw qty reported to the bot
    pending = []
    trades = 0
    equity_curve = []
    for i in range(length):
        idx = start + i
        for order in pending:
            sym = order["symbol"]
            open_px, _, o_depth, _, _ = data[sym][idx]
            if order["side"] == "buy":
                amount = min(int(order["notional_quote_units"]) / 1e6, cash)
                if amount < 1:
                    continue
                eff = open_px * 1.0005 * (1 + impact(amount, o_depth))
                got = amount * 0.999 / eff
                units[sym] = units.get(sym, 0.0) + got
                # raw qty so the bot's value() matches: value = qty*price*
                # 1e6 / 10^(qty_scale+price_scale); price here is raw close.
                raw_close = int(data[sym][idx][4]["c"])
                scale = META[sym][0] + META[sym][1]
                qty_raw[sym] = qty_raw.get(sym, 0) + (
                    int(got * data[sym][idx][1] * 10 ** scale / raw_close)
                    if raw_close else 0)
                cash -= amount
                trades += 1
            else:
                if sym not in units:
                    continue
                held_qty = qty_raw.get(sym, 0)
                frac = min(1.0, int(order["qty"]) / held_qty) if held_qty else 1.0
                sold = units[sym] * frac
                units[sym] -= sold
                if units[sym] <= 1e-12:
                    units.pop(sym)
                    qty_raw.pop(sym, None)
                else:
                    qty_raw[sym] = held_qty - int(order["qty"])
                value = sold * open_px
                cash += value / 1.0005 / (1 + impact(value, o_depth)) * 0.999
                trades += 1
        pending = []
        equity = cash + sum(u * data[s][idx][1] for s, u in units.items())
        equity_curve.append(equity)
        bars = []
        for sym in SYMBOLS:
            row = data[sym][idx][4]
            bars.append({"symbol": sym, "t": row["t"], "o": row["o"],
                         "h": row["h"], "l": row["l"], "c": row["c"],
                         "v": None, "o_depth": row["o_depth"],
                         "c_depth": row["c_depth"]})
        positions = [
            {"symbol": s, "qty": str(max(qty_raw.get(s, 0), 1)),
             "cost_quote_units": "0"}
            for s in units
        ]
        batch = {"type": "batch", "seq": i, "t": bars[0]["t"], "bars": bars,
                 "fills": [],
                 "account": {
                     "cash_quote_units": str(int(cash * 1e6)),
                     "equity_quote_units": str(int(equity * 1e6)),
                     "positions": positions}}
        proc.stdin.write(json.dumps(batch) + "\n")
        proc.stdin.flush()
        reply = json.loads(proc.stdout.readline())
        assert reply["seq"] == i, reply
        if i < length - 1:
            pending = reply["orders"]
    proc.stdin.write(json.dumps(
        {"type": "done", "seq": length,
         "account": {"cash_quote_units": str(int(cash * 1e6)),
                     "equity_quote_units": str(int(cash * 1e6)),
                     "positions": []}}) + "\n")
    proc.stdin.flush()
    proc.wait(timeout=10)
    idx = start + length - 1
    for sym, u in list(units.items()):
        close_px, c_depth = data[sym][idx][1], data[sym][idx][3]
        value = u * close_px
        cash += value / 1.0005 / (1 + impact(value, c_depth)) * 0.999
        trades += 1
    peak, max_dd = CAPITAL, 0.0
    for equity in equity_curve:
        peak = max(peak, equity)
        max_dd = max(max_dd, 1 - equity / peak)
    return cash - CAPITAL, trades, max_dd


def run_buy_and_hold(data, start, length):
    cash, units, trades = CAPITAL, {}, 0
    for sym in SYMBOLS:
        amount = CAPITAL / len(SYMBOLS)
        open_px, o_depth = data[sym][start + 1][0], data[sym][start + 1][2]
        eff = open_px * 1.0005 * (1 + impact(amount, o_depth))
        units[sym] = amount * 0.999 / eff
        cash -= amount
        trades += 1
    idx = start + length - 1
    for sym, u in units.items():
        value = u * data[sym][idx][1]
        cash += value / 1.0005 / (1 + impact(value, data[sym][idx][3])) * 0.999
        trades += 1
    return cash - CAPITAL, trades


if __name__ == "__main__":
    kit = sys.argv[1]
    length = int(sys.argv[2]) if len(sys.argv) > 2 else 72
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    dataset = load(kit)
    pnl, trades, dd = run_bot(dataset, start, length)
    bh_pnl, bh_trades = run_buy_and_hold(dataset, start, length)
    print("bot  pnl %.2f trades %d max_dd %.2f%%" % (pnl, trades, dd * 100))
    print("b&h  pnl %.2f trades %d" % (bh_pnl, bh_trades))
    print("diff %.2f" % (pnl - bh_pnl))
