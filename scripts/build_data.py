"""Build public/data/journals.json from open sources.

Sources, all free and public:
  DOAJ      every open access journal it indexes, with fees, review speed and subjects
  SCImago   SJR ranks and quartiles, computed from Scopus data (data/sjr.csv,
            downloaded by hand once a year, since SCImago blocks scripts)
  OpenAlex  citation counts and h-index per journal (CC0)

Run by a weekly GitHub Action. Each source after DOAJ is optional: if one is
unreachable the build still succeeds without that enrichment, and the output
says which sources were used.

    python scripts/build_data.py                     # download everything
    python scripts/build_data.py --doaj f.csv --sjr g.csv --no-openalex   # offline
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

DOAJ_CSV_URL = "https://doaj.org/csv"
OPENALEX_URL = "https://api.openalex.org/sources"
USER_AGENT = "journal-finder/1.0 (+https://github.com/ayoadeiyiade/journal-finder)"
# SCImago refuses automated downloads, so a copy downloaded by hand from
# scimagojr.com is kept here. SJR is published once a year, so it rarely changes.
SJR_FILE = Path(__file__).resolve().parent.parent / "data" / "sjr.csv"

AFRICAN_COUNTRIES = {
    "Algeria", "Angola", "Benin", "Botswana", "Burkina Faso", "Burundi", "Cabo Verde", "Cape Verde",
    "Cameroon", "Central African Republic", "Chad", "Comoros", "Congo",
    "Congo, The Democratic Republic of the", "Democratic Republic of the Congo", "Côte d'Ivoire",
    "Cote d'Ivoire", "Djibouti", "Egypt", "Equatorial Guinea", "Eritrea", "Eswatini", "Swaziland",
    "Ethiopia", "Gabon", "Gambia", "Ghana", "Guinea", "Guinea-Bissau", "Kenya", "Lesotho", "Liberia",
    "Libya", "Madagascar", "Malawi", "Mali", "Mauritania", "Mauritius", "Morocco", "Mozambique",
    "Namibia", "Niger", "Nigeria", "Rwanda", "Sao Tome and Principe", "Senegal", "Seychelles",
    "Sierra Leone", "Somalia", "South Africa", "South Sudan", "Sudan", "Tanzania",
    "Tanzania, United Republic of", "Togo", "Tunisia", "Uganda", "Zambia", "Zimbabwe",
}

# Output columns, in order. The site reads them by position to keep the file small.
FIELDS = [
    "title", "url", "guidelines", "issns", "publisher", "country", "africa", "languages",
    "subjects", "topics", "keywords", "fee", "fee_amount", "waiver", "weeks", "review", "seal",
    "scopus", "quartile", "sjr", "h_index",
]
BOOL_FIELDS = {"africa", "fee", "waiver", "seal", "scopus"}


# ---------------------------------------------------------------- helpers

def fetch(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def norm_issn(value: str) -> str:
    """'1234-567x', '1234567X' and '1234 567X' all become '1234-567X'."""
    v = re.sub(r"[^0-9Xx]", "", value or "").upper()
    return f"{v[:4]}-{v[4:]}" if len(v) == 8 else ""


def find_col(header: list[str], *needles: str) -> int | None:
    """Index of the first column whose name contains every needle (case-insensitive).

    DOAJ renames columns from time to time, so exact names are not relied on.
    """
    low = [h.lower() for h in header]
    for i, h in enumerate(low):
        if all(n in h for n in needles):
            return i
    return None


def yes(value: str) -> bool:
    return (value or "").strip().lower() in {"yes", "y", "true", "1"}


def to_number(value: str) -> float | None:
    """Numbers from SJR use a comma as the decimal mark ('1,234' means 1.234)."""
    v = (value or "").strip().replace(",", ".")
    try:
        return float(v)
    except ValueError:
        return None


# ---------------------------------------------------------------- DOAJ

def parse_doaj(text: str) -> list[dict]:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise ValueError("DOAJ CSV is empty")
    header, body = rows[0], rows[1:]

    col = {
        "title": find_col(header, "journal title"),
        "url": find_col(header, "journal url"),
        "pissn": find_col(header, "issn", "print"),
        "eissn": find_col(header, "eissn") or find_col(header, "issn", "online"),
        "publisher": None,
        "country": find_col(header, "country of publisher"),
        "languages": find_col(header, "languages"),
        "keywords": find_col(header, "keywords"),
        "subjects": find_col(header, "subjects"),
        "review": find_col(header, "review process"),
        "weeks": find_col(header, "weeks"),
        "apc": find_col(header, "apc"),
        "apc_amount": find_col(header, "apc amount"),
        "waiver": find_col(header, "waiver"),
        "guidelines": find_col(header, "instructions for authors"),
        "seal": find_col(header, "seal"),
    }
    # "publisher" also matches "country of publisher"; pick the plain one.
    for i, h in enumerate(header):
        if h.strip().lower() == "publisher":
            col["publisher"] = i
            break
    # "apc" also matches "apc amount" / "apc information url"; pick the exact yes/no one.
    for i, h in enumerate(header):
        if h.strip().lower() == "apc":
            col["apc"] = i
            break
    if col["title"] is None:
        raise ValueError(f"DOAJ CSV has no journal title column: {header[:5]}")

    def get(row, key):
        i = col.get(key)
        return row[i].strip() if i is not None and i < len(row) else ""

    journals = []
    for row in body:
        title = get(row, "title")
        if not title:
            continue
        issns = [i for i in (norm_issn(get(row, "pissn")), norm_issn(get(row, "eissn"))) if i]
        paths = [s.strip() for s in get(row, "subjects").split("|") if s.strip()]
        subjects = sorted({p.split(":")[0].strip() for p in paths})
        topics = sorted({p.split(":")[-1].strip() for p in paths})
        weeks = to_number(get(row, "weeks"))
        country = get(row, "country")
        has_fee = yes(get(row, "apc"))
        journals.append({
            "title": title,
            "url": get(row, "url"),
            "guidelines": get(row, "guidelines"),
            "issns": issns,
            "publisher": get(row, "publisher"),
            "country": country,
            "africa": country in AFRICAN_COUNTRIES,
            "languages": get(row, "languages"),
            "subjects": subjects,
            "topics": topics,
            "keywords": get(row, "keywords"),
            "fee": has_fee,
            "fee_amount": get(row, "apc_amount") if has_fee else "",
            "waiver": yes(get(row, "waiver")) or get(row, "waiver").lower().startswith("http"),
            "weeks": int(weeks) if weeks is not None and 0 < weeks < 200 else None,
            "review": get(row, "review"),
            "seal": yes(get(row, "seal")),
            "scopus": False, "quartile": "", "sjr": None, "h_index": None, "citedness": None, "works": None,
        })
    return journals


# ---------------------------------------------------------------- SCImago

def parse_sjr(text: str) -> dict:
    """ISSN -> {quartile, sjr, h_index} for every journal SCImago ranks."""
    reader = csv.reader(io.StringIO(text), delimiter=";")
    header = next(reader)
    c_issn = find_col(header, "issn")
    c_type = find_col(header, "type")
    c_sjr = next((i for i, h in enumerate(header) if h.strip().lower() == "sjr"), None)
    c_q = find_col(header, "quartile")
    c_h = find_col(header, "h index")
    out = {}
    for row in reader:
        if c_issn is None or c_issn >= len(row):
            continue
        if c_type is not None and row[c_type].strip().lower() not in {"journal", ""}:
            continue
        info = {
            "quartile": row[c_q].strip() if c_q is not None and row[c_q].strip() in {"Q1", "Q2", "Q3", "Q4"} else "",
            "sjr": to_number(row[c_sjr]) if c_sjr is not None else None,
            "h_index": int(to_number(row[c_h]) or 0) if c_h is not None and to_number(row[c_h]) is not None else None,
        }
        for raw in row[c_issn].split(","):
            issn = norm_issn(raw)
            if issn:
                out[issn] = info
    return out


def add_sjr(journals: list[dict], sjr: dict) -> int:
    hits = 0
    for j in journals:
        info = next((sjr[i] for i in j["issns"] if i in sjr), None)
        if info:
            j["scopus"] = True
            j["quartile"] = info["quartile"]
            j["sjr"] = info["sjr"]
            if info["h_index"] is not None:
                j["h_index"] = info["h_index"]
            hits += 1
    return hits


# ---------------------------------------------------------------- OpenAlex

def add_openalex(journals: list[dict], batch: int = 50, pause: float = 0.15) -> int:
    by_issn = {}
    for j in journals:
        for i in j["issns"]:
            by_issn.setdefault(i, j)
    issns = list(by_issn)
    hits = 0
    for start in range(0, len(issns), batch):
        chunk = issns[start:start + batch]
        query = urllib.parse.urlencode({
            "filter": "issn:" + "|".join(chunk),
            "per-page": 200,
            "select": "issn,works_count,summary_stats",
        })
        try:
            data = json.loads(fetch(f"{OPENALEX_URL}?{query}", timeout=60))
        except Exception as exc:  # one failed batch should not sink the build
            print(f"  OpenAlex batch {start // batch} failed: {exc}", file=sys.stderr)
            continue
        for src in data.get("results", []):
            j = next((by_issn[norm_issn(i)] for i in (src.get("issn") or []) if norm_issn(i) in by_issn), None)
            if j is None or j["works"] is not None:
                continue
            stats = src.get("summary_stats") or {}
            j["works"] = src.get("works_count")
            c = stats.get("2yr_mean_citedness")
            j["citedness"] = round(c, 2) if isinstance(c, (int, float)) else None
            if j["h_index"] is None and isinstance(stats.get("h_index"), int):
                j["h_index"] = stats["h_index"]
            hits += 1
        time.sleep(pause)
    return hits


# ---------------------------------------------------------------- output

def compact(j: dict, field: str):
    v = j[field]
    if field in BOOL_FIELDS:
        return 1 if v else 0
    if field == "guidelines" and v and j["url"]:
        # many guideline links sit on the journal's own site: store just the path
        base = j["url"].rstrip("/")
        if v.startswith(base + "/"):
            return v[len(base):]
    return v


def to_payload(journals: list[dict], sources: dict) -> dict:
    journals = sorted(journals, key=lambda j: j["title"].lower())
    return {
        "updated": date.today().isoformat(),
        "count": len(journals),
        "sources": sources,
        "fields": FIELDS,
        "rows": [[compact(j, f) for f in FIELDS] for j in journals],
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--doaj", help="local DOAJ CSV instead of downloading")
    ap.add_argument("--sjr", help="SCImago CSV to use instead of data/sjr.csv")
    ap.add_argument("--no-sjr", action="store_true")
    ap.add_argument("--no-openalex", action="store_true")
    ap.add_argument("--out", default="public/data/journals.json")
    args = ap.parse_args(argv)

    print("DOAJ ...")
    doaj_text = Path(args.doaj).read_text(encoding="utf-8-sig") if args.doaj else fetch(DOAJ_CSV_URL, 300).decode("utf-8-sig")
    journals = parse_doaj(doaj_text)
    print(f"  {len(journals)} journals")
    if len(journals) < 1000 and not args.doaj:
        raise SystemExit("DOAJ returned suspiciously few journals; keeping the previous data")
    sources = {"doaj": len(journals)}

    if not args.no_sjr:
        print("SCImago ...")
        sjr_path = Path(args.sjr) if args.sjr else SJR_FILE
        if sjr_path.exists():
            sources["scimago"] = add_sjr(journals, parse_sjr(sjr_path.read_text(encoding="utf-8-sig")))
            print(f"  {sources['scimago']} matched from {sjr_path.name}")
        else:
            print(f"  skipped: {sjr_path} not found", file=sys.stderr)

    if not args.no_openalex:
        print("OpenAlex ...")
        sources["openalex"] = add_openalex(journals)
        print(f"  {sources['openalex']} matched")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(to_payload(journals, sources), separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
