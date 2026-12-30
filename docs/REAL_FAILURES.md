# Real systems, really broken

The benchmark in [BENCHMARK.md](BENCHMARK.md) uses failures we made up. This page uses failures that happened in running systems.

**The data.** [RCAEval](https://huggingface.co/datasets/phamquiluan/RCAEval) (Pham et al., WWW 2025, MIT licence): the authors ran Online Boutique and Train Ticket on Kubernetes under load, broke one service at a time (CPU, memory, disk, sockets, slow network, lost packets, bugs in the code) and recorded everything. 240 of the 735 failures have traces, so we can draw the map. These are real measurements of real software, but somebody broke it on purpose. It is not a company's outage.

**The map comes from the traces.** Nobody drew it. For Online Boutique it found 9 of the 15 calls we know, and no wrong one. The other 6 are missing because those services send no traces.

**Rules.** Everything was chosen on RE2-OB. The other three sets were run once, afterwards. No model is used.

| Culprit ranked first | map (Blast Radius today) | biggest change, no map | both, equal weight |
|---|---|---|---|
| RE2-OB, used for practice | 75/90 | 84/90 | 87/90 |
| RE2-TT, never seen system | 59/90 | 83/90 | **84/90** |
| RE3-OB, bugs in code | **18/30** | 17/30 | **18/30** |
| RE3-TT, bugs in code, never seen system | 0/30 | **6/30** | 1/30 |
| **held out, all** | 77/150 | **106/150** | 103/150 |

## What this says, plainly
- **The map alone finds the culprit in about half of the real failures it had not seen** (77 of 150). In our made-up benchmark it was 87 to 89%. Real systems are messier: every service gets a little slower, and a broken one does not always hurt its callers.
- **Blaming the service whose numbers moved the most is better** (106 of 150), and it needs no map. Adding the map to it did not help overall (103).
- **Bugs in the code are where all three fail**, above all in Train Ticket. The numbers barely move, the answer is in the logs. We do not read logs.
- In our made-up world a broken service can be silent because nobody monitors it. Here every service is measured, and that is exactly when the simple way wins. We have not tested real failures with some of the monitoring switched off.
- So the product does not use "biggest change" yet: it only gets alerts, not metrics. That is the next thing to build.

## Run it
`python -m bench.real_failures` (a few seconds, no database, no key). Every single answer is in [bench/results/real_failures.json](../bench/results/real_failures.json). `scripts/fetch_rcaeval.py` makes the 1.2 MB summary from the original data.
