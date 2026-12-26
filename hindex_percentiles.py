#!/usr/bin/env python3
"""h-index percentiles by field and career stage, computed from h-index-distributions.csv. Standard library only.

  python3 hindex_percentiles.py "Molecular Biology" 2016 14   where an h-index of 14 stands, first paper in 2016
  python3 hindex_percentiles.py --table                       writes h-index-percentiles.csv, the whole table
  python3 hindex_percentiles.py --list                        the subfields

The figures were counted on 24 December 2026, so the career stage is 2026 minus the year of the first paper.
"""
import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
READ_ON = "2026-12-24"
READ_YEAR = 2026
STAGES = (5, 10, 15, 20, 30)
ENOUGH, LEAST, WIDEST = 150, 60, 5  # widen the years around a stage until 150 people are counted, five years at most


def load():
    with open(HERE / "subfields.csv", newline="", encoding="utf-8") as fh:
        fields = {r["subfield_id"]: (r["subfield"], r["field"], defaultdict(Counter)) for r in csv.DictReader(fh)}
    with open(HERE / "h-index-distributions.csv", newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            fields[r["subfield_id"]][2][int(r["first_paper_year"])][int(r["h_index"])] += int(r["researchers"])
    return {sid: f for sid, f in fields.items() if f[2]}


def cohort(years, start):
    """The researchers whose first paper came out around `start`, and the years they cover."""
    newest = max(years)
    start = min(start, newest)
    tally, width = Counter(years.get(start, {})), 0
    while width < 1 or (sum(tally.values()) < ENOUGH and width < WIDEST):
        width += 1
        tally += Counter(years.get(start - width, {}))
        if start + width <= newest:
            tally += Counter(years.get(start + width, {}))
    return tally, start - width, min(newest, start + width)


def quantile(tally, q):
    size, seen = sum(tally.values()), 0
    for h in sorted(tally):
        seen += tally[h]
        if seen >= q * size:
            return h


def interval(tally, q):
    """95% interval of a quantile from the order statistics of the sample."""
    size = sum(tally.values())
    spread = 1.96 * math.sqrt(q * (1 - q) / size)
    return quantile(tally, max(1 / size, q - spread)), quantile(tally, min(1, q + spread))


def table():
    out = HERE / "h-index-percentiles.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow("subfield_id subfield field years_since_first_paper first_paper_from first_paper_to researchers "
                   "h_index_p25 h_index_p50 h_index_p50_low95 h_index_p50_high95 h_index_p75 "
                   "h_index_p90 h_index_p90_low95 h_index_p90_high95 h_index_p95 read_on".split())
        for sid, (name, field, years) in sorted(load().items(), key=lambda x: x[1][0]):
            cells = [cohort(years, READ_YEAR - stage) for stage in STAGES]
            if any(sum(c[0].values()) < LEAST for c in cells):
                continue
            for stage, (tally, first, last) in zip(STAGES, cells):
                q = lambda p: quantile(tally, p)
                w.writerow([sid, name, field, stage, first, last, sum(tally.values()), q(.25), q(.5), *interval(tally, .5),
                            q(.75), q(.9), *interval(tally, .9), q(.95), READ_ON])
    print("wrote", out.name)


def main(argv):
    if argv[1:] == ["--table"]:
        return table()
    fields = load()
    if argv[1:] == ["--list"]:
        return print("\n".join(sorted(f"{name} ({field})" for name, field, _ in fields.values())))
    if len(argv) != 4:
        return print(__doc__)
    wanted, year, h = argv[1].lower(), int(argv[2]), int(argv[3])
    match = [f for f in fields.values() if f[0].lower() == wanted] or [f for f in fields.values() if wanted in f[0].lower()]
    if not match:
        return print("No such subfield. --list shows them all.")
    name, field, years = match[0]
    tally, first, last = cohort(years, year)
    size = sum(tally.values())
    if size < LEAST:
        return print(f"Only {size} researchers in {name} first published around {year}: too few to compare with.")
    below, same = sum(n for x, n in tally.items() if x < h), tally.get(h, 0)
    share = below / size
    error = 1.96 * math.sqrt(max(share * (1 - share), 1 / size) / size)
    low, high = interval(tally, .9)
    print(f"{name} ({field}), first paper {first} to {last}, {size} researchers counted on {READ_ON}")
    print(f"An h-index of {h} is higher than {100 * share:.0f}% of them (give or take {100 * error:.0f}), and {same} have the same.")
    print(f"Median {quantile(tally, .5)}, top 10% from {quantile(tally, .9)} (95% interval {low} to {high}).")


if __name__ == "__main__":
    main(sys.argv)
