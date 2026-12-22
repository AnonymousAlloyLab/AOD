"""Small, explicit views of the evidence an AOD explanation may use."""

from collections import Counter
from math import prod


# Every field in the usual scope of three fits in full, even ternary ones.
_FULL_LIMIT = 48
_SAMPLE_SIZE = 12


def _field(rows, types, members):
    domains = [members[name] for name in types]
    if not isinstance(rows, list) or len(rows) > prod(map(len, domains)):
        raise ValueError("Check the number of tuples in each relation.")
    seen = set()
    for row in rows:
        if (not isinstance(row, list) or len(row) != len(types)
                or any(not isinstance(a, str) or a not in domain
                       for a, domain in zip(row, domains))):
            raise ValueError("Each tuple must use the declared types in column order.")
        seen.add(tuple(row))
    if len(seen) != len(rows):
        raise ValueError("Remove duplicate tuples.")
    if len(rows) <= _FULL_LIMIT:
        return dict(count=len(rows), complete=True, tuples=[row.copy() for row in rows])

    # Spread examples across the relation. Keep exact totals for every
    # source, including atoms with no outgoing tuples. Never imply that
    # an unlisted tuple is absent from a sampled field.
    counts = Counter(row[0] for row in rows)
    sample = [rows[i * (len(rows) - 1) // (_SAMPLE_SIZE - 1)].copy()
              for i in range(_SAMPLE_SIZE)]
    return dict(count=len(rows), complete=False, sampleTuples=sample,
                countsBySource={a: counts[a] for a in sorted(domains[0])})


def _snapshot(schema, time, instance):
    """Check structure without requiring a finished edit or running Alloy."""
    if not isinstance(instance, dict) or instance.keys() != {"frames", "loop"}:
        raise ValueError("Expected only the instance frames and loop.")
    frames, loop = instance["frames"], instance["loop"]
    if (not isinstance(frames, list) or not 1 <= len(frames) <= schema["maxSteps"]
            or type(loop) is not int or not 0 <= loop < len(frames)):
        raise ValueError("Check the number of frames and the loop target.")

    sigs, fields = schema["sigs"], schema["fields"]
    names = {item["name"] for item in sigs + fields}
    scope = schema["scope"]
    # Alloy can name atoms after a concrete subtype. The editor creates
    # root-named atoms and permits changing their subtype afterwards.
    allowed = {}
    for sig in sigs:
        if sig["kind"] == "top":
            root = sig["name"]
            prefixes = [root] + [s["name"] for s in sigs
                                 if s["kind"] == "extends" and root in s["parents"]]
            allowed[root] = {f"{p}${i}" for p in prefixes for i in range(scope)}
    trace = {root: set() for root in allowed}
    result = []
    for number, frame in enumerate(frames, 1):
        if not isinstance(frame, dict) or frame.keys() != names:
            raise ValueError("Provide exactly the declared sets and relations for each frame.")
        members = {}
        for sig in sigs:
            name = sig["name"]
            atoms = frame[name]
            if (not isinstance(atoms, list) or len(atoms) > scope
                    or any(not isinstance(a, str) for a in atoms)
                    or len(set(atoms)) != len(atoms)):
                raise ValueError("Use distinct atom names within the scope of each set.")
            members[name] = set(atoms)
        for sig in sigs:
            name = sig["name"]
            if name in allowed:
                trace[name].update(members[name])
                if len(trace[name]) > scope or not trace[name] <= allowed[name]:
                    raise ValueError("Unknown atom or too many atoms across the trace.")
            elif not members[name] <= set().union(*(members[p] for p in sig["parents"])):
                raise ValueError("Every subset member must belong to a parent set.")
        sets = {}
        for sig in sigs:
            name = sig["name"]
            values = frame[name].copy()
            if sig["ordered"]:
                # The solver encodes rank in the numeric suffix, independent
                # of iteration order. Show the same order as the editor.
                values.sort(key=lambda a: int(a.rsplit("$", 1)[1]))
            sets[name] = dict(count=len(values), members=values)
        relations = {f["name"]: _field(frame[f["name"]], f["types"], members) for f in fields}
        result.append(dict(frame=number, sets=sets, fields=relations))

    # Absolute observation time is zero-based. The UI numbers frames from 1.
    def frame_at(t):
        return 1 + (t if t < len(frames) else loop + (t - loop) % (len(frames) - loop))

    snapshot = dict(frames=result, observedFrame=frame_at(time),
                    loopToFrame=loop + 1 if schema["temporal"] else None)
    if schema["temporal"]:
        snapshot["framesThroughObservation"] = [frame_at(t) for t in range(time + 1)]
        snapshot["nextFrame"] = frame_at(time + 1)
    return snapshot


def build_evidence(case, kind, instance):
    """Take a trusted catalog case and just the edited or displayed instance.

    Only the original pair gets the submitted predicate and its known labels.
    A question or a remaining witness is never accompanied by a solution.
    """
    if kind not in ("pair", "question", "witness"):
        raise ValueError("Unknown explanation type.")
    schema, time = case["schema"], case["time"]
    evidence = dict(kind=kind, prompt=case["prompt"], scope=case["scope"],
                    bitwidth=case["bitwidth"], time=time, temporal=schema["temporal"])
    evidence["sets"] = {
        s["name"]: dict(kind=s["kind"], parents=list(s["parents"]),
                        ordered=s["ordered"], variable=s["variable"])
        for s in schema["sigs"]
    }
    evidence["fields"] = {
        f["name"]: dict(types=list(f["types"]), variable=f["variable"])
        for f in schema["fields"]
    }
    snapshot = _snapshot(schema, time, instance)
    if kind == "pair":
        original = _snapshot(schema, time, case["original"])
        # In v3.8, only incorrect submissions start with a disagreement.
        reference = case["accept"]
        original["referenceAccepts"] = reference
        original["studentAccepts"] = reference if case["status"] == "CORRECT" else not reference
        evidence.update(submittedBody=case["body"].strip(), original=original, edited=snapshot)
    else:
        evidence["instance"] = snapshot
    return evidence
