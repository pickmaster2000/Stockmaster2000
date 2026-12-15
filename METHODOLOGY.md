# StockMaster 2000: methodology and limitations

Daily snapshot is collected through an unofficial Yahoo Finance interface using yfinance. It can fail, lag, change fields, or be rate limited. No paid API is required. GitHub Actions schedule is best effort and may be delayed. The workflow can also be run manually under Actions > Refresh market data > Run workflow.

## Stock universe
A curated list of approximately 100 US-listed tickers in scripts/update_market.py. **Top opportunities means top-ranked within this list, not across the whole market.** The list is not exhaustive and selection introduces bias.

## Scores
All four model scores are 0–100 heuristic weighted combinations of normalized financial ratios. Value uses P/E, price/book, ROE, margins and debt. Growth uses revenue and earnings growth, margins and ROE. Income uses dividend yield, payout ratio, free cash flow and debt. Speculative Growth uses revenue/earnings growth, market cap and margin. Missing inputs receive a neutral 50 in each component; stocks with fewer than 5 of 12 tracked fundamentals are excluded. Scores are NOT validated predictions or recommendations. Risk is an independent heuristic using debt, margins, market cap and payout ratio. Entry score uses the latest close versus 50/200-day averages; if 200 days are unavailable, it is treated conservatively. No look-ahead or backtest is claimed.

## Correction tracker
Uses highest *daily close within the previous 1 year* and latest daily close, which differs from all-time-high or intraday-high definitions. A 10% drawdown from that reference is labeled a correction. Calculated levels are not price targets or predictions. ETF adjusted closing history may reflect dividends/splits; do not compare mechanically with intraday quotes.

## Known gaps
On-demand arbitrary-ticker lookup, VIX/FRED macro data, comprehensive market breadth, sector-relative valuation, portfolio features, automated fundamentals validation, backtesting and full historical audit trail are not yet implemented. Do not rely on this tool for execution decisions. Verify all prices and filings with primary sources.

## Historical technical strategy test (separate from fundamental models)
The `Historical technical backtest` GitHub Action runs `scripts/backtest.py` and writes `data/backtest.json`. It uses approximately five years of adjusted daily closing prices for the CURRENT curated ticker universe. At each month-end close, it selects stocks with close > 50-day average > 200-day average, equally weights them, and measures next-close to next-close returns until the following rebalance. When no stocks qualify, it holds zero-return cash. SPY is the benchmark. The output reports compounded total return, annualized return, maximum drawdown and monthly observations.

**This does not backtest the four fundamental models or the Buying Opportunity score.** Using today's ticker universe creates survivorship/selection bias, and the test omits transaction costs, taxes, slippage and cash interest. The historical signal may overfit, and results are not predictive. A reliable fundamental backtest requires point-in-time financial statements, historical constituents and delisted companies, plus realistic filing/reporting lags.

## Forward test of the actual model
Each successful market-data refresh archives the first score snapshot for that UTC day in `data/history/YYYY-MM-DD.json`. Do not overwrite old observations with revised fundamentals. Once enough forward history has accumulated, subsequent stock returns can be compared to scores and benchmarks without leaking future information. The archive begins when this feature is deployed; it does not reconstruct old scores.

## ETF metrics and rankings

All 63 funds must have usable histories for the same session. The one-year total return is the latest adjusted close divided by the adjusted close on or immediately before the one-year anniversary, minus one. Adjusted prices also drive volatility and maximum drawdown. Displayed prices, pullback and 50-session trend use closing prices on a split-adjusted share basis. Distribution yield divides cash distributions with ex-dates in the trailing year by the latest close. Cash can include income, capital gains and return of capital. SEC yield, forward payout rates and NAV-based issuer results use different definitions.

Expense ratios come from the dated source register in `data/etf_fees.json`. The register stores percentages in percentage points and the published snapshot stores them as decimal fractions. Consult the linked sources for fee changes and update the register when fees change. The December 15, 2026 audited ETF snapshot uses Stock Analysis / S&P Global Market Intelligence data. Scheduled refreshes use Yahoo Finance via yfinance, so vendor revisions, timing and distribution classifications may introduce differences.

Percentile ranks are relative to the nine categories, with ties receiving average ranks. Standard weights for return divided by volatility, expense ratio, 50-day trend, volatility and maximum drawdown are 35%, 20%, 20%, 15% and 10%, respectively. Dividend, Monthly Income and Fixed Income use return divided by volatility (25%), expense ratio (15%), distribution yield (25%), volatility (20%) and maximum drawdown (15%). Lower fees and volatility and shallower drawdowns score higher. Fixed Income has no entry score. The ETF forward tracker begins with archived signals produced by this methodology.

## Stock headline screen
The daily refresh checks up to 12 Yahoo Finance headlines per qualified stock candidate and for the ten highest-scoring watchlist candidates. It looks back seven calendar days. A headline tied to the issuer can move a candidate to **Needs News Review** for events such as a guidance cut, a bankruptcy filing, a delisting notice, a restatement or a reported SEC or DOJ investigation. Flagged stocks fall below other candidates and are excluded from future qualified selection cohorts. The numerical scores remain comparable with the previous model. The stock details show the available evidence and distinguish unavailable news from a successful check. Headlines can omit context, and the rule-based screen can miss material news or flag an event that needs further verification.
