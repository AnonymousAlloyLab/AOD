#!/usr/bin/env python3
"""Build the pinned ACGN v3.8.3 cohort in source-catalog order, with AlloyStudio annotations."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

RELEASE = "v3.8.3"
COMMIT = "0c0347d5884d7441ea826b8cc4c85345d6b01478"
HEADLINE = f"docs/experimental-results/{RELEASE}/headline"
ACGN = Path.home() / ".codex/worktrees/v383-publication/ACGN"
STUDIO = Path.home() / "Live_Programming"
OUT = Path(__file__).resolve().parents[1] / "data"
LABELS = {"BOTH": 21857, "CORRECT": 18778, "OVERCONSTRAINED": 8230, "UNDERCONSTRAINED": 12733}
STATUS = {"both": "BOTH", "under": "UNDERCONSTRAINED", "over": "OVERCONSTRAINED", "correct": "CORRECT"}
SIZE = 61598
# v3.8.3 retains the v3.8 source catalog and its stable submission IDs.
# The publication checkout and the AlloyStudio study have different membership paths.
# Bind records by the move ledger, exact path and hash, never by a bare model ID.
PIN = {
    "catalog": ("acgn", "docs/experimental-results/v3.8/native/cohort/source-catalog.tsv",
                "890c3fbff3cf0daa5a6b6c5099f43ef0c8fea290af9026824e2d68ee4fafd35d"),
    "pairs": ("acgn", f"{HEADLINE}/paired-comparisons.jsonl.gz",
              "2405c06f6b43f144414c1e32b16a4d48e83445899b31bae1699151261ddd2e33"),
    "receipt": ("acgn", f"{HEADLINE}/run-receipt.json",
                "434bf856f0b2b894c06188733fe864fc78e38167a5713d0a1649eb13d5a91d0c"),
    "moves": ("acgn", "docs/predicate-rules/reclassified.csv",
              "707cc94f2053f401226a4c72deb4b82777dff16828c6819555e09058c86fe43e"),
    "directional": ("acgn", "docs/predicate-rules/directional-checks.jsonl.gz",
                    "9d6e492bafb0d685e7527c033d6e824b4afd899078f914bbc9993012b30a4a23"),
    "prompts": ("studio", "exercises/catalogue.json",
                "d01226faae2c3a31e38f242cd5525ce96a97e896e0a74fa4be46f3d5be56a363"),
    "payloads": ("studio", "build/benchmarks/alloy4fun-v2/payloads.jsonl",
                 "f4f8956d30ae466ac7509748ebe1b74e01ecd50daad86c52ec9ef667e6abc6eb"),
    "responses": ("studio", "build/benchmarks/alloy4fun-v2/ast-full/responses.jsonl.gz",
                  "d9c26c3db9857f822942e9bba8623a2dcb74a0f5621fb78874c007579da865d5"),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def gzip_bytes(payload):
    """Keep timestamps and the gzip OS byte stable across supported Python versions."""
    stream = io.BytesIO()
    with gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(payload)
    return stream.getvalue()


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def csv_records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream, delimiter="\t" if path.suffix == ".tsv" else ",")


def indexed(rows, key, size):
    result = {}
    for row in rows:
        ident = row[key]
        check(ident not in result, f"Duplicate {key}: {ident}")
        result[ident] = row
    check(len(result) == size, f"Expected {size} rows for {key}, found {len(result)}")
    return result


def check_directions(files):
    moves = indexed(csv_records(files["moves"]), "new_path", 434)
    witnesses = indexed(records(files["directional"]), "new_path", 434)
    check(moves.keys() == witnesses.keys(), "Directional cohort mismatch")
    for path, edit in moves.items():
        w = witnesses[path]
        check(edit["old_path"] == w["old_path"], path)
        for kind in ("under", "over"):
            a = w[kind]
            check(a["sha256"] == edit["sha256"] and a["direction"] == kind, path)
            check((a["scope"], a["bitwidth"]) == (int(edit["scope"]), int(edit["bitwidth"])), path)
            check(a["sat"] == (edit[kind] == "SAT") == bool(a.get("model")), path)
            if edit["basis"] == "LATER_SAT" and a["sat"]:
                # Past operators can first distinguish a state on a later loop visit.
                check(a["time"] > 0 and 0 <= a["loop"] < a["length"], path)
        label = ("both" if w["under"]["sat"] and w["over"]["sat"] else
                 "under" if w["under"]["sat"] else "over" if w["over"]["sat"] else "correct")
        check(label == path.split("/")[1] and label != "correct", path)
    return moves


def check_original_bounds(files, catalog):
    """Recount the original command separately from the classification witnesses."""
    seen, modes = set(), Counter()
    for pair in records(files["pairs"]):
        path = pair["path"]
        check(path not in seen and pair["status"] == catalog[path]["status"], path)
        seen.add(path)
        decision, = pair["decisions"]
        bounds = {v for k, v in decision["carrierBounds"].items() if k.startswith("this/")}
        check(decision["check"] == "correct" and bounds == {3} and decision["bitwidth"] == 4, path)
        mode = {(-1, -1): "static", (1, 10): "temporal"}[decision["traceMin"], decision["traceMax"]]
        modes[mode] += 1
    check(seen == catalog.keys() and modes == {"static": 56886, "temporal": 4712}, modes)
    return modes


def load_traces(files, payloads, stats):
    """Keep AST operations as hints. Ranges are whole-node spans in UTF-16 code units."""
    traces = {}
    for result in records(files["responses"]):
        key = result["case_id"]
        check(key not in traces, key)
        p = payloads[key]
        text = (p["prefix"] + p["body"] + p["suffix"]).encode("utf-16-le")
        trace = []
        for op in result["response"]["operations"]:
            loc = op["sourceLocation"]
            term = op.get("sourceTerm", "")
            check(loc["coordinateSystem"] == "module" and loc["offsetEncoding"] == "utf-16", key)
            for span in loc["ranges"]:
                a, b = span["start"] * 2, span["end"] * 2
                check(0 <= a <= b <= len(text) and text[a:b].decode("utf-16-le") == term, key)
            if loc["ranges"]:
                stats["located"] += 1
            if len(term) > 150:
                stats["truncatedTerms"] += 1
            stats["operations"] += 1
            trace.append({"kind": op["kind"], "old": op.get("sourceOperator", ""),
                          "new": op.get("replacementOperator", ""), "term": term[:150],
                          "ranges": loc["ranges"]})
        traces[key] = trace
    check(traces.keys() == payloads.keys(), "Missing historical AST rows")
    check(stats["operations"] == 513624 and stats["located"] == 480319, stats)
    return traces


def build(roots, output):
    files = {}
    for name, (root, suffix, expected) in PIN.items():
        files[name] = roots[root] / suffix
        check(sha(files[name]) == expected, f"SHA-256 mismatch for {files[name]}")
    receipt = json.loads(files["receipt"].read_bytes())
    check(receipt["status"] == "complete" and receipt["fullManifestVerified"]
          and not receipt["git"]["dirty"], "Incomplete ACGN run")
    catalog = indexed(csv_records(files["catalog"]), "source", SIZE)
    moves = check_directions(files)
    modes = check_original_bounds(files, catalog)
    payloads = indexed(records(files["payloads"]), "case_id", SIZE)
    exercises = json.loads(files["prompts"].read_text(encoding="utf-8"))["exercises"]
    prompts = {(x["group"], x["predicate"]): x for x in exercises}
    check(len(exercises) == len(prompts) == 181 and all(x["description"].strip() for x in exercises),
          "Missing or duplicate exercise descriptions")
    stats, counts, bases, historical, transitions, coverage = [Counter() for _ in range(6)]
    traces = load_traces(files, payloads, stats)
    seen = set()
    dest = output / "corpus.jsonl.gz"
    with dest.open("wb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream,
                                                   compresslevel=6, mtime=0) as gz:
        for i, (path, cat) in enumerate(catalog.items(), 1):
            move = moves.get(path)
            old = move["old_path"] if move else path
            p = payloads.pop(old)
            code = (roots["acgn"] / "classified-data" / path).read_bytes()
            digest = hashlib.sha256(code).hexdigest()
            check(digest == p["source_sha256"] == cat["sourceSha256"], path)
            if move:
                check(digest == move["sha256"], path)
            group, directory, _ = path.split("/")
            predicate, label = cat["studentPredicate"], cat["status"]
            check(label == STATUS[directory] and cat["oraclePredicate"] == predicate + "c", path)
            check((group, predicate) == (p["group"], p["predicate"]), path)
            exercise = prompts[group, predicate]
            check(exercise["oracleBody"] == p["oracle_body"], path)
            seen.add((group, predicate))
            source = code.decode("utf-8")
            check(source.startswith(p["prefix"] + p["body"]) and p["oracle_body"] in source, path)
            for pattern in (r"check\s+correct\s*\{[^}]*\}", r"run\s+under", r"run\s+over"):
                check(len(re.findall(r"^\s*" + pattern + r"\s*$", source, re.M)) == 1, path)
            trace = traces.pop(old)
            basis = move["basis"] if move else "DEFAULT"
            counts[label] += 1
            bases[basis] += 1
            historical[p["cohort_status"]] += 1
            if p["cohort_status"] != label:
                transitions[p["cohort_status"] + " -> " + label] += 1
            if trace:
                coverage[label] += 1
            row = {"id": i, "path": path, "status": label, "group": group, "predicate": predicate,
                   "prompt": exercise["description"], "sha256": digest, "body": p["body"],
                   "oracle": p["oracle_body"], "source": source, "prefix": p["prefix"],
                   "suffix": p["suffix"], "trace": trace, "studioPath": old, "basis": basis,
                   "scope": int(move["scope"]) if move else 3,
                   "bitwidth": int(move["bitwidth"]) if move else 4}
            gz.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
    check(not traces and not payloads and seen == prompts.keys(), "Unmatched annotations")
    check(counts == LABELS and sum(transitions.values()) == 432, counts)
    check(bases == {"DEFAULT":61164, "WIDER_SAT":370, "LATER_SAT":60,
                    "ORIGINAL_SAT":2, "WIDTH_SAT":2}, bases)
    shutil.copyfile(files["directional"], output / "directional.jsonl.gz")
    provenance = {
        "acgnRelease": RELEASE,
        "acgnCommit": COMMIT,
        "producer": receipt["git"]["commit"],
        "producerJarSha256": receipt["experimentJar"]["sha256"],
        "runId": receipt["runId"],
        "studioCheckout": "286e4ecbf8ed22d991068f7ca2e5f1e3258f7818",
        "inputs": {k: {"project": r, "path": p, "sha256": h} for k,(r,p,h) in PIN.items()},
        "idOrder": "1-based ACGN v3.8 source-catalog.tsv row number excluding header",
        "rows": SIZE, "exercises": len(seen), "families": len({g for g,_ in seen}),
        "status": counts, "verifiedSourceHashes": SIZE,
        "originalCommands": {"scope": 3, "bitwidth": 4, "traceModes": modes,
                             "temporalSteps": [1, 10], "labels": ["correct", "over", "under"]},
        "classificationBasis": bases,
        "movedPaths": len(moves),
        "movedFromOriginalCorrect": Counter(STATUS[path.split("/")[1]] for path in moves),
        "historicalStudioStatus": historical, "historicalStudioStatusChanges": transitions,
        "classificationNote": "v3.8 overrides historical classifications. AlloyStudio already "
                              "corrected two of the 434 moved files. LATER_SAT uses a later state.",
        "prompt": "AlloyStudio reviewed descriptions. All 181 associated oracle bodies match "
                  "the paired source payloads, including whitespace.",
        "ast": {**stats, "nonemptyTracesByCurrentStatus": coverage,
                "note": "Hints, including insertion anchors, target a historical nearest reference. "
                        "Ranges are half-open UTF-16 module offsets for full nodes. The module is "
                        "prefix + body + suffix. Terms are clipped at 150 characters. Missing "
                        "operators are empty strings. Empty traces do not establish correctness."},
        "outputs": {name: sha(output / name) for name in ("corpus.jsonl.gz","directional.jsonl.gz")},
    }
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8")
    print(f"Verified {SIZE:,} ACGN {RELEASE} submissions across {len(seen)} exercises. {dict(counts)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acgn", type=Path, default=ACGN, help=f"ACGN {RELEASE} checkout")
    parser.add_argument("--studio", type=Path, default=STUDIO, help="AlloyStudio checkout with archive")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        build({"acgn":args.acgn, "studio":args.studio}, Path(tmp))
        for name in ("corpus.jsonl.gz", "directional.jsonl.gz", "provenance.json"):
            (Path(tmp) / name).replace(args.out / name)
