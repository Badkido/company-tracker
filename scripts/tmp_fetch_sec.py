"""临时：在 Actions 里用 SEC_USER_AGENT 抓英特尔原始文件，供本地开发。开发完删除。"""
import json
import re
from pathlib import Path

from common import filing_index, filing_url, sec_get

OUT = Path("sec_raw")
CIK, MBLY = 50863, 1910139


def keep(url, name=None):
    name = name or url.split("sec.gov/")[1]
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        p.write_bytes(sec_get(url).content)
        print("ok", name)
    except Exception as e:  # noqa: BLE001
        print("FAIL", name, type(e).__name__)


def rows(cik):
    sub = sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
    (OUT / f"submissions_{cik}.json").write_text(json.dumps(sub))
    r = sub["filings"]["recent"]
    for i in range(len(r["form"])):
        yield {k: r[k][i] for k in ("form", "filingDate", "reportDate", "accessionNumber", "primaryDocument", "items")}


def exhibits(cik, f):
    try:
        idx = filing_index(cik, f["accessionNumber"])
    except Exception as e:  # noqa: BLE001
        print("FAIL index", f["accessionNumber"], type(e).__name__)
        return
    for it in idx["directory"]["item"]:
        n = it["name"]
        if n.endswith(".htm") and not re.match(r"R\d+\.htm|.*-index", n):
            keep(filing_url(cik, f["accessionNumber"], n))


def main():
    OUT.mkdir(exist_ok=True)
    keep(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK:010d}.json", "companyfacts.json")
    proxy = 0
    for f in rows(CIK):
        form, day = f["form"], f["filingDate"]
        url = filing_url(CIK, f["accessionNumber"], f["primaryDocument"])
        if form == "8-K" and day >= "2023-07-01" and "2.02" in f["items"]:
            exhibits(CIK, f)
        elif form == "8-K" and day >= "2025-01-01":
            exhibits(CIK, f)
        elif form in ("10-Q", "10-K") and day >= "2023-07-01":
            keep(url)
        elif form == "DEF 14A" and not proxy:
            keep(url)
            proxy = 1
        elif re.match(r"(SC |SCHEDULE )13[DG]", form) and day >= "2025-01-01":
            keep(filing_url(CIK, f["accessionNumber"], f["primaryDocument"].split("/")[-1]))
    got = set()
    for f in rows(MBLY):
        if f["form"] in ("10-K", "10-Q") and f["form"] not in got:
            got.add(f["form"])
            keep(filing_url(MBLY, f["accessionNumber"], f["primaryDocument"]))


if __name__ == "__main__":
    main()
