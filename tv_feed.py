"""Minimal read-only TradingView chart-data client (the websocket the tradingview.com chart uses).

No login: uses the public "unauthorized_user_token", like an anonymous visitor viewing a chart.
Unofficial: TradingView can change this protocol at any time.
"""
import json
import random
import re
import string

import websocket  # pip install websocket-client

WS_URL = "wss://data.tradingview.com/socket.io/websocket"
HEADERS = ["Origin: https://www.tradingview.com"]


def _sid(prefix):
    return prefix + "".join(random.choices(string.ascii_lowercase, k=12))


def _frame(func, params):
    msg = json.dumps({"m": func, "p": params}, separators=(",", ":"))
    return f"~m~{len(msg)}~m~{msg}"


def _split(raw):
    """A websocket message can hold several ~m~len~m~payload frames."""
    return re.split(r"~m~\d+~m~", raw)[1:]


def get_bars(symbol, interval="15", n_bars=1500, timeout=30):
    """Return a list of bars [(time_utc_seconds, open, high, low, close, volume), ...], oldest first.
    symbol e.g. "BINANCE:SNDKUSDT.P"; interval in minutes as a string ("15", "240") or "D"."""
    ws = websocket.create_connection(WS_URL, header=HEADERS, timeout=timeout)
    cs = _sid("cs_")
    try:
        for func, params in (
            ("set_auth_token", ["unauthorized_user_token"]),
            ("chart_create_session", [cs, ""]),
            ("resolve_symbol", [cs, "sym_1", "=" + json.dumps({"symbol": symbol, "adjustment": "splits"})]),
            ("create_series", [cs, "s1", "s1", "sym_1", interval, n_bars]),
        ):
            ws.send(_frame(func, params))

        bars = {}
        while True:
            raw = ws.recv()
            for part in _split(raw):
                if part.startswith("~h~"):          # heartbeat: echo it back or the server closes the socket
                    ws.send(f"~m~{len(part)}~m~{part}")
                    continue
                try:
                    msg = json.loads(part)
                except ValueError:
                    continue
                m = msg.get("m")
                if m in ("symbol_error", "series_error", "critical_error", "protocol_error"):
                    raise RuntimeError(f"TradingView {m}: {msg.get('p')}")
                if m in ("timescale_update", "du"):
                    for b in msg["p"][1].get("s1", {}).get("s", []):
                        v = b["v"]
                        bars[int(v[0])] = tuple(v[:6]) if len(v) >= 6 else tuple(v[:5]) + (0.0,)
                if m == "series_completed":
                    return [bars[t] for t in sorted(bars)]
    finally:
        ws.close()
