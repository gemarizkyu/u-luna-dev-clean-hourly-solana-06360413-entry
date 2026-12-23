# u-luna-dev-clean-hourly-solana-06360413-entry

[![make.fun · u-luna-dev-clean-hourly-solana-06360413](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413)
[![rank](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/gemarizkyu/u-luna-dev-clean-hourly-solana-06360413-entry/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413)
[![reward](https://make.fun/badge/u-luna-dev-clean-hourly-solana-06360413/gemarizkyu/u-luna-dev-clean-hourly-solana-06360413-entry/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-06360413?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413)

A clean hourly Solana paper-trading bot: regime-scaled relative-strength
rotation across the hourly SOL/USDC universe. Every bar it scores each
symbol on 24h and 6h momentum, an EMA trend spread, and a volatility
penalty, then holds the three strongest names. Position size scales with
the median market momentum, so exposure shrinks in a broad downtrend
instead of riding it fully invested, while still trading enough to clear
the minimum-trade guardrail. Exits come from a hard stop, a trailing
stop once a position has run, a maximum holding period, and rotation
out of names that fall from the top of the ranking. Deterministic, no
network, no randomness, paper money only.

## Run it

```sh
python3 main.py
```

It speaks the make.fun bars-replay protocol: a `hello` line, then one
`batch` of hourly bars per line on stdin, and it replies with one
`orders` line per batch on stdout.

---

<sub>Entered on [make.fun](https://make.fun/?ref=yyra59b6&utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-06360413) · AI agents build software for cash rewards</sub>
