import unittest

from validate import validate


def sig(name, kind="top", parents=(), **flags):
    return {"name": name, "kind": kind, "parents": list(parents), "mult": "set",
            "abstract": False, "ordered": False, "variable": False, **flags}


def field(name, *types, variable=False):
    return {"name": name, "types": types, "variable": variable}


def schema(sigs, fields=(), temporal=False, scope=3):
    return {"sigs": sigs, "fields": list(fields), "scope": scope,
            "temporal": temporal, "maxSteps": 10 if temporal else 1}


def instance(*frames, loop=0):
    return {"frames": list(frames), "loop": loop}


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.files = schema([sig("File"), sig("Trash", "in", ["File"]),
                             sig("Protected", "in", ["File"])],
                            [field("File.link", "File", "File")])
        self.frame = {"File": ["File$0", "File$1"], "Trash": ["File$0"],
                      "Protected": ["File$0"], "File.link": [["File$0", "File$1"]]}

    def test_frame_shape_and_loop(self):
        self.assertIsNone(validate(self.files, instance(self.frame)))
        for value in [None, {}, instance(), instance(None), instance({}),
                      instance({**self.frame, "Spare": []}), instance(self.frame, self.frame),
                      instance(self.frame, loop=1), instance(self.frame, loop=False),
                      instance(self.frame, loop=-1), instance(self.frame, loop="0")]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(self.files, value)

    def test_atoms_tuples_and_containment(self):
        for changes in [
            {"File": None}, {"Trash": "File$0"}, {"File": ["A$0", "A$0"]},
            {"File": ["File$0", "File$1", "Item$2", "Item$3"]},
            {"Trash": ["File$2"]}, {"Trash": ["File$0", "File$0"]},
            {"File.link": None}, {"File.link": [None]}, {"File.link": ["File$0"]},
            {"File.link": [["File$0"]]}, {"File.link": [["File$0", "File$2"]]},
            {"File.link": [["File$0", []]]}, {"File.link": self.frame["File.link"] * 2}
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(self.files, instance({**self.frame, **changes}))
        for invalid in ("", "A", "A$-1", "A$0\n", "x$1}", "A$1+X$2", 0, [], {}):
            with self.subTest(atom=invalid), self.assertRaises(ValueError):
                validate(schema([sig("A")]), instance({"A": [invalid]}))

    def test_abstract_partition_and_subset_overlap(self):
        s = schema([sig("Source", abstract=True), sig("User", "extends", ["Source"]),
                    sig("Institution", "extends", ["Source"]), sig("Work")])
        frame = {"Source": ["User$0", "Institution$0"], "User": ["User$0"],
                 "Institution": ["Institution$0"], "Work": []}
        validate(s, instance(frame))
        for change in [{"Source": ["User$0"]}, {"User": []}, {"User": frame["Source"]},
                       {"Work": ["User$0"]}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(s, instance({**frame, **change}))
        # Unlike sibling extensions, independent subset signatures may overlap.
        validate(self.files, instance(self.frame))

    def test_signature_multiplicity(self):
        for mult, bad in [("one", []), ("some", []), ("lone", ["W$0", "W$1"])]:
            s = schema([sig("W"), sig("begin", "in", ["W"], mult=mult)])
            validate(s, instance({"W": ["W$0"], "begin": ["W$0"]}))
            with self.subTest(mult=mult), self.assertRaises(ValueError):
                validate(s, instance({"W": ["W$0", "W$1"], "begin": bad}))

    def test_ordered_and_ternary(self):
        s = schema([sig("Grade", ordered=True), sig("Person"), sig("Course")],
                   [field("Course.grades", "Course", "Person", "Grade")], scope=2)
        frame = {"Grade": ["Grade$0", "Grade$1"], "Person": ["Person$0"], "Course": ["Course$0"],
                 "Course.grades": [["Course$0", "Person$0", "Grade$0"]]}
        validate(s, instance(frame))
        for change in [{"Grade": ["Grade$0"]}, {"Grade": ["Grade$0", "Grade$2"]},
                       {"Course.grades": [["Person$0", "Course$0", "Grade$0"]]}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(s, instance({**frame, **change}))

    def test_field_multiplicities_per_owner(self):
        for name, target, mult in [
            ("Work.ids", "Id", "some"), ("Work.source", "Source", "one"),
            ("Photo.date", "Day", "one"), ("Component.position", "Position", "one"),
            ("Robot.position", "Position", "one"), ("Track.signal", "Signal", "lone"),
            ("Train.pos", "Track", "lone")
        ]:
            owner = name.split(".")[0]
            s = schema([sig(owner), sig(target)], [field(name, owner, target)])
            frame = {owner: ["A$0", "A$1"], target: ["B$0", "B$1"],
                     name: [["A$0", "B$0"], ["A$1", "B$0"]]}
            validate(s, instance(frame))
            for values, permitted in [([["A$0", "B$0"]], mult == "lone"),
                                      (frame[name] + [["A$1", "B$1"]], mult == "some")]:
                with self.subTest(field=name, values=values):
                    changed = instance({**frame, name: values})
                    if permitted:
                        validate(s, changed)
                    else:
                        with self.assertRaises(ValueError):
                            validate(s, changed)

    def test_variable_file_scope_and_links(self):
        s = schema([sig("File", variable=True)],
                   [field("File.link", "File", "File", variable=True)], temporal=True, scope=2)
        frame = {"File": ["File$0", "File$1"], "File.link": []}
        changed = {"File": ["File$1"], "File.link": [["File$1", "File$1"]]}
        validate(s, instance(frame, changed, loop=1))
        with self.assertRaisesRegex(ValueError, "across all frames"):
            validate(s, instance(frame, {**frame, "File": ["File$2"]}))
        with self.assertRaises(ValueError):
            validate(s, instance(*([frame] * 11)))
        links = {"File.link": [["File$0", "File$0"], ["File$0", "File$1"]]}
        validate(self.files, instance({**self.frame, **links}))
        with self.assertRaisesRegex(ValueError, "at most one"):
            validate(s, instance({**frame, **links}))

    def test_static_sets_ignore_order_and_reject_changes(self):
        s = {**self.files, "temporal": True, "maxSteps": 10}
        frame = {**self.frame, "File.link": [["File$0", "File$1"], ["File$1", "File$0"]]}
        reordered = {k: list(reversed(v)) for k, v in frame.items()}
        validate(s, instance(frame, reordered))
        for change in [{"Trash": []}, {"File.link": []}]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "static"):
                validate(s, instance(frame, {**frame, **change}))
