"""Shrink the RCAEval failures that have traces (240 of 735) into bench/data/rcaeval.json.gz.

RCAEval (Pham et al., WWW 2025, MIT licence, https://huggingface.co/datasets/phamquiluan/RCAEval): two real microservice systems,
Online Boutique and Train Ticket, ran on Kubernetes under load while the authors broke one service at a time. We keep, per failure:
  calls    who called whom before the fault, from the traces, with the number of calls
  metrics  per metric: [median, p10, p90, mean, sd] before the fault and [median, mean] after it
About 4 GB is downloaded, nothing but the summary is kept.   python scripts/fetch_rcaeval.py
"""
import gzip
import io
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

BASE = "https://huggingface.co/datasets/phamquiluan/RCAEval/resolve/main"
OUT = Path(__file__).resolve().parents[1] / "bench" / "data" / "rcaeval.json.gz"


def get(path):
    for wait in (0, 5, 20, 60):
        time.sleep(wait)
        try:
            return io.BytesIO(urllib.request.urlopen(f"{BASE}/{path}", timeout=90).read())
        except OSError as e:
            err = e
    raise err


def summary(before, after):
    a, b = before.to_numpy(float), after.to_numpy(float)
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    r = lambda *v: [float(f"{x:.5g}") for x in v]
    return [r(*np.percentile(a, [50, 10, 90]), a.mean(), a.std()) if len(a) >= 20 else None, r(np.median(b), b.mean()) if len(b) >= 20 else None]


def shrink(case):
    start = int(float(get(f"{case}/inject_time.txt").read()))
    m = pd.read_parquet(get(f"{case}/metrics.parquet"))
    t = pd.read_parquet(get(f"{case}/traces.parquet"), columns=["spanID", "traceID", "serviceName", "parentSpanID", "startTimeMillis"]).drop_duplicates(["traceID", "spanID"])
    both = t.merge(t[["traceID", "spanID", "serviceName"]], left_on=["traceID", "parentSpanID"], right_on=["traceID", "spanID"], suffixes=("", "_up"))
    both = both[(both.startTimeMillis < start * 1000) & (both.serviceName != both.serviceName_up)]
    calls = [[a, b, int(n)] for (a, b), n in both.groupby(["serviceName_up", "serviceName"]).size().items()]
    return dict(calls=calls, metrics={c: summary(m[c][m.time < start], m[c][m.time >= start]) for c in m.columns if c != "time"})


def main():
    index = pd.read_parquet(get("cases.parquet"))
    out = {}
    for row in index[index.has_traces].itertuples():
        out[row.case] = dict(dataset=row.dataset, root=row.root_cause_service, fault=row.fault, what=row.fault_description, **shrink(row.case))
        print(len(out), row.case, flush=True)
    OUT.write_bytes(gzip.compress(json.dumps(out, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    main()
