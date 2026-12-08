"""Full 13F holdings of the investors in data/investors/config.json → data/investors/holdings.json.

Every filing is reconciled against its own cover page (row count and total value);
any mismatch aborts the run and nothing is written.
Usage: SEC_USER_AGENT=... python investors.py
"""
import xml.etree.ElementTree as ET
from datetime import date

from common import filing_index, filing_url, load, save, sec_get, submissions
from thirteenf import quarter_of

SPLITS = (1.5, 2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 50)


def text(node, tag):
    """Text of the first descendant with this local name (namespaces vary between filers)."""
    return next((c.text.strip() for c in node.iter() if c.tag.split("}")[-1] == tag and c.text), None)


def list_filings(cik):
    r = submissions(cik)["filings"]["recent"]
    return [{"cik": cik, "form": f, "accession": r["accessionNumber"][i], "filed": r["filingDate"][i],
             "period": r["reportDate"][i]}
            for i, f in enumerate(r["form"]) if f in ("13F-HR", "13F-HR/A")]


def read_filing(f):
    """-> (amendment type or None, rows). Raises if rows don't match the cover page."""
    names = [i["name"] for i in filing_index(f["cik"], f["accession"])["directory"]["item"]]
    cover, rows = None, []
    for name in names:
        if not name.lower().endswith(".xml"):
            continue
        root = ET.fromstring(sec_get(filing_url(f["cik"], f["accession"], name)).content)
        if name.lower() == "primary_doc.xml":
            cover = root
            continue
        for it in root.iter():
            if it.tag.split("}")[-1] == "infoTable":
                rows.append({"cusip": text(it, "cusip").upper(), "name": text(it, "nameOfIssuer"),
                             "cls": text(it, "titleOfClass"), "put_call": text(it, "putCall"),
                             "unit": text(it, "sshPrnamtType"), "shares": int(float(text(it, "sshPrnamt") or 0)),
                             "value": int(float(text(it, "value") or 0))})
    if cover is None:
        raise SystemExit(f"{f['accession']}: primary_doc.xml missing")
    n, total = int(text(cover, "tableEntryTotal") or 0), int(float(text(cover, "tableValueTotal") or 0))
    got = sum(r["value"] for r in rows)
    # each row is rounded to a whole dollar, so allow one unit per row
    if len(rows) != n or abs(got - total) > max(n, 1):
        raise SystemExit(f"{f['accession']}: rows {len(rows)} / value {got:,} != cover page {n} / {total:,}")
    amend = text(cover, "amendmentType") if f["form"].endswith("/A") else None
    return amend, rows


def aggregate(rows):
    out = {}
    for r in rows:
        key = (r["cusip"], r["put_call"], r["unit"])
        if key in out:
            out[key]["shares"] += r["shares"]
            out[key]["value"] += r["value"]
        else:
            out[key] = dict(r)
    return out


def entity_rows(filings):
    """One filer, one quarter, in filing order: original/restatement replaces, 'new holdings' adds."""
    rows = []
    for f in sorted(filings, key=lambda f: (f["filed"], f["accession"])):
        amend, new = read_filing(f)
        rows = rows + new if amend == "NEW HOLDINGS" else new
    return rows, f


def quarter_holdings(entities, exclude):
    """Add up the filers of one investor. -> (positions, filings used, largest filer first)."""
    parts = sorted((entity_rows(fs) for fs in entities), key=lambda p: -sum(r["value"] for r in p[0]))
    rows = [r for part, _ in parts for r in part if r["cusip"] not in exclude]
    return aggregate(rows), [f for _, f in parts]


def split_factor(old, new):
    """Share-count multiple explained by a stock split (price moved inversely), else None."""
    if not (old["shares"] and new["shares"] and old["value"] and new["value"]):
        return None
    ratio = new["shares"] / old["shares"]
    price = (new["value"] / new["shares"]) / (old["value"] / old["shares"])
    for s in SPLITS:
        for f in (s, 1 / s):
            if abs(ratio / f - 1) < 0.001 and abs(price * f - 1) < 0.35:
                return f
    return None


def diff(cur, prev, known=None):
    """Positions of this quarter with the change against prev (None = no prior quarter to compare)."""
    total = sum(p["value"] for p in cur.values())
    out = []
    for key in list(cur) + [k for k in (prev or {}) if k not in cur]:
        new, old = cur.get(key), (prev or {}).get(key)
        p = dict(new or old, shares=new["shares"] if new else 0, value=new["value"] if new else 0)
        p["weight"] = round(p["value"] / total, 4) if total else 0
        p["prev_shares"], p["chg"], p["split"] = (old["shares"] if old else 0), None, None
        if prev is None:
            p["action"] = None
        elif not old:
            p["action"] = "new"
        elif not new:
            p["action"] = "exit"
        else:
            # exact multiples are detected; a split with trading in the same quarter is listed in config
            p["split"] = (known or {}).get(p["cusip"]) or split_factor(old, new)
            base = old["shares"] * (p["split"] or 1)
            p["chg"] = round(new["shares"] / base - 1, 4) if base else None
            p["action"] = "hold" if abs(new["shares"] - base) < 1 else "add" if new["shares"] > base else "trim"
        del p["unit"]
        out.append(p)
    return sorted(out, key=lambda p: (-p["value"], p["name"]))


def previous_quarter_end(period):
    y, m = int(period[:4]), int(period[5:7])
    return {3: f"{y - 1}-12-31", 6: f"{y}-03-31", 9: f"{y}-06-30", 12: f"{y}-09-30"}[m]


def run_investor(inv, n, splits=()):
    by_period = {}
    for cik in inv["ciks"]:
        for f in list_filings(cik):
            by_period.setdefault(f["period"], {}).setdefault(cik, []).append(f)
    periods = sorted(by_period)[-(n + 1):]  # one extra quarter to compare the oldest shown one against
    books = {p: quarter_holdings(by_period[p].values(), inv.get("exclude_cusips", [])) for p in periods}
    quarters = []
    for p in periods[-n:]:
        cur, used = books[p]
        prev = books.get(previous_quarter_end(p))
        quarters.append({"q": quarter_of(p), "period": p, "filed": max(f["filed"] for f in used),
                         "sources": [filing_url(f["cik"], f["accession"], "") for f in used],
                         "total": sum(x["value"] for x in cur.values()),
                         "positions": diff(cur, prev[0] if prev else None,
                                           {s["cusip"]: s["factor"] for s in splits if s["period"] == p})})
    return {k: inv.get(k) for k in ("id", "name", "alias", "note")} | {"quarters": quarters[::-1]}


def main():
    cfg = load("investors", "config")
    out = []
    for inv in cfg["investors"]:
        r = run_investor(inv, cfg["quarters"], cfg.get("splits", []))
        latest = r["quarters"][0]
        print(f"{inv['name']}: {len(r['quarters'])} quarters, latest {latest['q']} "
              f"{sum(p['shares'] > 0 for p in latest['positions'])} positions ${latest['total'] / 1e9:,.2f}bn")
        out.append(r)
    try:
        old = load("investors", "holdings")
    except FileNotFoundError:
        old = {}
    if old.get("investors") != out:  # keep the date stable so weekly runs don't commit noise
        save("investors", "holdings", {"updated": date.today().isoformat(), "investors": out})


if __name__ == "__main__":
    main()
