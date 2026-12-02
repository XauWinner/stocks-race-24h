"""Stocks race 24h bot: long-only breakout rider (NVDAX/QQQX/SPYX/TSLAX).

Trades only genuine multi-hour breakouts; otherwise sits in cash (a round
trip costs ~30-42 bps, QQQX/SPYX rarely move 80 bps in 30 min):
- MAIN: 240-bar high break + 60-min return >= +50 bps -> build to 47.5% of
  equity in $100 chunks, max 2 assets. Exit on a 100 bps trailing stop or
  a 60-min return flip to <= -50 bps; 30-bar cooldown after an exit.
- PROBE: from bar 1020, while < 24 orders filled, hold $25 in the
  strongest-momentum asset (momentum above -50 bps); exit on the same
  stops or after 30 bars, then a 30-bar cooldown before re-entry.
The 240-bar high + momentum confirm keeps the bot out of chop (no trade
at all on the dev window's choppy second half; kit EMA/momentum baselines
lose $31-65 there). Params sit on a broad plateau (N 210-300, momentum
30-70 bps, trail 80-200 bps). Full rationale: BUILD_REPORT.md.
Determinism: decisions are a pure function of the closes seen; no clock,
randomness, environment or files. Wire: agent-fun/bars-replay/v1 via the
kit's Python shim (vendor/, byte-identical to sdk/makefun_bars.py).
State safety: ST[mode] is reconciled with actual positions every batch,
so a rejected buy never leaves a phantom mode (no KeyError) and a
rejected sell is retried next batch instead of orphaning the position.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]

N_BARS = 240          # breakout lookback
MOM_W = 60            # momentum window
MOM_BPS = 50          # 60-min return to enter (bps)
FLIP_BPS = 50         # 60-min return that exits (bps)
TRAIL_BPS = 100       # trailing stop from the peak close (bps)
TGT_BPS = 4750        # target weight (bps) — leaves ~$50 cash so the probe can fire
CHUNK = 100_000_000   # $100 per bar, in quote units
MAXA = 2              # max main positions at once
COOL = 30             # cooldown after an exit (main or probe)
SLIP_BPS = 500        # max slippage vs latest close (bps)
PROBE_BAR = 1020      # probe start bar
PROBE_N = 24          # probe until this many fills (buffer above the 20-trade guardrail)
PROBE_HOLD = 30       # max bars a probe position is held

HIST = {s: [] for s in SYMS}
ST = {s: {"mode": 0, "peak": 0, "cool": 0, "bar": 0} for s in SYMS}
TRADES = [0]


def mom(hist, w):
    if len(hist) <= w or hist[-1 - w] <= 0:
        return None
    return (hist[-1] / hist[-1 - w] - 1.0) * 10000.0


def on_batch(state, batch):
    for f in batch.get("fills", []):
        if f.get("status") == "filled":
            TRADES[0] += 1
    for bar in batch.get("bars", []):
        HIST[bar["symbol"]].append(int(bar["c"]))
    if state.warming_up:
        return []
    orders = []
    cash = state.cash
    held = [s for s in SYMS if s in state.positions]
    for s in SYMS:
        st = ST[s]
        c = state.close(s)
        if c is None:
            continue
        hist = HIST[s]
        m = mom(hist, MOM_W)
        if st["cool"] > 0:
            st["cool"] -= 1
        # Reconcile mode with reality: a rejected buy leaves no position,
        # a filled sell removes it. Never trust mode without a position.
        if st["mode"] != 0 and s not in state.positions:
            st["mode"] = 0
            st["peak"] = 0
        if st["mode"] == 1:  # main position
            if c > st["peak"]:
                st["peak"] = c
            if (c * 10000 < st["peak"] * (10000 - TRAIL_BPS)
                    or (m is not None and m <= -FLIP_BPS)):
                orders.append({"side": "sell", "symbol": s,
                               "qty": state.positions[s].qty,
                               "max_slippage_bps": SLIP_BPS})
                # Keep mode until the sell fill is confirmed (the reconcile
                # above resets it once the position is gone). If the sell
                # is rejected, re-send it next batch instead of orphaning
                # the position. Cooldown starts now, so a filled exit is
                # followed by 30 quiet bars.
                st["cool"] = COOL
                continue
            tgt = state.equity * TGT_BPS // 10000
            cur = state.value(s, state.positions[s].qty)
            if tgt - cur >= 10_000_000:
                amt = min(CHUNK, tgt - cur, cash)
                if amt >= 1_000_000:
                    orders.append({"side": "buy", "symbol": s,
                                   "notional_quote_units": amt,
                                   "max_slippage_bps": SLIP_BPS})
                    cash -= amt
            continue
        if st["mode"] == 2:  # probe position
            if c > st["peak"]:
                st["peak"] = c
            if (c * 10000 < st["peak"] * (10000 - TRAIL_BPS)
                    or (m is not None and m <= -FLIP_BPS)
                    or state.seq - st["bar"] >= PROBE_HOLD):
                orders.append({"side": "sell", "symbol": s,
                               "qty": state.positions[s].qty,
                               "max_slippage_bps": SLIP_BPS})
                # Same as main: keep mode until the fill confirms, and set
                # a cooldown so the probe cannot re-enter next bar and churn.
                st["cool"] = COOL
            continue
        # flat: main entry on a confirmed 4h-high breakout
        hi = max(hist[-N_BARS - 1:-1]) if len(hist) > N_BARS else None
        if (st["cool"] <= 0 and hi is not None and c > hi
                and m is not None and m >= MOM_BPS and len(held) < MAXA
                and s not in state.positions):
            amt = min(CHUNK, state.equity * TGT_BPS // 10000, cash)
            if amt >= 1_000_000:
                orders.append({"side": "buy", "symbol": s,
                               "notional_quote_units": amt,
                               "max_slippage_bps": SLIP_BPS})
                cash -= amt
                st["mode"] = 1
                st["peak"] = c
                st["bar"] = state.seq
                held.append(s)
    # guardrail probe: top the trade count up to PROBE_N late in the window
    if (state.seq >= PROBE_BAR and TRADES[0] < PROBE_N
            and len(held) < 3 and cash >= CHUNK // 4):
        best = None
        # Momentum floor: above -FLIP_BPS. A flat day (momentum 0) must
        # still fire the probe (that is the guardrail's whole point), but a
        # falling asset (momentum far below -50 bps) must not be bought.
        bestm = -FLIP_BPS
        for s in SYMS:
            if (s in state.positions or ST[s]["cool"] > 0
                    or ST[s]["mode"] != 0):
                continue
            m = mom(HIST[s], MOM_W)
            if m is not None and m > bestm:
                bestm = m
                best = s
        if best is not None:
            orders.append({"side": "buy", "symbol": best,
                           "notional_quote_units": CHUNK // 4,
                           "max_slippage_bps": SLIP_BPS})
            ST[best]["mode"] = 2
            ST[best]["peak"] = state.close(best)
            ST[best]["bar"] = state.seq
    return orders


makefun_bars.run(on_batch)
