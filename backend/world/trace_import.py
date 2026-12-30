"""Draw the map from real calls: OpenTelemetry (OTLP/JSON) or Jaeger traces become the dependency graph.

A call from a span in service A to a child span in service B means "A depends on B". Rules, printed back to the user:
  * producer -> consumer spans (message queues) become ASYNC edges, every other call is SYNC;
  * a database or queue that sends no spans of its own still shows up, if the caller's span names it (`db.system`, `messaging.system`);
  * how often a call was seen is kept, so a rare path is visible as rare;
  * a service that never sent a span is NOT on the map. Traces only show what is instrumented and what was used.
Use as a library (`traces_to_world`) or `python -m backend.world.trace_import traces.json --graph mygraph`.
"""
import argparse
import json
from collections import Counter

from backend.world.compose_import import DATA, MAX_EDGES, MAX_SERVICES, NAME_RE

MAX_SPANS = 200_000


def _attrs(items):
    """OTLP: [{key, value: {stringValue: ..}}]   Jaeger: [{key, value}]"""
    out = {}
    for a in items if isinstance(items, list) else []:
        if isinstance(a, dict) and isinstance(a.get("key"), str):
            v = a.get("value")
            out[a["key"]] = next(iter(v.values()), None) if isinstance(v, dict) else v
    return out


def _otlp(doc):
    for rs in doc["resourceSpans"]:
        service = _attrs((rs.get("resource") or {}).get("attributes")).get("service.name")
        for ss in rs.get("scopeSpans") or rs.get("instrumentationLibrarySpans") or []:
            for s in ss.get("spans") or []:
                kind = str(s.get("kind", "")).upper().replace("SPAN_KIND_", "")
                yield service, s.get("traceId"), s.get("spanId"), s.get("parentSpanId"), {"4": "PRODUCER", "5": "CONSUMER"}.get(kind, kind), _attrs(s.get("attributes"))


def _jaeger(doc):
    for t in doc["data"]:
        names = {k: p.get("serviceName") for k, p in (t.get("processes") or {}).items()}
        for s in t.get("spans") or []:
            tags = _attrs(s.get("tags"))
            parent = next((r.get("spanID") for r in s.get("references") or [] if r.get("refType") in ("CHILD_OF", "FOLLOWS_FROM")), None)
            yield names.get(s.get("processID")), t.get("traceID"), s.get("spanID"), parent, str(tags.get("span.kind", "")).upper(), tags


def read_spans(text):
    """One JSON document, or one per line (what the OpenTelemetry collector's file exporter writes)."""
    try:
        try:
            docs = [json.loads(text)]
        except ValueError:
            docs = [json.loads(line) for line in text.splitlines() if line.strip()]
    except (ValueError, RecursionError):
        raise ValueError("not valid JSON")
    spans = []
    for doc in docs:
        try:
            if not isinstance(doc, dict):
                raise TypeError
            reader = _otlp(doc) if "resourceSpans" in doc else _jaeger(doc) if "data" in doc else None
            if reader is None:
                raise ValueError("no traces found: expected OpenTelemetry `resourceSpans` or Jaeger `data`")
            for s in reader:
                spans.append(s)
                if len(spans) > MAX_SPANS:
                    raise ValueError(f"too many spans; the limit is {MAX_SPANS}")
        except (AttributeError, TypeError, KeyError):
            raise ValueError("this does not look like OpenTelemetry or Jaeger JSON")
    return spans


def call_graph(spans):
    """[(service, trace, span, parent, kind, tags)] -> services, Counter{(caller, callee, 'sync'|'async')}"""
    owner = {(t, i): (svc, kind) for svc, t, i, _p, kind, _tags in spans}
    has_child = {(t, p) for _s, t, _i, p, _k, _tags in spans if p}
    services, calls = {s[0] for s in spans if s[0]}, Counter()
    for svc, t, i, p, kind, tags in spans:
        up = owner.get((t, p))
        if svc and up and up[0] and up[0] != svc:
            calls[(up[0], svc, "async" if "PRODUCER" in (up[1], kind) or kind == "CONSUMER" else "sync")] += 1
        system = tags.get("db.system") or tags.get("db.system.name") or tags.get("messaging.system")
        if svc and isinstance(system, str) and (t, i) not in has_child:           # a store that sends no spans itself
            peer = next((tags[k] for k in ("peer.service", "server.address", "net.peer.name") if isinstance(tags.get(k), str)), system)
            services.add(peer)
            calls[(svc, peer, "async" if "messaging.system" in tags else "sync")] += 1
    return services, calls


def traces_to_world(text, name="imported"):
    services, calls = call_graph(read_spans(text))
    if not services:
        raise ValueError("no service names found in the traces")
    if len(services) > MAX_SERVICES or len(calls) > MAX_EDGES:
        raise ValueError(f"too many services or calls ({len(services)}, {len(calls)}); the limits are {MAX_SERVICES} and {MAX_EDGES}")
    bad = [str(s)[:40] for s in services if not isinstance(s, str) or not NAME_RE.match(s)]        # names are untrusted: see docs/SECURITY.md
    if bad:
        raise ValueError(f"service names may only have letters, digits, . _ -: {bad[:3]}")
    called = {b for _a, b, _k in calls}
    sync = {(a, b) for a, b, k in calls if k == "sync"}
    deps = [dict(src=a, dst=b, kind=k) for a, b, k in sorted(calls) if k == "sync" or (a, b) not in sync]
    layer = lambda s: "data" if any(d in s.lower() for d in DATA) else "edge" if s not in called else "api"
    notes = [f"{a} -> {b}: {n} calls seen" for (a, b, _k), n in calls.most_common()]
    notes.append("only services that sent spans, or that a span names, are on the map")
    world = dict(name=name, teams=[dict(name="imported", channel="#imported")], deps=deps,
                 services=[dict(name=s, layer=layer(s), tier=2, language="unknown", monitored=layer(s) != "data", team="imported") for s in sorted(services)],
                 people=[dict(name="You", handle="you", team="imported", timezone="UTC", on_call=True)],      # placeholder owner
                 features=[], customers=[], runbooks=[], deploys=[], incidents=[], lessons=[])
    return world, notes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--graph", default="imported")
    a = ap.parse_args(argv)
    from backend.graph.db import drop_graph, get_graph
    from backend.world.loader import load_world
    world, notes = traces_to_world(open(a.file).read(), a.graph)
    drop_graph(a.graph)
    load_world(get_graph(a.graph), world)
    print(f"loaded {len(world['services'])} services, {len(world['deps'])} edges into graph {a.graph!r}")
    for n in notes:
        print(" note:", n)


if __name__ == "__main__":
    main()
