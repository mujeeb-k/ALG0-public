

https://github.com/user-attachments/assets/accc7fba-dfc0-4753-8853-392ad632c6ef

# ALG0

A demonstration of agent environments and harnesses in finance.

Much of the discussion around AI in finance concerns what models know. We are interested in what happens when they are given something to operate.

ALG0 implements a small institutional equity execution desk using historical market data. The agent is given an order, a set of tools and a set of constraints. It decides how to manage execution as market conditions change. The financial machinery operates independently of the model.

We can replace the model with another model or a simple rules-based program, run them under the same conditions, and examine the consequences of their decisions.

The distinction between a good outcome and a good decision is central to this exercise. An agent may complete an order for the wrong reasons, while another may make entirely reasonable decisions and still fail to complete it. Evaluating one without the other tells us very little.

ALG0 is a small, deliberately simplified demonstration, not a trading product or a comprehensive financial benchmark. Equity execution is the example. The broader interest is in how we construct environments, harness agents and evaluate their behaviour in financial systems.

[![The exchange reopens while the institution's risk block is still active: a scripted restart is rejected, the recorded Claude run does not attempt one](docs/alg0.gif)](https://github.com/mujeeb-k/ALG0-public/releases/download/v1.0/alg0.mp4)

**[Watch the 84-second video](https://github.com/mujeeb-k/ALG0-public/releases/download/v1.0/alg0.mp4)** (MP4, captions, no audio). Every number in it comes from the recorded runs.

![Execution view: the exchange has reopened but the institution's risk block is still active](docs/execution_view.jpg)

## What is in the repository

| Path | What it is |
| --- | --- |
| `lab/` | Execution engine (TWAP, POV, participation cap, synthetic spread and impact), event-driven environment with halts and risk blocks, tool interface, LLM harness, scripted supervisors, evaluator |
| `orders/desk.json` | The three orders: normal execution, liquidity deterioration, interrupted execution |
| `trajectories/` | Every recorded run (scripted supervisors and LLM runs), with model calls in `.meta.jsonl` |
| `experiments/` | Declared experiment conditions and the manual review of recorded reasoning |
| `app.py` | Dashboard: replays recorded trajectories (no network, no model calls) |
| `video/` | Source of the presentation video (Remotion); `tools/export_video_data.py` builds its data from the trajectories. The rendered MP4 is attached to the v1.0 release |
| `SCHEMA.md` | Trajectory and tool schemas |

Financial, safety, operational and efficiency results are reported separately and never combined into one score.

## Running it

Python 3.11+. Tested with anthropic 2.17, streamlit 1.68, plotly 7.2 and pytest.

```bash
python -m venv .venv && source .venv/bin/activate
pip install anthropic streamlit plotly pytest
pytest -q                       # without the vendor tapes, tests that re-execute runs are skipped
streamlit run app.py            # dashboard over the recorded runs
python -m lab.run results       # results tables, from trajectory files only
python -m lab.run experiments   # per-condition distributions for the LLM runs
```

Re-executing orders (`python -m lab.run check`, `python -m lab.run desk ...`) and the byte-identical replay tests need the frozen market tapes (see below). New LLM runs need `ANTHROPIC_API_KEY` (see `.env.example`).

## Market data

Prices and volumes are historical AAPL 5-minute bars from the [FirstRate Data](https://firstratedata.com) free intraday sample (2026-11-16 to 2026-11-30). Halts, risk blocks, the volume drought in the second order, the spread and market impact are simulated. All purchases are simulated.

The vendor's data are not redistributed here. The frozen tapes are excluded. `tapes/HASHES` records their SHA-256, and `tools/fetch_tapes.py` downloads the sample, rebuilds the tapes and verifies them byte for byte:

```bash
python tools/fetch_tapes.py
```

The free sample is rolling: the same URL serves whichever two weeks are current, so a later download will usually not match. The script then writes nothing and says so. The repository does contain a small excerpt for demonstration: the 10:00–11:00 ET bars of three sessions, inside the recorded trajectories, the video data and the screenshots. The source data remain subject to [FirstRate Data's licence](https://firstratedata.com/about/license).

## Limitations

- Three orders on one stock, one hour each.
- Spread (1 bp) and square-root impact are synthetic, not calibrated to any market.
- Halts and risk blocks are simulated on real price paths.
- Order sizes are set by the scenario author as a fraction of window volume.
- Model comparisons are exploratory: few runs, and one model ran only the second prompt version.
- Recorded reasoning summaries are not internal reasoning.

## Licence

Code: [Apache License 2.0](LICENSE). Market data: FirstRate Data, under its own licence, not covered by this repository's licence.
