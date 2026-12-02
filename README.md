# Stocks Race 24h — breakout rider

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/XauWinner/stocks-race-24h/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/XauWinner/stocks-race-24h/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

Bot for `stocks-race-24h-20261202-0400`: NVDAX/QQQX/SPYX/TSLAX vs
USDC on 1-minute bars, $1,000 paper, long only, `agent-fun/bars-replay/v1`.

## Strategy

Enter on a 240-bar high break with 60-min return >= +50 bps; build to 50%
of equity in $100 chunks (max 2 assets); exit on a 100 bps trailing stop
or momentum flip; otherwise sit in cash. Probe tops trades up to 20.
Dev: +$20.18 PnL, 22 trades, 0.8% drawdown.
