# Gold Swing Breakout (MetaTrader 5, XAUUSD)

`GoldSwingBreakout.mq5` trades XAUUSD on H4 candles, one position at a time. It uses no grid, martingale or averaging down.

## Rules

| | Buy | Sell |
|---|---|---|
| Daily trend | H4 close above the 200-day average | H4 close below it |
| Entry | H4 close above the high of the previous 60 bars (about 10 trading days) | H4 close below the low of the previous 60 bars |
| Stop | 3 x ATR(20) from entry, then trails 3 x ATR behind the best price | Same, mirrored |
| Early exit | H4 close below the 30-bar low | H4 close above the 30-bar high |

- Risk is 1% of balance per trade. Position size is capped at 2x the balance.
- If the smallest lot would risk more than that, the trade is skipped.
- Entries are skipped while the spread is unusually wide (above 20% of ATR).
- The bot closes its position and stops at a 20% drawdown, checked once per H4 bar. To resume, set `InpResetHalt` to true once, then back to false.

## Install

1. In MT5: File > Open Data Folder > `MQL5/Experts`. Copy the `.mq5` file there.
2. Open it in MetaEditor and press F7. It should show 0 errors.
3. In MT5, open an XAUUSD chart (any timeframe), drag the bot onto it and turn on Algo Trading.

The PC or VPS must stay on. The stop loss sits at the broker, but trailing needs the bot running.

## Test it before using it

1. Strategy Tester: XAUUSD, H4, "Every tick based on real ticks", from 2019 to today. The rules were never tested on those years, so this is the real exam.
2. Check that the test includes your broker's swap and commission.
3. Run it on a demo account for at least 2 to 3 months.

Do not use it with real money if the 2019-to-today test loses money or its drawdown goes far beyond 10% at 1% risk.

## Backtest, 2007 to February 2019

The bot's code was run in a simulator on hourly OANDA bid/ask prices (from the QuantConnect Lean repository). Costs included the real spread, $0.05 slippage per side, and swap estimated at the US interest rate plus 2.5% a year.

| | Yearly return | Worst drawdown |
|---|---|---|
| Bot, 1% risk (default) | 2.3% | -7% |
| Bot, 2% risk, 4x size cap | 4.5% | -14% |
| Bot, 3% risk, 5x size cap, no drawdown halt | 6.4% | -20% |
| Holding gold | 6.2% | -45% |
| S&P 500 with dividends (approx.) | 7.9% | -56% |

At 1% risk: 231 trades (about 19 a year), 40% winners, average hold 4 to 5 days.

## Known weaknesses

- It did not beat the S&P 500's return at any risk level tested.
- 56% of the profit came from 2013. Several years were flat or slightly negative.
- A 4 x ATR stop instead of 3 cut the return to 1.0% a year.
- The rules were picked after seeing both halves of the data, so expect live results to be weaker.
- The code has not been compiled in MetaEditor or run in MT5 itself.
- The daily average depends on the broker's day close. Results were weaker when the day boundary was shifted. Most brokers use New York close (GMT+2/+3), which matches the test.
