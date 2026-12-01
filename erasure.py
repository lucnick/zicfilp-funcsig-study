# erasure.py -- what C++ class erasure costs in the func-sig scheme.
#
# Reads:  data/*.csv        (written by extract.py; programs with no C++ methods are skipped)
# Writes: results/erasure.md
#
# func-sig mangles every C++ instance method with a dummy class "v" (signature starts
# with "M1v"), so same-signature methods of unrelated classes share one label. Over the
# landing-pad methods, this compares three ways of grouping them:
#   1. label                   what func-sig does (class erased)
#   2. keep class if safe      non-virtual methods by (label, class), virtual ones by label.
#                              A virtual call through a base pointer must reach the
#                              overrides in every subclass, so it cannot use the class.
#   3. (label, class)          class kept everywhere. Too fine for virtual methods (it
#                              would break virtual calls), so an upper bound.
# A sound class-keeping scheme (virtual methods keyed by their hierarchy's base class)
# lies between 2 and 3. Virtual = in_vtable column from extract.py. It also reports
# destructors: the psABI draft gives all of them the signature FvPvE = void(void*),
# the same as plain void(void*) functions such as libc free().

import csv
import glob
import os
import statistics
from collections import defaultdict

DATA_GLOB = "data/*.csv"
OUT_PATH = "results/erasure.md"
TOP = 5          # biggest method labels to list
EXAMPLES = 4     # example classes / functions listed


def class_of(demangled):
    # "ns::Klass<T>::method(args) const" -> "ns::Klass<T>"
    # 1. Walk back from the last ")" to the "(" that opens the parameter list.
    i = demangled.rfind(")")
    depth = 0
    while i >= 0:
        if demangled[i] == ")":
            depth += 1
        elif demangled[i] == "(":
            depth -= 1
            if depth == 0:
                break
        i -= 1
    name = demangled[:i]
    # 2. The class is everything before the last top-level "::" (or before "::operator").
    cut = name.rfind("::operator")
    if cut < 0:
        depth = 0
        j = len(name) - 1
        while j > 0:
            if name[j] in ">)":
                depth += 1
            elif name[j] in "<(":
                depth -= 1
            elif depth == 0 and name[j - 1:j + 1] == "::":
                cut = j - 1
                break
            j -= 1
    klass = name[:cut]
    # 3. Function templates print their return type first ("void ns::K::f<int>"):
    #    keep only what follows the last top-level space.
    depth = 0
    for j in range(len(klass) - 1, -1, -1):
        if klass[j] in ">)":
            depth += 1
        elif klass[j] in "<(":
            depth -= 1
        elif depth == 0 and klass[j] == " ":
            return klass[j + 1:]
    return klass


def median(values):
    if not values:
        return float("nan")
    return statistics.median(values)


def group_stats(groups):
    # groups: {key: [rows]} -> (number of groups, largest group, and the function-weighted
    # median group size over all methods, non-virtual methods, virtual methods)
    sizes = []
    weighted = {"all": [], "0": [], "1": []}   # one entry per method: its group's size
    for key in groups:
        size = len(groups[key])
        sizes.append(size)
        for row in groups[key]:
            weighted["all"].append(size)
            weighted[row["in_vtable"]].append(size)
    return (len(groups), max(sizes), median(weighted["all"]), median(weighted["0"]),
            median(weighted["1"]))


def group_methods(lpad_rows):
    # Groups the landing-pad instance methods the three ways listed at the top.
    # Returns three {key: [rows]} dicts (groupings 1, 2, 3) and {label: set of classes}.
    by_label = defaultdict(list)
    by_safe = defaultdict(list)          # grouping 2: class kept for non-virtual methods
    by_label_class = defaultdict(list)
    classes_of_label = defaultdict(set)
    for row in lpad_rows:
        if row["signature"].startswith("M1v"):
            klass = class_of(row["demangled"])
            by_label[row["label"]].append(row)
            by_label_class[(row["label"], klass)].append(row)
            classes_of_label[row["label"]].add(klass)
            if row["in_vtable"] == "1":
                by_safe[("virtual", row["label"])].append(row)
            else:
                by_safe[("non-virtual", row["label"], klass)].append(row)
    return by_label, by_safe, by_label_class, classes_of_label


def analyze(path):
    lpad_rows = []
    defined = set()
    declared_void_ptr = {}     # mangled name -> demangled, for declared void(void*) functions
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row["kind"] != "declare":
                defined.add(row["function"])      # define or alias
                if row["kind"] == "define" and row["has_lpad"] == "1":
                    lpad_rows.append(row)
            elif row["signature"] == "FvPvE":
                declared_void_ptr[row["function"]] = row["demangled"]
    external_void_ptr = []     # declared but defined nowhere in the program (e.g. libc free)
    for name in declared_void_ptr:
        if name not in defined:
            external_void_ptr.append(declared_void_ptr[name])

    by_label, by_safe, by_label_class, classes_of_label = group_methods(lpad_rows)
    if not by_label:
        return None

    lines = ["## " + lpad_rows[0]["program"], ""]
    methods = 0
    virtual = 0
    all_classes = set()
    for lab in by_label:
        methods += len(by_label[lab])
        all_classes.update(classes_of_label[lab])
        for row in by_label[lab]:
            virtual += int(row["in_vtable"])
    lines.append("Landing-pad functions: %d. Instance methods (signature `M1v...`): %d, from "
                 "%d classes: %d virtual (in a vtable), %d non-virtual." % (
                     len(lpad_rows), methods, len(all_classes), virtual, methods - virtual))
    lines += ["", "| Grouping | Groups | Largest group | Fn-weighted median: all methods | "
              "non-virtual | virtual |", "|---|---|---|---|---|---|"]
    lines.append("| 1. label (func-sig, class erased) | %d | %d | %g | %g | %g |"
                 % group_stats(by_label))
    lines.append("| 2. keep class if safe (non-virtual by class) | %d | %d | %g | %g | %g |"
                 % group_stats(by_safe))
    lines.append("| 3. (label, class) everywhere (upper bound) | %d | %d | %g | %g | %g |"
                 % group_stats(by_label_class))

    lines += ["", "Biggest method labels and how many classes each merges:", ""]
    biggest = sorted(by_label, key=lambda lab: (-len(by_label[lab]), int(lab)))[:TOP]
    for lab in biggest:
        names = sorted(classes_of_label[lab])
        in_vtable = 0
        for row in by_label[lab]:
            in_vtable += int(row["in_vtable"])
        lines.append("- label %s: %d methods (%d virtual) from %d classes, signature `%s`. "
                     "E.g. %s" % (lab, len(by_label[lab]), in_vtable, len(names),
                                  by_label[lab][0]["signature"], ", ".join(names[:EXAMPLES])))

    destructors = []
    other_void_ptr = []
    for row in lpad_rows:
        if row["signature"] == "FvPvE":
            if "::~" in row["demangled"]:
                destructors.append(row["demangled"])
            else:
                other_void_ptr.append(row["demangled"])
    lines += ["", "Destructors (all get `FvPvE` = void(void*)):", "",
              "- landing-pad destructors: %d" % len(destructors),
              "- other landing-pad `void(void*)` functions in the same class: %d (e.g. %s)" % (
                  len(other_void_ptr), ", ".join(sorted(other_void_ptr)[:EXAMPLES])),
              "- external `void(void*)` functions (declared, defined outside the program) "
              "sharing the label: %d (e.g. %s)" % (
                  len(external_void_ptr), ", ".join(sorted(external_void_ptr)[:EXAMPLES]))]
    return lines


def main():
    lines = ["# C++ class erasure", "", "Generated by `erasure.py` from `data/*.csv`.", ""]
    for path in sorted(glob.glob(DATA_GLOB)):
        section = analyze(path)
        if section:
            lines += section + [""]
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w") as f:
        f.write("\n".join(lines))
    print("wrote", OUT_PATH)


if __name__ == "__main__":    # plots.py imports group_methods() without running this
    main()
