"""Validate edited snapshots against declarations before Alloy evaluates model facts."""
from collections import Counter, defaultdict
import re

_ATOM = re.compile(r"[A-Za-z][A-Za-z0-9_]*\$[0-9]+")

# Non-set fields in the 17 v3.8 families, checked per owner atom. File.link is
# declared lone in trash_ltl and set in the two static trash exercises.
_FIELD_MULT = {
    "Work.ids": "some", "Work.source": "one",
    "Component.position": "one", "Robot.position": "one",
    "Photo.date": "one", "Track.signal": "lone", "Train.pos": "lone",
}


def _cardinality(label, mult, size):
    if mult == "one" and size != 1:
        raise ValueError(f"{label} needs exactly one member.")
    if mult == "lone" and size > 1:
        raise ValueError(f"{label} allows at most one member.")
    if mult == "some" and not size:
        raise ValueError(f"{label} needs at least one member.")


def _signature(sig, values, scope):
    name = sig["name"]
    if not isinstance(values, list) or any(not isinstance(a, str) or not _ATOM.fullmatch(a)
                                           for a in values):
        raise ValueError(f"Use a list of atom names such as {name}$0 for {name}.")
    atoms = set(values)
    if len(atoms) != len(values):
        raise ValueError(f"Remove duplicate atoms in {name}.")
    _cardinality(name, sig["mult"], len(atoms))
    if sig["ordered"] and atoms != {f"{name}${i}" for i in range(scope)}:
        raise ValueError(f"Keep all ordered atoms from {name}$0 through {name}${scope - 1}.")
    return atoms


def _relation(field, values, atoms, group):
    name, types = field["name"], field["types"]
    if not isinstance(values, list):
        raise ValueError(f"Use a list of tuples for {name}.")
    tuples = set()
    for row in values:
        if not isinstance(row, list) or len(row) != len(types):
            raise ValueError(f"Each {name} tuple needs {len(types)} atoms.")
        for i, (atom, sig) in enumerate(zip(row, types), 1):
            if not isinstance(atom, str) or atom not in atoms[sig]:
                raise ValueError(f"Column {i} of {name} needs an atom in {sig}.")
        tuples.add(tuple(row))
    if len(tuples) != len(values):
        raise ValueError(f"Remove duplicate tuples in {name}.")
    mult = _FIELD_MULT.get(name)
    if name == "File.link" and (group == "trash_ltl" or field["variable"]):
        mult = "lone"
    if mult:
        counts = Counter(row[0] for row in tuples)
        for owner in sorted(atoms[types[0]]):
            _cardinality(f"{name} for {owner}", mult, counts[owner])
    return tuples


def _frame(schema, frame, top, static):
    signatures, fields, scope = schema["sigs"], schema["fields"], schema["scope"]
    if not isinstance(frame, dict):
        raise ValueError("Each frame needs a mapping of signatures and fields.")
    expected = {item["name"] for item in signatures + fields}
    missing = expected - frame.keys()
    if missing:
        raise ValueError(f"Add an entry for {min(missing)}, even if empty.")
    if frame.keys() != expected:
        raise ValueError("Remove entries outside the declared signatures and fields.")

    atoms = {s["name"]: _signature(s, frame[s["name"]], scope) for s in signatures}
    children = defaultdict(set)
    for s in signatures:
        name = s["name"]
        members = atoms[name]
        if s["kind"] == "top":
            # A variable top-level signature may lose or gain atoms, but the
            # union over the whole trace must still fit its fixed scope.
            top[name].update(members)
            if len(top[name]) > scope:
                raise ValueError(f"{name} allows at most {scope} distinct atoms across all frames.")
            for other, seen in top.items():
                if other != name and seen & members:
                    raise ValueError(f"{name} and {other} cannot share atoms.")
            continue
        parents = s["parents"]
        if not members <= set().union(*(atoms[p] for p in parents)):
            raise ValueError(f"Every {name} atom must also be in {' or '.join(parents)}.")
        if s["kind"] == "extends":
            siblings = children[parents[0]]
            if siblings & members:
                raise ValueError(f"{name} cannot share atoms with another extension of {parents[0]}.")
            siblings.update(members)

    for s in signatures:
        name = s["name"]
        if s["abstract"] and children[name] != atoms[name]:
            raise ValueError(f"Assign every {name} atom to one of its extensions.")

    for item in signatures + fields:
        name = item["name"]
        value = atoms[name] if name in atoms else _relation(item, frame[name], atoms, schema.get("group"))
        if not item["variable"] and static.setdefault(name, value) != value:
            raise ValueError(f"{name} is static and must match the first frame.")


def validate(schema, instance) -> None:
    """Check declarations for this corpus. Model-specific facts still require Alloy."""
    if not isinstance(instance, dict) or instance.keys() != {"frames", "loop"}:
        raise ValueError("Provide the frames and loop index of the instance.")
    frames, loop = instance["frames"], instance["loop"]
    if not isinstance(frames, list) or not frames:
        raise ValueError("Provide at least one frame.")
    if not schema["temporal"] and len(frames) != 1:
        raise ValueError("A static instance needs exactly one frame.")
    if len(frames) > schema["maxSteps"]:
        raise ValueError(f"This trace allows at most {schema['maxSteps']} frames.")
    if type(loop) is not int or not 0 <= loop < len(frames):
        raise ValueError(f"Choose a loop index from 0 through {len(frames) - 1}.")
    top, static = defaultdict(set), {}
    for i, frame in enumerate(frames):
        try:
            _frame(schema, frame, top, static)
        except ValueError as error:
            if schema["temporal"]:
                raise ValueError(f"Frame {i} (zero-based). {error}") from error
            raise
