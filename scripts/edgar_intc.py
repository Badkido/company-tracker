"""英特尔 8-K 业绩新闻稿（Exhibit 99.1）+ 10-Q / 10-K 抽取器。

  python edgar_intc.py check      # 查新的 8-K(2.02) 和 10-Q/10-K，抽取、校验、写入或暂存
  python edgar_intc.py backfill   # 重建 23Q4 起的 12 个季度、指引和 ref_2021

单位：百万美元；比率存小数；EPS 为美元。抽不到的字段为 null。
退出码 0 = 已写入且校验通过（或无新内容）；2 = 已写入但校验未过，须经 PR 人工确认后才能上线。
环境变量 SEC_CACHE=<目录> 时从本地副本读取（目录结构与 sec.gov 路径一致），用于开发。
"""
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from common import DATA, filing_index, filing_url, load, save, sec_get, submissions
from validate_intc import qkey, validate_row

CIK = "0000050863"
FIRST_Q = "23Q4"
KEEP = 12
SEG_BASIS = "2026"   # 现行分部口径：CCPG（原名 CCG）/ DCAI / Foundry / All Other
FACTS_URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json"
ALTERA_NOTE = "含 Altera 剩余约 49% 股权（权益法）；账面值见 10-Q 投资附注"


# ---------- 读取 ----------

def fetch(url):
    cache = os.environ.get("SEC_CACHE")
    if not cache:
        return sec_get(url).content.decode("utf-8", errors="replace")
    if "companyfacts" in url:
        path = Path(cache) / "companyfacts.json"
    elif "submissions" in url:
        path = Path(cache) / f"submissions_{int(CIK)}.json"
    else:
        path = Path(cache) / url.split("sec.gov/")[1].replace("/data/0000050863/", "/data/50863/")
    return path.read_text(encoding="utf-8", errors="replace")


def filings():
    """[{form, date, report, accession, primary, items}]，新到旧。"""
    if os.environ.get("SEC_CACHE"):
        sub = json.loads(fetch("submissions"))
    else:
        sub = submissions(CIK)
    r = sub["filings"]["recent"]
    keys = {"form": "form", "date": "filingDate", "report": "reportDate",
            "accession": "accessionNumber", "primary": "primaryDocument", "items": "items"}
    return [{k: r[v][i] for k, v in keys.items()} for i in range(len(r["form"]))]


def release_url(f):
    cache = os.environ.get("SEC_CACHE")
    if cache:
        d = Path(cache) / "Archives/edgar/data/50863" / f["accession"].replace("-", "")
        names = [p.name for p in d.glob("*.htm")]
    else:
        names = [it["name"] for it in filing_index(CIK, f["accession"])["directory"]["item"]]
    hits = [n for n in names if re.search(r"earnings.?release.*\.htm$", n, re.I)]
    hits = hits or [n for n in names if re.search(r"ex-?99.?1.*\.htm$", n, re.I)]
    return filing_url(CIK, f["accession"], hits[0]) if hits else None


# ---------- 表格解析 ----------

def norm(s):
    s = re.sub(r"\s+", " ", s.replace("\xa0", " ").replace("’", "'")).strip().lower()
    s = re.sub(r"\s*—\s*", "—", s)
    return re.sub(r"(?<=[a-z\)])\s+\d$", "", s)  # 脚注号


def num(s):
    s = s.replace("\xa0", "").replace(",", "").replace("$", "").replace(" ", "")
    if s in ("—", "–"):
        return 0
    m = re.fullmatch(r"(\()?(-?\d+(?:\.\d+)?)\)?%?", s)
    if not m:
        return None
    v = float(m.group(2))
    return -v if m.group(1) else v


def tables(html):
    out = []
    for t in BeautifulSoup(html, "html.parser").find_all("table"):
        rows = []
        for tr in t.find_all("tr"):
            cells = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)) for c in tr.find_all(["td", "th"])]
            cells = [c for c in cells if c not in ("", ")", "%", "$")]
            if cells:
                rows.append(cells)
        if rows:
            out.append(rows)
    return out


def values(cells):
    return [v for v in (num(c) for c in cells[1:]) if v is not None]


def find(rows, rx, col=0):
    """第一条标签匹配且有数的行 → (值, 原始标签)。"""
    for cells in rows or []:
        if re.search(rx, norm(cells[0])):
            vals = values(cells)
            if len(vals) > col:
                return vals[col], cells[0]
    return None, None


def total(rows, rx, col=0):
    """所有匹配行求和 → (值或 None, 标签列表)。"""
    got = [(values(c)[col], c[0]) for c in rows or [] if re.search(rx, norm(c[0])) and len(values(c)) > col]
    return (sum(v for v, _ in got) if got else None), [lab for _, lab in got]


def has(rows, rx):
    return any(re.search(rx, norm(c[0])) for c in rows)


def pick_table(tbls, *rxs):
    for rows in tbls:
        if all(has(rows, rx) for rx in rxs):
            return rows
    return []


def parse_date(s):
    m = re.fullmatch(r"\s*([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (20\d\d)\s*", s)
    return datetime.strptime(" ".join(m.groups()), "%b %d %Y").date() if m else None


def quarter_of(d):
    d = d - timedelta(days=10)  # 财年季末是 12 月最后一个周六前后，个别季末落到下月 1 日
    return f"{d.year % 100:02d}Q{(d.month - 1) // 3 + 1}"


def year_ago(q):
    return f"{int(q[:2]) - 1:02d}{q[2:]}"


IS_FIELDS = {
    "rev": r"^net revenue$",
    "cogs": r"^cost of sales$",
    "gp": r"^gross (profit|margin)$",
    "rd": r"^research and development( \(r&d\))?$",
    "mga": r"^marketing, general,? and administrative",
    "restr": r"^restructuring and other charges$",
    "op": r"^operating income( \(loss\))?$",
    "eq_gain": r"^gains( \(losses\))? on equity investments, net$",
    "int_other": r"^interest and other, net$",
    "pbt": r"^income( \(loss\))? before taxes$",
    "tax": r"^provision for( \(benefit from\))? (income )?taxes$",
    "ni_total": r"^net income( \(loss\))?$",
    "ni_nci": r"^less: net income( \(loss\))? attributable to non-controlling interests$",
    "ni": r"^net income( \(loss\))? attributable to intel$",
    "eps": r"^(diluted )?earnings( \(loss\))? per share( of common stock)?( attributable to intel)?—diluted",
    "wavg_dil": r"^diluted$|^weighted average shares of common stock outstanding—diluted$",
}
BS_FIELDS = {
    "cash": r"^cash and cash equivalents$",
    "sti": r"^short-term investments$",
    "trading": r"^trading assets$",
    "ppe": r"^property, plant,? and equipment, net$",
    "eq_inv": r"^equity investments$",
    "goodwill": r"^goodwill$",
    "intang": r"^identified intangible assets, net$",
    "debt_st": r"^short-term debt$",
    "debt_lt": r"^(long-term )?debt$",
    "eq_intel": r"^total intel stockholders' equity$",
    "nci": r"^non-controlling interests$",
    "eq_total": r"^total stockholders' equity$",
    "assets": r"^total assets$",
}
NG_FIELDS = {
    "gm_ng": r"^non-gaap gross margin percentage$",
    "ni_ng": r"^non-gaap net income( \(loss\))? attributable to intel$",
    "eps_ng": r"^non-gaap (diluted )?earnings( \(loss\))? per share( attributable to intel)?—diluted",
}
# 现金流量表（年初至今）：字段 -> (正则, 是否取绝对值)
CF_FIELDS = {
    "cfo": (r"^net cash (provided by|used for)( \(used for\))? operating activities$", False),
    "dep": (r"^depreciation$", False),
    "amort": (r"^amortization of intangibles$", False),
    "capex": (r"^additions to property, plant,? and equipment$", True),  # 投资活动 + 融资活动两行
    "gov_incent": (r"^proceeds from capital-related government incentives$", False),
    "partner_in": (r"^partner contributions$", False),
    "partner_out": (r"^partner distributions$", True),
    "fin_lease": (r"^payments on finance leases$", True),
    "debt_issue": (r"^issuance of (long-term debt|term debt|debt)\b", False),
    "debt_repay": (r"^repayments? of (term |long-term )?debt\b", True),
    "cp_net": (r"commercial paper", False),
    "eq_public": (r"public offering of common stock", False),
    "eq_strategic": (r"^(?!.*(employee|public offering|withholding|repurchase))"
                     r"(net )?proceeds .*\b(sale|sales|issuance|attributed to)\b.*common stock", False),
    "eq_emp": (r"^proceeds from sales of common stock through employee", False),
    "sub_sale": (r"proceeds from (sales of subsidiary shares|divestitures)|^net proceeds from sales of subsidiary", False),
}
YTD_ZERO = {"debt_issue", "debt_repay", "cp_net", "eq_public", "eq_strategic", "eq_emp", "sub_sale"}  # 表里没有该行 = 0
YTD_QUARTERLY = ("dep", "amort", *sorted(YTD_ZERO))
RECON = {
    "cfo": (r"^gaap net cash (provided by|used for)( \(used for\))? operating activities$", False),
    "capex": (r"^additions to property, plant,? and equipment \(gross capital expenditures\)$", True),
    "gov_incent": (r"^proceeds from capital-related government incentives$", False),
    "partner": (r"^partner contributions, net$", False),
    "fin_lease": (r"^payments on finance leases$", True),
    "adj_fcf": (r"^adjusted free cash flow$", False),
}
SEG_COLS = ["ccpg", "dcai", "prod", "fdy", "other", "corp", "elim", "total"]


def parse_segments(tbls):
    """现行口径分部表（列为分部）→ {q: {rev_ccpg, op_ccpg, ...}}，只取三个月表。"""
    out = {}
    for rows in tbls:
        flat = [norm(c) for r in rows[:6] for c in r]
        if "dcai" not in flat or not any(c.startswith("three months") for c in flat):
            continue
        d = next((parse_date(c) for r in rows[:3] for c in r if parse_date(c)), None)
        if not d:
            continue
        seg = {}
        for label, key in ((r"^revenue$", "rev"), (r"^operating income( \(loss\))?$", "op")):
            row = next((r for r in rows if re.search(label, norm(r[0]))), None)
            vals = values(row) if row else []
            if len(vals) != len(SEG_COLS):
                continue
            for name, v in zip(SEG_COLS, vals):
                if name == "total" or (name == "corp" and key == "rev"):
                    continue
                seg[f"{key}_{name}"] = int(v)
        if seg:
            out[quarter_of(d)] = seg
    return out


def parse_guide(tbls, issued_in, url):
    for rows in tbls:
        head = " | ".join(rows[0])
        m = re.match(r"Q([1-4]) (20\d\d)\b", rows[0][0])
        if not m or "Non-GAAP" not in head or not has(rows, r"^revenue"):
            continue
        g = {"for_q": f"{int(m.group(2)) % 100:02d}Q{m.group(1)}", "issued_in": issued_in}
        rev = next(r for r in rows if norm(r[0]).startswith("revenue"))
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", rev[1])]
        g["rev_low"], g["rev_high"] = (int(round(nums[0] * 1000)), int(round(nums[-1] * 1000))) if nums else (None, None)
        for key, rx, pct in (("gm", r"^gross margin", True), ("tax", r"^tax rate", True),
                             ("eps", r"^earnings( \(loss\))? per share", False)):
            row = next((r for r in rows if re.search(rx, norm(r[0]))), None)
            vals = values(row) if row else []
            for i, basis in enumerate(("gaap", "ng")):
                v = vals[i] if len(vals) > i else None
                g[f"{key}_{basis}"] = None if v is None else (round(v / 100, 4) if pct else v)
        g["source_url"] = url
        return g
    return None


def parse_release(html, url):
    tbls = tables(html)
    inc = pick_table(tbls, r"^net revenue$", r"^research and development", r"^operating income")
    bs = pick_table(tbls, r"^cash and cash equivalents$", r"^total assets$")
    cf = pick_table(tbls, r"^depreciation$", r"operating activities$", r"^additions to property")
    recon = pick_table(tbls, r"^adjusted free cash flow$", r"^gaap net cash")
    ng = [r for t in tbls if has(t, r"^gaap (gross (profit|margin)|net income|earnings)") for r in t]
    d = next((parse_date(c) for r in inc[:4] for c in r if parse_date(c)), None)
    if not (d and bs and cf and recon):
        raise ValueError(f"cannot locate statements in {url}")
    q = quarter_of(d)
    row, labels = {"q": q, "period_end": d.isoformat()}, {}

    def put(k, v, lab, digits=0):
        row[k] = None if v is None else (int(round(v)) if digits == 0 else round(v, digits))
        if lab:
            labels[k] = lab

    for k, rx in IS_FIELDS.items():
        v, lab = find(inc, rx)
        put(k, v, lab, 2 if k == "eps" else 0)
    for k in ("cogs",):
        row[k] = abs(row[k]) if row[k] is not None else None
    if row["gp"] is None and row["rev"] is not None and row["cogs"] is not None:
        row["gp"] = row["rev"] - row["cogs"]
    for k, rx in NG_FIELDS.items():
        v, lab = find(ng, rx)
        if k == "gm_ng":
            put(k, None if v is None else v / 100, lab, 4)
        else:
            put(k, v, lab, 2 if k == "eps_ng" else 0)
    for k, rx in BS_FIELDS.items():
        v, lab = find(bs, rx)
        put(k, v, lab)
    inv, lab = find(bs, r"^(total )?inventories$")
    if inv is None:  # 存货合计行没有标签：紧跟在 Finished goods 之后
        for i, cells in enumerate(bs[:-1]):
            if norm(cells[0]) == "finished goods" and num(bs[i + 1][0]) is not None:
                inv, lab = num(bs[i + 1][0]), "Inventories（合计行）"
    put("inventory", inv, lab)

    ytd, ytd_prior = {}, {}
    for k, (rx, positive) in CF_FIELDS.items():
        old, _ = total(cf, rx, 1)
        if old is not None:
            ytd_prior[k] = int(round(abs(old) if positive else old))
        v, labs = total(cf, rx)
        if v is None and k in YTD_ZERO:
            v = 0
        ytd[k] = None if v is None else int(round(abs(v) if positive else v))
        if labs:
            labels[f"ytd_{k}"] = " + ".join(labs)
    rec = {}
    for col in (0, 1):  # 0 = 本季，1 = 去年同季
        got = {}
        for k, (rx, positive) in RECON.items():
            v, lab = find(recon, rx, col)
            got[k] = None if v is None else int(round(abs(v) if positive else v))
            if lab and col == 0:
                labels[k] = lab
        rec[q if col == 0 else year_ago(q)] = got
    return {"q": q, "row": row, "labels": labels, "ytd": ytd, "ytd_prior": ytd_prior, "recon": rec,
            "segments": parse_segments(tbls), "guide": parse_guide(tbls, q, url), "url": url}


# ---------- 组装 ----------

def ytd_diff(rel, prev, key):
    cur = rel["ytd"].get(key)
    if rel["q"].endswith("Q1"):
        return cur
    if prev is None or cur is None or prev["ytd"].get(key) is None:
        return None
    return cur - prev["ytd"][key]


def next_year(q):
    return f"{int(q[:2]) + 1:02d}{q[2:]}"


def prev_q(q):
    y, n = int(q[:2]), int(q[3])
    return f"{y:02d}Q{n - 1}" if n > 1 else f"{y - 1:02d}Q4"


def fill_missing_lines(rels):
    """旧新闻稿把某些行并在“其他”里时，用一年后新闻稿的上年同期列补上。"""
    for q, rel in rels.items():
        later = rels.get(next_year(q))
        for k, v in (later or {}).get("ytd_prior", {}).items():
            if f"ytd_{k}" not in rel["labels"]:
                rel["ytd"][k] = v


def assemble(q, rels):
    """用本季新闻稿（现金流单季数缺时用后续新闻稿的上年同期列，再缺用 YTD 差分）拼出一行。"""
    rel, prev = rels[q], rels.get(prev_q(q))
    row, labels = dict(rel["row"]), dict(rel["labels"])
    for k in YTD_QUARTERLY:
        row[k] = ytd_diff(rel, prev, k)
        lab = labels.pop(f"ytd_{k}", None)
        if lab:
            labels[k] = lab
    own = rel["recon"][q]
    src = own
    if own["capex"] is None:  # 2024 年及以前的调节表只给净额
        later = [r["recon"][q] for r in rels.values() if q in r["recon"] and r["q"] != q and r["recon"][q]["capex"] is not None]
        if later:
            src = later[0]
            labels["cash_recon"] = "取后续新闻稿的上年同期列"
        else:
            src = {k: ytd_diff(rel, prev, k) for k in ("capex", "gov_incent", "fin_lease")}
            pin, pout = ytd_diff(rel, prev, "partner_in"), ytd_diff(rel, prev, "partner_out")
            src["partner"] = None if pin is None else pin - (pout or 0)
            labels["cash_recon"] = "现金流量表 YTD 差分"
    for k in ("capex", "gov_incent", "partner", "fin_lease"):
        row[k] = src.get(k)
    row["cfo"], row["adj_fcf"] = own["cfo"], own["adj_fcf"]
    # 合作方出资总额与分配（备查；partner 为净额）
    row["partner_in"] = ytd_diff(rel, prev, "partner_in")
    row["partner_out"] = ytd_diff(rel, prev, "partner_out") or 0
    row["ytd"] = {k: v for k, v in rel["ytd"].items() if v is not None}
    row["ytd_partner_split"] = "ytd_partner_out" in rel["labels"]
    labels = {k: v for k, v in labels.items() if not k.startswith("ytd_")}
    labels["eq_inv_note"] = ALTERA_NOTE if q >= "25Q3" else ""
    row.update(source_url=rel["url"], source_10q=None, shares_out=None, shares_asof=None, shares_q=None, cip=None,
               extracted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), labels=labels)
    return row


SEG_KEYS = [f"{k}_{n}" for k in ("rev", "op") for n in SEG_COLS[:-1] if not (k == "rev" and n == "corp")]


def apply_segments(rows, rels):
    """同一季度以最新一份文件为准（SPEC 3.6）。返回重述超过 1% 的提示。"""
    notes = []
    by = {r["q"]: r for r in rows}
    for rel in sorted(rels.values(), key=lambda r: qkey(r["q"])):
        for q, seg in rel["segments"].items():
            row = by.get(q)
            if row is None:
                continue
            changed = False
            for k, v in seg.items():
                old = row.get(k)
                if old is not None and old != v:
                    changed = True
                    if abs(v - old) > 0.01 * max(abs(old), 1):
                        notes.append(f"{q}: {k} {old} -> {v}（{rel['url']}）")
                row[k] = v
            row["seg_basis"] = SEG_BASIS
            if changed or q != rel["q"] and q not in rels_with_segments(rels):
                row["restated_by"] = rel["url"]
    for row in rows:
        for k in SEG_KEYS:
            row.setdefault(k, None)
        row.setdefault("seg_basis", None)
    return notes


def rels_with_segments(rels):
    return {q for q, r in rels.items() if q in r["segments"]}


# ---------- 10-Q / 10-K ----------

def load_facts():
    return json.loads(fetch(FACTS_URL))["facts"]


def cover_shares(facts, accession):
    for u in facts["dei"]["EntityCommonStockSharesOutstanding"]["units"].values():
        for r in u:
            if r["accn"] == accession:
                return int(round(r["val"] / 1e6)), r["end"]
    return None, None


def cip_from_10k(html):
    for rows in tables(html):
        if has(rows, r"^construction in progress$") and has(rows, r"^machinery and equipment$"):
            v, _ = find(rows, r"^construction in progress$")
            return int(v)
    return None


XBRL = {"rev": "RevenueFromContractWithCustomerExcludingAssessedTax", "ni": "NetIncomeLoss",
        "eq_intel": "StockholdersEquity", "cash": "CashAndCashEquivalentsAtCarryingValue"}


def xbrl_value(facts, field, period_end):
    """该季度的 XBRL 值（百万美元）；Q4 的流量 = 全年 − 前三季累计。"""
    units = facts["us-gaap"][XBRL[field]]["units"]["USD"]
    end = [r for r in units if r["end"] == period_end]
    if not end:
        return None
    if field in ("eq_intel", "cash"):
        return end[-1]["val"] / 1e6
    days = lambda r: (date.fromisoformat(r["end"]) - date.fromisoformat(r["start"])).days  # noqa: E731
    quarter = [r for r in end if 80 <= days(r) <= 100]
    if quarter:
        return quarter[-1]["val"] / 1e6
    year = [r for r in end if days(r) > 350]
    if year:
        nine = [r for r in units if r.get("start") == year[-1]["start"] and 260 <= days(r) <= 290]
        if nine:
            return (year[-1]["val"] - nine[-1]["val"]) / 1e6
    return None


def apply_periodic(rows, all_filings, facts):
    """补 10-Q / 10-K 的封面股数、在建工程、来源链接；返回 XBRL 差异。"""
    docs = {f["report"]: f for f in reversed(all_filings) if f["form"] in ("10-Q", "10-K")}
    diffs = []
    last = None
    for row in sorted(rows, key=lambda r: qkey(r["q"])):
        f = docs.get(row["period_end"])
        if f:
            row["source_10q"] = filing_url(CIK, f["accession"], f["primary"])
            row["shares_out"], row["shares_asof"] = cover_shares(facts, f["accession"])
            row["shares_q"] = row["q"]
            if f["form"] == "10-K" and row.get("cip") is None:
                row["cip"] = cip_from_10k(fetch(row["source_10q"]))
                if row["cip"] is not None:
                    row["labels"]["cip"] = "Construction in progress（10-K PP&E 附注）"
            for field in XBRL:
                v = xbrl_value(facts, field, row["period_end"])
                if v is not None and row.get(field) is not None and abs(v - row[field]) > 1:
                    diffs.append(f"{row['q']}: {field} 新闻稿 {row[field]} / XBRL {v:.0f}（{XBRL[field]}）")
                row["labels"][f"xbrl_{field}"] = XBRL[field]
        if row.get("shares_out") is None and last:
            row.update(shares_out=last["shares_out"], shares_asof=last["shares_asof"], shares_q=last["shares_q"])
        if row.get("shares_out") is not None:
            last = row
    return diffs


def ref_2021(facts):
    out = {}
    for field in ("rev", "ni"):
        for r in facts["us-gaap"][XBRL[field]]["units"]["USD"]:
            if r.get("start", "").startswith("2020-12") and r["end"].startswith("2021-12") and r["form"] == "10-K":
                out[field] = int(round(r["val"] / 1e6))
                out["source"] = f"{FACTS_URL}（FY2021 10-K）"
    equity = {}
    for r in facts["us-gaap"][XBRL["eq_intel"]]["units"]["USD"]:
        if r["end"] in ("2020-12-26", "2021-12-25"):
            equity[r["end"]] = r["val"] / 1e6
    if len(equity) == 2 and out.get("ni"):
        out["roe"] = round(out["ni"] / (sum(equity.values()) / 2), 4)
    return out


# ---------- 主流程 ----------

def releases(all_filings, wanted):
    """最近的业绩 8-K → {q: parsed}，直到集齐 wanted 个季度。"""
    rels = {}
    for f in all_filings:
        if f["form"] != "8-K" or "2.02" not in f["items"]:
            continue
        url = release_url(f)
        if not url:
            continue
        rel = parse_release(fetch(url), url)
        rel["row"]["filed"] = f["date"]
        rels.setdefault(rel["q"], rel)
        if len(rels) >= wanted:
            break
    return rels


def write(fin, guide):
    save("intc", "fin", fin[-KEEP:])
    save("intc", "guide", sorted(guide.values(), key=lambda g: qkey(g["for_q"]))[-KEEP:])
    try:
        val = load("intc", "val")
    except FileNotFoundError:
        val = {}
    val["shares_mn"] = fin[-1]["shares_out"]
    save("intc", "val", val)


def backfill():
    all_filings = filings()
    rels = releases(all_filings, KEEP + 1)  # 多取一季用于差分
    fill_missing_lines(rels)
    qs = sorted((q for q in rels if qkey(q) >= qkey(FIRST_Q)), key=qkey)
    fin = [assemble(q, rels) for q in qs]
    report = apply_segments(fin, rels)
    facts = load_facts()
    report += apply_periodic(fin, all_filings, facts)
    guide = {r["guide"]["for_q"]: r["guide"] for r in rels.values() if r["guide"]}
    prev = None
    for i, row in enumerate(fin):
        errs, warns = validate_row(row, fin[: i + 1])
        report += [f"{row['q']} 校验：{e}" for e in errs] + [f"{row['q']} 提示：{w}" for w in warns]
        prev = row
    cfg = load("intc", "config")
    cfg["ref_2021"] = ref_2021(facts)
    save("intc", "config", cfg)
    write(fin, guide)
    print("\n".join(report))
    print(f"wrote {len(fin)} quarters {fin[0]['q']}–{prev['q']}, {len(guide)} guidance rows")
    return 0


def check():
    all_filings = filings()
    fin = load("intc", "fin")
    guide = {g["for_q"]: g for g in load("intc", "guide")}
    known = {r["source_url"] for r in fin}
    latest = max(f["date"] for f in all_filings if f["form"] == "8-K" and "2.02" in f["items"])
    newest = next(f for f in all_filings if f["form"] == "8-K" and "2.02" in f["items"] and f["date"] == latest)
    errs, notes, new_q = [], [], None
    url = release_url(newest)
    if url and url not in known:
        rels = releases(all_filings, 2)
        new_q = max(rels, key=qkey)
        if new_q not in {r["q"] for r in fin}:
            row = assemble(new_q, rels)
            fin = sorted(fin + [row], key=lambda r: qkey(r["q"]))
            notes += apply_segments(fin, {new_q: rels[new_q]})
            if rels[new_q]["guide"]:
                guide[rels[new_q]["guide"]["for_q"]] = rels[new_q]["guide"]
    periodic = {f["report"] for f in all_filings if f["form"] in ("10-Q", "10-K")}
    filled = [r["q"] for r in fin if not r.get("source_10q") and r["period_end"] in periodic]
    if not new_q and not filled:
        print("no new filings")
        return 0
    for r in fin:
        if r["q"] == new_q:
            r.update(shares_out=None, shares_asof=None, shares_q=None)
    diffs = apply_periodic(fin, all_filings, load_facts()) if filled or new_q else []
    touched = {q for q in [new_q, *filled] if q}
    errs += [d for d in diffs if d.split(":")[0] in touched]
    for i, row in enumerate(fin):
        if row["q"] in touched:
            e, w = validate_row(row, fin[: i + 1])
            errs += [f"{row['q']}: {x}" for x in e]
            notes += [f"{row['q']}: {x}" for x in w]
    report = [f"ERROR {e}" for e in errs] + [f"NOTE {n}" for n in notes]
    (DATA / "intc" / "extract_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    # 校验未过也写入：工作流不直接发布，而是开 PR，合并即视为人工确认
    write(fin, guide)
    # 供工作流判断是否要刷新 hist.json、是否要开重述提示
    flags = []
    if filled:
        flags.append("periodic=true")
    if any("->" in n for n in notes):
        flags.append("restated=true")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write("".join(f + "\n" for f in flags))
    print(f"updated {sorted(touched)}")
    return 2 if errs else 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    sys.exit(backfill() if mode == "backfill" else check())
