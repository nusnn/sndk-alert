"""Telegram alert when EMA50 crosses EMA200 on SNDKUSDT 15m (TradingView data).

Runs once and exits (GitHub Actions calls it every 15 minutes). Read-only: no exchange account, no orders.
  python sndk_alert.py             check and send a message if there is a new cross
  python sndk_alert.py --dry-run   print what it sees, send nothing, don't touch state.json
  python sndk_alert.py --test      send a test message to Telegram
Env: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID (from GitHub Secrets, or a local .env file).
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from tv_feed import get_bars

SYMBOL = "BINANCE:SNDKUSDT.P"
NAME = "SNDKUSDT"
INTERVAL = "15"            # minutes
BAR_SEC = 15 * 60
FAST, SLOW = 50, 200
N_BARS = 1500
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")


def load_env():
    for path in (os.path.join(HERE, ".env"), os.path.join(HERE, "..", ".env")):   # alert_bot/.env or project/.env
        if not os.path.exists(path):
            continue
        for line in open(path, encoding="utf-8"):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def ema(values, span):
    """Same as pandas ewm(span, adjust=False).mean(), used in the backtest."""
    a, out = 2 / (span + 1), []
    for x in values:
        out.append(x if not out else a * x + (1 - a) * out[-1])
    return out


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def send(text):
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise SystemExit("TELEGRAM_TOKEN / TELEGRAM_CHAT_ID not set")
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=20) as r:
        if not json.loads(r.read()).get("ok"):
            raise RuntimeError("Telegram did not accept the message")


def analyse():
    for attempt in range(3):
        try:
            bars = get_bars(SYMBOL, INTERVAL, N_BARS)
            break
        except Exception as e:
            if attempt == 2:
                raise
            print(f"TradingView fetch failed ({e}), retrying")
            time.sleep(5)
    now = time.time()
    bars = [b for b in bars if b[0] + BAR_SEC <= now]          # closed candles only
    if len(bars) < SLOW + 50:
        raise RuntimeError(f"only {len(bars)} closed bars received")
    closes = [b[4] for b in bars]
    f, s = ema(closes, FAST), ema(closes, SLOW)
    side = ["LONG" if a > b else "SHORT" for a, b in zip(f, s)]
    crosses = [i for i in range(SLOW, len(bars)) if side[i] != side[i - 1]]   # skip EMA warm-up
    return bars, f, s, side, crosses


def message(bars, side, i):
    t_close = bars[i][0] + BAR_SEC
    if side[i] == "LONG":
        head = f"🟢 {NAME} 15m: EMA{FAST} crossed ABOVE EMA{SLOW} → LONG (close short, open long)"
    else:
        head = f"🔴 {NAME} 15m: EMA{FAST} crossed BELOW EMA{SLOW} → SHORT (close long, open short)"
    return f"{head}\nCandle closed {utc(t_close)} at {bars[i][4]:,.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()
    load_env()

    if args.test:
        send(f"✅ Test message from the {NAME} EMA {FAST}/{SLOW} 15m alert bot")
        print("test message sent")
        return

    try:
        bars, f, s, side, crosses = analyse()
    except Exception as e:
        print(f"ERROR: {e}")
        if not args.dry_run:
            try:
                send(f"⚠️ {NAME} alert bot could not read TradingView data: {e}")
            except Exception:
                pass
        sys.exit(1)

    last = len(bars) - 1
    print(f"{SYMBOL} last closed bar {utc(bars[last][0])}  close {bars[last][4]:,.2f}  "
          f"EMA{FAST} {f[last]:,.3f}  EMA{SLOW} {s[last]:,.3f}  side {side[last]}")
    for i in crosses:
        print(f"  cross -> {side[i]:5} candle closed {utc(bars[i][0] + BAR_SEC)}  close {bars[i][4]:,.2f}")
    if not crosses:
        print("no cross in the loaded bars")
        return
    i = crosses[-1]
    cross_t = bars[i][0]

    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if args.dry_run:
        print("state:", state or "none", "| would send:" if state.get("last_cross_time") != cross_t else "| nothing new")
        if state.get("last_cross_time") != cross_t:
            print(message(bars, side, i))
        return

    if not state:
        send(f"🤖 {NAME} EMA {FAST}/{SLOW} 15m alert bot started.\nCurrent side: {side[last]} since "
             f"{utc(cross_t + BAR_SEC)} (cross at {bars[i][4]:,.2f}). Last close {bars[last][4]:,.2f}.")
    elif cross_t > state.get("last_cross_time", 0):
        for j in crosses:                       # every cross since the last alert (a late run can see two)
            if bars[j][0] > state["last_cross_time"]:
                send(message(bars, side, j))
                print(f"alert sent: {side[j]} at {utc(bars[j][0] + BAR_SEC)}")
    else:
        print("no new cross")
        return
    json.dump({"last_cross_time": cross_t, "side": side[i], "cross_close": bars[i][4],
               "cross_candle_close_utc": utc(cross_t + BAR_SEC)}, open(STATE, "w"), indent=2)


if __name__ == "__main__":
    main()
