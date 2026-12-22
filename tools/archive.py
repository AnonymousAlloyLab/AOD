"""Read ACGN v3.8 directional SAT models in the same shape as World.snapshot."""
import re

_STATE = re.compile(r"-+State (\d+)( \(loop\))?-+")


def _ordered_names(relations):
    """Name atoms by their util/ordering position, independent of Alloy's atom names."""
    signature = next((s for s in ("Grade", "Position") if "this/" + s in relations), None)
    if not signature:
        return {}
    (first,) = relations["ordering/Ord<:First"]
    owner, atom = first.split("->")
    successors = {}
    for edge in relations["ordering/Ord<:Next"]:
        label, a, b = edge.split("->")
        if label != owner or a in successors:
            raise ValueError("Invalid ordering successor")
        successors[a] = b
    renames = {}
    while atom is not None:
        if atom in renames:
            raise ValueError("Cycle in util/ordering")
        renames[atom] = f"{signature}${len(renames)}"
        atom = successors.get(atom)
    if set(relations["this/" + signature]) != renames.keys():
        raise ValueError("Ordering chain does not cover its signature")
    return renames


def _frame(relations):
    rename = _ordered_names(relations)
    frame = {}
    for key, values in relations.items():
        if not key.startswith("this/"):
            continue
        name = key.removeprefix("this/").replace("<:", ".")
        if "." in name:
            frame[name] = [[rename.get(a, a) for a in t.split("->")] for t in values]
        elif name in ("Grade", "Position"):
            frame[name] = list(rename.values())
        else:
            frame[name] = values
    if not frame:
        raise ValueError("No user signatures in witness")
    return frame


def witness(d, direction: str):
    """Decode one SAT direction. Observation time may exceed the last frame on a loop."""
    if direction not in ("under", "over") or not d[direction]["sat"]:
        raise ValueError("A satisfiable under or over direction is required")
    result = d[direction]
    states, loop = [], None
    for line in result["model"].splitlines():
        header = _STATE.fullmatch(line)
        if header:
            if int(header[1]) != len(states):
                raise ValueError("Nonconsecutive state numbers")
            if header[2]:
                if loop is not None:
                    raise ValueError("Multiple loop markers")
                loop = len(states)
            states.append({})
        elif line.startswith(("this/", "ordering/Ord<:")):
            name, sep, body = line.partition("={")
            if not sep or not body.endswith("}") or name in states[-1]:
                raise ValueError(f"Malformed witness relation {name}")
            states[-1][name] = body[:-1].split(", ") if body[:-1] else []
    if loop is None or loop != result.get("loop", 0) or len(states) != result.get("length", 1):
        raise ValueError("Witness length or loop disagrees with its metadata")
    return {"instance": {"frames": [_frame(s) for s in states], "loop": loop},
            "student": direction == "under", "reference": direction == "over",
            "time": result.get("time", 0)}
