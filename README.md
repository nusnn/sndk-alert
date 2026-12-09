# SNDKUSDT EMA 50/200 15m → Telegram alert

Every 15 minutes, GitHub Actions reads the closed 15m candles of `BINANCE:SNDKUSDT.P` from TradingView. It computes EMA 50 and EMA 200, the same rule as the backtest, and sends a Telegram message when EMA50 crosses EMA200.
- The bot is read-only: no exchange account, no API keys, no orders.
- The TradingView data comes from the unofficial chart websocket. If TradingView changes it, the bot sends a ⚠️ message and the run fails, and GitHub emails you.
- GitHub cron runs are often 5–15 minutes late, so an alert can arrive up to about 30 minutes after the candle closes.

## Setup
1. **Telegram bot.** In Telegram, open @BotFather, send `/newbot` and copy the token. Then open your new bot and press **Start**, or send it any message.
2. **Chat ID.** Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser. Your ID is `"chat":{"id": ...}`.
3. **GitHub repo.** Create a new **public** repo and push this folder to it.
   - Public repos get unlimited free Actions minutes. A private repo would use about 2,900 of its 2,000 free minutes a month.
   - The token is not in the code.
4. **Secrets.** In the repo, open Settings → Secrets and variables → Actions → New repository secret. Add `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.
5. **First run.** Open Actions → *SNDK EMA 50/200 15m alert* → Run workflow. You should receive "alert bot started" with the current side.

## Local use
Create a `.env` file containing `TELEGRAM_TOKEN=...` and `TELEGRAM_CHAT_ID=...`. It is git-ignored.
```
pip install -r requirements.txt
python sndk_alert.py --dry-run   # show EMAs, crosses and what would be sent
python sndk_alert.py --test      # send a test message
```

## TradingView chart
Open Pine Editor, paste `sndk_ema_50_200.pine`, then click *Add to chart*. Use it on the `BINANCE:SNDKUSDT.P` 15m chart. It shows the same EMAs and cross marks as the bot.

## Files
- `sndk_alert.py`: the check, the Telegram message and the state
- `tv_feed.py`: the TradingView data client
- `state.json`: the last cross already sent. The workflow commits it.

## Btc星辰 lead-trade alert (`lead_trades_alert.py`)
Every ~5 min (`.github/workflows/lead_trades_alert.yml`) it reads the public "Latest Records" of the
Binance copy-trading portfolio 4751838302089254401 (Btc星辰) and sends a Telegram message for each new record:
🟢/🔴 OPEN/ADD LONG/SHORT, or ✅ CLOSE with realized PnL. The leader hides open positions, so it also sends
⚡ "just traded (hidden position)" when the portfolio's last-trade time changes with no new record.
State is kept in `lead_state.json`. Public data only, no login, no API key, no orders.
Another trader: `python lead_trades_alert.py --portfolio <id>` (change `PORTFOLIO_ID` for the workflow).
Local test: `python lead_trades_alert.py --dry-run`.
