"""Telegram alert when a Binance copy-trading lead trader makes a new trade.

Reads the public "Latest Records" (order history) and lastTradeTime of a lead portfolio
from binance.com's public copy-trading pages. No login, no API key, no orders.
Runs once and exits (GitHub Actions calls it every 5 minutes).
  python lead_trades_alert.py              check and send messages for new trades
  python lead_trades_alert.py --dry-run    print messages, send nothing, don't touch the state file
  python lead_trades_alert.py --portfolio <id>
Env: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID (GitHub Secrets, or a local .env file).
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

from sndk_alert import load_env, send

PORTFOLIO_ID = "4751838302089254401"   # Btc星辰 public portfolio
BAPI = "https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "clienttype": "web", "Content-Type": "application/json"}
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "lead_state.json")
KEEP_KEYS = 200
FAIL_ALERT_AFTER = 3


def bapi(path, body=None, tries=4):
    for i in range(tries):                       # Binance sometimes answers 11012005 "system busy"
        try:
            return _bapi(path, body)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def _bapi(path, body=None):
    req = urllib.request.Request(BAPI + path, headers=HEADERS, method="GET" if body is None else "POST",
                                 data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    try:
        j = json.loads(raw)
    except ValueError:
        raise RuntimeError(f"not JSON (blocked?): {raw[:200]!r}")
    if j.get("code") != "000000":
        raise RuntimeError(f"Binance answered code {j.get('code')}: {j.get('message')}")
    return j.get("data")


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def rec_time(o):
    return max(o.get("orderTime") or 0, o.get("orderUpdateTime") or 0)


def rec_key(o):
    return "|".join(str(o.get(k)) for k in ("symbol", "side", "positionSide", "orderTime", "executedQty", "avgPrice"))


def fmt(x, nd=4):
    return f"{float(x):,.{nd}f}".rstrip("0").rstrip(".")


def record_msg(name, pid, o, capital=0.0):
    side, pos = (o.get("side") or "").upper(), (o.get("positionSide") or "").upper()
    qty, px = float(o.get("executedQty") or 0), float(o.get("avgPrice") or 0)
    opening = (side, pos) in (("BUY", "LONG"), ("SELL", "SHORT"))
    if opening:
        head = f"{'🟢' if pos == 'LONG' else '🔴'} {name}: OPEN/ADD {pos}"
    else:
        head = f"✅ {name}: CLOSE {pos or side}"
    lines = [head,
             f"{o.get('symbol')}  {side}  qty {fmt(qty)} @ {fmt(px)}",
             f"Volume: {qty * px:,.0f} USDT"
             + (f" = {qty * px / capital * 100:.1f}% of capital ({capital:,.0f} USDT)" if capital > 0 else ""),
             f"Time: {utc(rec_time(o))}"]
    if not opening:
        lines.append(f"Realized PnL: {float(o.get('totalPnl') or 0):+,.2f} USDT")
    lines.append(f"https://www.binance.com/en/copy-trading/lead-details/{pid}")
    return "\n".join(lines)


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(st):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--portfolio", default=PORTFOLIO_ID)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_env()
    out = print if a.dry_run else send
    st = load_state()
    if st.get("portfolio") not in (None, a.portfolio):
        st = {}                                     # different trader: start fresh
    pid = a.portfolio

    try:
        d = bapi(f"/lead-portfolio/detail?portfolioId={pid}") or {}
        recs = (bapi("/lead-portfolio/order-history",
                     {"pageNumber": 1, "pageSize": 50, "portfolioId": pid}) or {}).get("list") or []
    except Exception as e:
        fails = st.get("fails", 0) + 1
        print(f"::warning::fetch failed ({fails} in a row): {e}")
        if not a.dry_run:
            if fails == FAIL_ALERT_AFTER:
                send(f"⚠️ Lead-trade alert: can't read Binance copy-trading data "
                     f"({fails} runs in a row).\n{str(e)[:300]}")
            st["fails"] = fails
            save_state(st)
        sys.exit(0)        # no red run / email per hiccup; Telegram warns after FAIL_ALERT_AFTER

    name = d.get("nickname") or pid
    last_trade = int(d.get("lastTradeTime") or 0)
    capital = float(d.get("marginBalance") or 0)     # leader's current portfolio capital (margin balance)
    recs.sort(key=rec_time)                         # oldest first
    keys = [rec_key(o) for o in recs]

    if not a.dry_run and st.get("fails", 0) >= FAIL_ALERT_AFTER:
        send(f"✅ Lead-trade alert for {name} is working again.")

    if "seen" not in st:                            # first run: remember everything, one hello message
        newest = recs[-1] if recs else None
        msg = (f"🤖 Watching {name}'s trades (Latest Records), checked every ~5 min by GitHub Actions.\n"
               f"Last trade time: {utc(last_trade) if last_trade else '?'}")
        if newest:
            msg += "\n\nNewest record:\n" + record_msg(name, pid, newest, capital)
        out(msg)
        new = []
    else:
        seen = set(st["seen"])
        new = [o for o in recs if rec_key(o) not in seen]
        for o in new:
            out(record_msg(name, pid, o, capital))
        newest_rec = max((rec_time(o) for o in recs), default=0)
        prev_trade = st.get("last_trade_time", 0)
        if last_trade > prev_trade and not any(rec_time(o) >= last_trade - 60_000 for o in new) \
                and last_trade > newest_rec:
            out(f"⚡ {name} just traded (hidden position) at {utc(last_trade)}.\n"
                f"Details appear in Latest Records when Binance shows them.\n"
                f"https://www.binance.com/en/copy-trading/lead-details/{pid}")
        if not new and last_trade <= prev_trade:
            print(f"no new trades ({name}, last trade {utc(last_trade) if last_trade else '?'})")

    if a.dry_run:
        return
    old = [k for k in st.get("seen", []) if k not in set(keys)]
    save_state({"portfolio": pid, "nickname": name, "last_trade_time": last_trade,
                "last_trade_utc": utc(last_trade) if last_trade else None,
                "seen": (old + keys)[-KEEP_KEYS:], "fails": 0})


if __name__ == "__main__":
    main()
