"""约 10 年季末 P/B 与 P/TBV → data/intc/hist.json（SPEC_intc §5.2）。

净资产、商誉、无形资产、流通股数取 SEC companyfacts；价格取 yfinance 季末当天或之前最近一个交易日收盘价
（按拆股调整、不按分红调整）。
"""
import bisect
from datetime import date, timedelta

import yfinance as yf

from common import save
from edgar_intc import load_facts, quarter_of

POINTS = 40


def instants(facts, *concepts, ns="us-gaap"):
    """{end: value}；同一期末取最早一次申报，前面的概念优先。"""
    out = {}
    for concept in concepts:
        units = facts[ns].get(concept, {}).get("units", {})
        got = {}
        for rows in units.values():
            for r in sorted(rows, key=lambda r: r["filed"]):
                if r["form"] in ("10-Q", "10-K"):
                    got.setdefault(r["end"], r["val"])
        for end, v in got.items():
            out.setdefault(end, v)
    return out


def main():
    facts = load_facts()
    equity = instants(facts, "StockholdersEquity")
    goodwill = instants(facts, "Goodwill")
    intang = instants(facts, "IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet")
    shares = instants(facts, "CommonStockSharesOutstanding")
    # 季末 = 每份 10-Q / 10-K 里最新的权益时点（即该报告的资产负债表日）
    by_filing = {}
    for rows in facts["us-gaap"]["StockholdersEquity"]["units"].values():
        for r in rows:
            if r["form"] in ("10-Q", "10-K"):
                by_filing[r["accn"]] = max(r["end"], by_filing.get(r["accn"], ""))
    cover = {}
    for rows in facts["dei"]["EntityCommonStockSharesOutstanding"]["units"].values():
        cover.update({r["accn"]: r["val"] for r in rows})
    ends = sorted({end: cover.get(accn) for accn, end in by_filing.items()}.items())[-POINTS:]
    first = date.fromisoformat(ends[0][0]) - timedelta(days=10)
    hist = yf.Ticker("INTC").history(start=first.isoformat(), auto_adjust=False)["Close"].dropna()
    days = [d.strftime("%Y-%m-%d") for d in hist.index]
    out = []
    for end, cover_shares in ends:
        n = shares.get(end) or cover_shares
        i = bisect.bisect_right(days, end) - 1
        if i < 0 or not n or end not in goodwill or end not in intang:
            print("skip", end)
            continue
        price = float(hist.iloc[i])
        bvps = equity[end] / n
        tbvps = (equity[end] - goodwill[end] - intang[end]) / n
        out.append({"q": quarter_of(date.fromisoformat(end)), "period_end": end, "price": round(price, 2),
                    "bvps": round(bvps, 2), "tbvps": round(tbvps, 2),
                    "pb": round(price / bvps, 3), "ptbv": round(price / tbvps, 3)})
    if len(out) < 30:
        raise SystemExit(f"only {len(out)} points, keep old hist.json")
    save("intc", "hist", out)
    print(f"{len(out)} quarters {out[0]['q']}–{out[-1]['q']}; latest pb {out[-1]['pb']} ptbv {out[-1]['ptbv']}")


if __name__ == "__main__":
    main()
