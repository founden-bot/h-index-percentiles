#!/usr/bin/env python3
"""h-index percentiles by field and career stage, computed from h-index-distributions.csv or live via Frontier.
Standard library only (no third-party dependencies).

  frontier-percentiles "Molecular Biology" 2016 14   where an h-index of 14 stands, first paper in 2016
  frontier-percentiles --orcid 0000-0001-9161-999X   live OpenAlex + career-stage percentile snapshot
  frontier-percentiles --orcid 0000-0001-9161-999X --json
  frontier-percentiles --table                       writes h-index-percentiles.csv, the whole table
  frontier-percentiles --list                        the subfields

The offline table was counted from OpenAlex on 24 December 2026 (DOI 10.5281/zenodo.25645435, CC BY 4.0),
so the career stage is 2026 minus the year of the first paper.
"""
import csv
import json
import math
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
API_BASE = "https://frontierresearch.co/api/percentile"
READ_ON = "2026-12-24"
READ_YEAR = 2026
STAGES = (5, 10, 15, 20, 30)
ENOUGH, LEAST, WIDEST = 150, 60, 5  # widen the years around a stage until 150 people are counted, five years at most


def has_local_csvs():
    return (HERE / "subfields.csv").is_file() and (HERE / "h-index-distributions.csv").is_file()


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


def fetch_api(params, as_md=False):
    query = dict(params)
    if as_md:
        query["format"] = "md"
    url = f"{API_BASE}?{urllib.parse.urlencode(query)}"
    req = urllib.request.Request(url, headers={"User-Agent": "frontier-percentiles-python/2026.12.1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", "replace")
        raise SystemExit(f"HTTP {err.code}: {body}")
    except urllib.error.URLError as err:
        raise SystemExit(f"Network error contacting {API_BASE}: {err.reason}")


def lookup_orcid(identifier, as_json=False):
    raw = fetch_api({"orcid": identifier}, as_md=not as_json)
    print(raw)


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
    args = argv[1:]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    if not args or args[0] in ("-h", "--help"):
        return print(__doc__)
    if args[0] == "--orcid" and len(args) == 2:
        return lookup_orcid(args[1], as_json=as_json)
    if args == ["--table"]:
        if not has_local_csvs():
            raise SystemExit("Clone https://github.com/founden-bot/h-index-percentiles to rebuild CSVs offline.")
        return table()
    if args == ["--list"]:
        if has_local_csvs():
            fields = load()
            return print("\n".join(sorted(f"{name} ({field})" for name, field, _ in fields.values())))
        data = json.loads(fetch_api({}, as_md=False))
        return print("\n".join(f"{d['name']} ({d['subfields']} subfields)" for d in data.get("disciplines", [])))
    if len(args) != 3:
        return print(__doc__)
    wanted, year_or_stage, h = args[0], int(args[1]), int(args[2])
    if not has_local_csvs():
        stage = READ_YEAR - year_or_stage if year_or_stage >= 1950 else year_or_stage
        nearest = min(STAGES, key=lambda s: abs(s - stage))
        print(fetch_api({"field": wanted, "stage": str(nearest), "h": str(h)}, as_md=not as_json))
        return
    fields = load()
    match = [f for f in fields.values() if f[0].lower() == wanted.lower()] or [f for f in fields.values() if wanted.lower() in f[0].lower()]
    if not match:
        return print("No such subfield. --list shows them all.")
    name, field, years = match[0]
    start_year = year_or_stage if year_or_stage >= 1950 else READ_YEAR - year_or_stage
    tally, first, last = cohort(years, start_year)
    size = sum(tally.values())
    if size < LEAST:
        return print(f"Only {size} researchers in {name} first published around {start_year}: too few to compare with.")
    below, same = sum(n for x, n in tally.items() if x < h), tally.get(h, 0)
    share = below / size
    error = 1.96 * math.sqrt(max(share * (1 - share), 1 / size) / size)
    low, high = interval(tally, .9)
    if as_json:
        print(json.dumps({
            "subfield": name, "field": field, "first_paper_from": first, "first_paper_to": last,
            "researchers": size, "read_on": READ_ON, "h_index": h,
            "pct_below": round(100 * share, 1), "pct_margin95": round(100 * error, 1),
            "median_p50": quantile(tally, .5), "top10_p90": quantile(tally, .9),
            "top10_p90_low95": low, "top10_p90_high95": high,
            "doi": "https://doi.org/10.5281/zenodo.25645435",
        }, indent=2))
        return
    print(f"{name} ({field}), first paper {first} to {last}, {size} researchers counted on {READ_ON}")
    print(f"An h-index of {h} is higher than {100 * share:.0f}% of them (give or take {100 * error:.0f}), and {same} have the same.")
    print(f"Median {quantile(tally, .5)}, top 10% from {quantile(tally, .9)} (95% interval {low} to {high}).")


def cli():
    main(sys.argv)


if __name__ == "__main__":
    cli()
