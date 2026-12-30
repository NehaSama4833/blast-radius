"""Real systems, really broken: 240 failures from RCAEval (Online Boutique and Train Ticket on Kubernetes, one service broken at a time).

    python -m bench.real_failures            # no database, no model, a few seconds; writes bench/results/real_failures.json

The map is drawn from the traces before the fault. A service "alerts" when its latency or errors are far from normal.
Three ways to name the culprit:
  map          what Blast Radius does: which service explains the alerts best (coverage x precision)
  change       no map at all: the service whose numbers moved the most, resources (CPU, memory, disk, sockets) included
  map+change   the two added up, equal weight
Everything was chosen on RE2-OB. RE2-TT, RE3-OB and RE3-TT were run once, after that. RE3 are bugs in the code, not broken machines.
"""
import gzip
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from backend.tools.ranking import f1

HERE = Path(__file__).resolve().parent
PRACTICE, HELD_OUT = ("RE2-OB",), ("RE2-TT", "RE3-OB", "RE3-TT")
PAIN, RESOURCES = ("latency-50", "latency-90", "error"), ("cpu", "mem", "diskio", "socket")
NOT_A_SERVICE = ("istio", "jaeger", "passthrough", "unknown", "loadgenerator", "rabbitmq-exporter", "main")
SAME = {"frontendservice": "frontend", "frontend-external": "frontend"}      # traces and metrics use different names
ALERT = 10                                                                   # this many normal spreads above normal


def name(s):
    return SAME.get(s, s)


def moved(before, after, kind):
    """How far a metric rose, counted in its own normal spread."""
    if after is None:
        return 0.0
    if before is None:
        return 30.0 if kind == "error" and after[1] > 1e-3 else 0.0             # errors where there never were any
    mid, low, high, mean, sd = before
    floor = 0.02 if kind == "error" else 0.02 * abs(mid) + 1e-3 if kind == "cpu" else 0.05 * abs(mid) + 1e-6
    rise = (after[0] - mid) / math.hypot(max((high - low) / 2.56, 1e-9), floor)
    if kind == "error":
        rise = max(rise, (after[1] - mean) / math.hypot(sd, 0.02))
    return max(0.0, rise)


def read(case):
    pain, change = defaultdict(float), defaultdict(float)
    for key, (before, after) in case["metrics"].items():
        service, _, kind = key.rpartition("_")
        if kind not in PAIN + RESOURCES or service.startswith(NOT_A_SERVICE):
            continue
        x, s = moved(before, after, kind), name(service)
        change[s] = max(change[s], x)
        pain[s] = max(pain[s], x if kind in PAIN else 0.0)
    calls = {(name(a), name(b)) for a, b, n in case["calls"] if n >= 5 and name(a) != name(b)}
    return pain, change, calls


def map_scores(pain, calls):
    services = set(pain) | {s for c in calls for s in c}
    needs = {s: {b for a, b in calls if a == s} for s in services}

    def below(s):
        seen, todo = {s}, [s]
        while todo:
            for n in needs[todo.pop()] - seen:
                seen.add(n)
                todo.append(n)
        return seen
    reach = {s: below(s) for s in services}
    hurt_by = {s: {u for u in services if s in reach[u]} for s in services}
    alerting = {s for s, x in pain.items() if x >= ALERT} or {max(pain, key=pain.get)}
    score = {}
    for s in services:
        explained = hurt_by[s] & alerting
        if explained:
            score[s] = f1(len(explained) / len(alerting), len(explained) / len(hurt_by[s] & set(pain)))
    return score, hurt_by


def rank(case, method):
    pain, change, calls = read(case)
    if method == "change":
        return sorted(change, key=lambda s: (-change[s], s))
    score, hurt_by = map_scores(pain, calls)
    if method == "map":
        return sorted(score, key=lambda s: (-round(score[s], 4), -len(hurt_by[s]), s))
    top = max(math.log1p(5), *(math.log1p(x) for x in change.values()))
    return sorted(change, key=lambda s: (-(score.get(s, 0) + math.log1p(change[s]) / top), s))


def main():
    cases = json.loads(gzip.decompress((HERE / "data" / "rcaeval.json.gz").read_bytes()))
    rows = []
    for cid, case in cases.items():
        for method in ("map", "change", "map+change"):
            order = rank(case, method)
            root = name(case["root"])
            rows.append(dict(case=cid, dataset=case["dataset"], fault=case["fault"], method=method, answer=order[0], root=root,
                             place=order.index(root) + 1 if root in order else None))
    summary = {}
    for group, sets in [(d, (d,)) for d in PRACTICE + HELD_OUT] + [("held out, all", HELD_OUT)]:
        for method in ("map", "change", "map+change"):
            r = [x for x in rows if x["dataset"] in sets and x["method"] == method]
            summary.setdefault(group, {})[method] = dict(n=len(r), first=sum(x["place"] == 1 for x in r), top3=sum((x["place"] or 99) <= 3 for x in r))
    (HERE / "results" / "real_failures.json").write_text(json.dumps(dict(summary=summary, cases=rows), indent=1) + "\n")
    print(f"{'':16}" + "".join(f"{m:>22}" for m in ("map", "change", "map+change")))
    for g, s in summary.items():
        print(f"{g:16}" + "".join(f"{v['first']:>10}/{v['n']} (top3 {v['top3']})".rjust(22) for v in s.values()))
    seen = Counter((name(a), name(b)) for c in cases.values() if c["dataset"] == "RE2-OB" for a, b, _n in c["calls"])
    from backend.world.boutique import DEPS
    known = {(a, b) for a, b, _k in DEPS}
    print(f"map of Online Boutique from traces: {len(set(seen) & known)} of {len(known)} known calls found, {len(set(seen) - known)} wrong")
    return summary


if __name__ == "__main__":
    main()
