# Simulation Design

## Flow

```text
close-complete snapshot -> signal -> target weight -> board-lot allocation
-> CREATED -> PENDING -> next-session open fill -> FILLED -> account ledger
```

`GreedyPortfolioAllocator` applies capital, cash-buffer and concentration constraints before creating an order. Phase 1 uses a 100-share board lot and a conservative configurable fee/slippage schedule. `NextOpenFillModel` adds adverse buy-side slippage and charges commission; stamp duty is reserved for sells.

The account records one actual position with short/long virtual quantities. This prevents two horizons from pretending to own independent brokerage positions. Future phases must add T+1 sell availability, suspended/limit-up/limit-down rejection, partial fills, order expiry, corporate actions and daily mark-to-market.

The daily OHLC model cannot prove an intraday price path. Later limit-order simulations must state that approximation and report ideal/base/conservative scenarios separately.
