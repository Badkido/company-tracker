"""港股权益披露（披露易 DI，按股东姓名搜索）→ data/investors/hk.json。

config.json 里带 hk_names 的投资人，每只股票取最后一次申报。此前查到过的记录若这次查不到，
视为页面异常，整体不写。用法：python hk_investors.py
"""
import re
import time
from datetime import date, datetime
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

from common import load, save

DI = "https://di.hkex.com.hk/di/"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}


def page(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=BROWSER, timeout=60)
            r.raise_for_status()
            time.sleep(1)
            return BeautifulSoup(r.text, "html.parser")
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def clean(node):
    return re.sub(r"\s+", " ", node.get_text(" ")).strip()


def is_person(found, wanted):
    """搜索是部分匹配：只认完全同名，或同名后接“(formerly ...)”。"""
    found, wanted = found.lower(), wanted.lower()
    return found == wanted or found.startswith(wanted + " (")


def long_figure(cell):
    """'106,716,000(L)21,318,000(S)' -> 106716000.0（只取好仓）。"""
    m = re.search(r"([\d,.]+)\s*\(L\)", cell)
    return float(m.group(1).replace(",", "")) if m else 0.0


def notice_lists(person):
    """-> 每只股票一个申报列表链接。"""
    url = (f"{DI}NSSrchPersonList.aspx?sa1=pl&scsd=03/07/2017&sced={date.today():%d/%m/%Y}"
           f"&pn={quote_plus(person)}&src=MAIN&lang=EN&g_lang=en")
    doc = page(url)
    if "Total records" not in clean(doc):
        raise SystemExit(f"{person}: unexpected search result page")
    return [urljoin(url, a["href"]) for a in doc.select('a[href*="NSNoticePersonList"]') if is_person(clean(a), person)]


def notices(list_url):
    """申报列表，新的在前。"""
    out = []
    for tr in page(list_url).find_all("tr"):
        cells = [clean(td) for td in tr.find_all("td", recursive=False)]
        if len(cells) < 8 or not re.fullmatch(r"[CDI][SA]\d{8}E\d{5}", cells[0]):
            continue
        out.append({"serial": cells[0], "date": datetime.strptime(cells[1], "%d/%m/%Y").date().isoformat(),
                    "corp": cells[2], "shares": long_figure(cells[6]), "pct": long_figure(cells[7]) / 100,
                    "url": urljoin(list_url, tr.find("a")["href"])})
    if not out:
        raise SystemExit(f"no notices parsed from {list_url}")
    return sorted(out, key=lambda r: (r["date"], r["serial"][2:]), reverse=True)


def form_details(url):
    """-> (股份代号, 好仓中的衍生品股数)。"""
    text = clean(page(url))
    code = re.search(r"Stock code\s*:\s*(\d{5})", text)
    if not code:
        raise SystemExit(f"stock code not found in {url}")
    block = re.search(r"in respect of derivative interests\s*:(.*?)\d{2}\.\s*Further information", text)
    derivatives = sum(int(x.replace(",", "")) for x in re.findall(r"Long position\s*([\d,]+)", block.group(1))) if block else 0
    return code.group(1), derivatives


def entry(inv_id, history, names):
    last = history[0]
    code, derivatives = form_details(last["url"])
    note = [f"{last['shares'] / 1e8:,.2f} 亿股"]
    if " H Shares" in last["corp"]:
        note.append("占 H 股")
    if derivatives:
        note.append(f"其中衍生品 {derivatives / 1e4:,.0f} 万股")
    prev = next((r for r in history[1:] if r["date"] < last["date"]), None)
    if prev:
        note.append(f"前次 {prev['pct']:.2%}（{prev['date']}）")
    if last["pct"] < 0.05:
        note.append("已降至 5% 以下，现状未知")
    corp = re.sub(r"\s*-\s*H Shares", "", last["corp"])
    return {"investor": inv_id, "code": code, "name": f"{names.get(code, corp)}（{int(code)}）", "market": "香港",
            "value_usd_mn": None, "pct_company": round(last["pct"], 4), "weight": None, "asof": last["date"],
            "via": "披露易权益披露", "source": last["url"].split("&sa2")[0], "note": "；".join(note)}


def main():
    cfg = load("investors", "config")
    out = []
    for inv in cfg["investors"]:
        by_corp = {}  # 同一股票可能由本人和其公司分别申报，合在一起取最后一次
        for person in inv.get("hk_names", []):
            for url in notice_lists(person):
                history = notices(url)
                by_corp.setdefault(history[0]["corp"], []).extend(history)
        for history in by_corp.values():
            history.sort(key=lambda r: (r["date"], r["serial"][2:]), reverse=True)
            out.append(entry(inv["id"], history, cfg.get("hk_stock_names", {})))
    out.sort(key=lambda e: e["asof"], reverse=True)
    try:
        old = load("investors", "hk")["entries"]
    except FileNotFoundError:
        old = []
    missing = {(e["investor"], e["code"]) for e in old} - {(e["investor"], e["code"]) for e in out}
    if missing or not out:
        raise SystemExit(f"records disappeared, not writing: {missing or 'everything'}")
    known = {(e["investor"], e["code"]): e["asof"] for e in old}
    for e in out:
        flag = "NEW" if known.get((e["investor"], e["code"])) != e["asof"] else "   "
        print(flag, e["investor"], e["name"], f"{e['pct_company']:.2%}", e["asof"], e["note"])
    save("investors", "hk", {"checked": date.today().isoformat(), "entries": out})


if __name__ == "__main__":
    main()
