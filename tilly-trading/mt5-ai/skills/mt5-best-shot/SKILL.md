---
name: mt5-best-shot
description: >-
  Check the market and give your single best idea, or say there is none. Use when the user says
  "check the market", "give me your best shot", "best trade now", "what would you trade", or
  "scan gold and bitcoin".
---

# mt5-best-shot

Give ONE best guess, honestly. "No trade" is a valid and often correct answer.

1. `market_readings` for XAUUSDm and BTCUSDm (or the symbols the person names). These are plain facts about
   price, not a prediction. Say that once.
2. `get_candles` (M15, about 24) for the symbol that looks cleanest. Find the recent swing high and low.
3. A clean setup needs the 1h trend, momentum and price level to agree. If they conflict, say NO TRADE and
   explain which readings disagree.
4. For a trade, set the stop beyond the recent swing (not inside normal M15 noise) and the target at least
   1.5 times the stop distance. Call `trade_context` with the side, stop and target and quote its flags in
   plain words. Optionally `simulate_trade_plan`.
5. Give one idea only: symbol, side, entry zone, stop, target, what would make it wrong, and the plain-words
   caveat that no strategy tested has a proven edge, so this is a best guess.
6. Only if the person says yes, `prepare_trade` with the tag `source:bestshot` (plus any `flag:` tags). The
   person must still approve the ticket. Never place, size up or skip approval, and never promise a result.
