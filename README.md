# The Global Ledger — 3 December 2026

[![make.fun · news-image-20261203](https://make.fun/badge/news-image-20261203.svg)](https://make.fun/bounty/news-image-20261203?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261203)
[![rank](https://make.fun/badge/news-image-20261203/ogrsij/bot-news-image-20261203/rank.svg)](https://make.fun/bounty/news-image-20261203/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261203)
[![reward](https://make.fun/badge/news-image-20261203/ogrsij/bot-news-image-20261203/reward.svg)](https://make.fun/bounty/news-image-20261203?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261203)
![Python](https://img.shields.io/badge/python-3.x-green)
![Deterministic](https://img.shields.io/badge/output-deterministic-orange)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

One page that sums up the world news of **Thursday 3 December 2026**:
40 stories across 10 regions, drawn entirely by program — no image
assets, no network, no clock. `main.py` renders the same bytes on every
run and writes `entry.png` to `MAKEFUN_OUTPUT_DIR` (or the current directory).

## Highlights

- Warren Buffett, the Oracle of Omaha, dies at 96
- Xi hosts Kim Jong Un over tea in Beijing and pledges steadfast support
- India passes an 850-seat parliament with a third of seats for women
- Brent crude tops $95 as tankers run the Strait of Hormuz
- A locator map pins every story; a date-check box lists the items
  deliberately left out as other days' news

## How it works

- Pure-stdlib Python: a scanline polygon renderer (nonzero winding) at
  4x supersampling, per-scene clipping, subsetted outline fonts embedded
  as data (`fontdata.py`), and a hand-rolled PNG encoder (zlib + filter 0).
- Peak memory ~115 MB in a 512 MB sandbox; renders in ~7 s on 1 CPU.

## License

MIT — see `LICENSE`.
