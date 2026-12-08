"""英特尔抽取校验（SPEC_intc §9）。`python validate_intc.py` 校验 data/intc/fin.json 最新一季（阻断项非 0 退出）；
`python validate_intc.py qual` 校验定性文件。"""
import re
import sys

from common import load

REQUIRED = ["rev", "gp", "op", "ni", "ni_ng", "cfo", "capex", "cash", "sti", "debt_lt", "eq_intel", "nci", "goodwill", "intang"]


def qkey(q):
    return int(q[:2]) * 4 + int(q[3])


def _have(row, *keys):
    return all(row.get(k) is not None for k in keys)


def _label(s):
    """多行求和的标签拆成集合；忽略脚注号、(loss)、provided/used、单复数和空白差异。"""
    out = set()
    for part in (s or "").lower().split(" + "):
        part = re.sub(r"(?<=[a-z\)])\s*(\d|[¹²³])$", "", part.strip())
        part = re.sub(r"\((loss|used for)\)|provided by|used for", "", part)
        out.add(re.sub(r"s\b|\s+", "", part))
    return out


def validate_row(row, upto):
    """upto: 到本季为止的行（含本季，按时间排序）。返回 (阻断项, 提示)。"""
    errs, warns = [], []

    def check(name, diff, tol):
        if abs(diff) > tol:
            errs.append(f"{name} 差 {diff:g}")

    for k in REQUIRED:
        if row.get(k) is None:
            errs.append(f"关键字段 {k} 为空")
    if _have(row, "rev_ccpg", "rev_dcai", "rev_prod", "rev_fdy", "rev_other", "rev_elim", "rev"):
        check("§9.1 CCPG+DCAI=Products", row["rev_ccpg"] + row["rev_dcai"] - row["rev_prod"], 2)
        check("§9.1 分部收入合计", row["rev_prod"] + row["rev_fdy"] + row["rev_other"] + row["rev_elim"] - row["rev"], 2)
        check("§9.2 分部经营利润合计",
              row["op_prod"] + row["op_fdy"] + row["op_other"] + row["op_corp"] + row["op_elim"] - row["op"], 2)
    elif row.get("seg_basis"):
        errs.append("分部数据不完整")
    if _have(row, "rev", "cogs", "gp"):
        check("§9.3 收入−成本=毛利", row["rev"] - row["cogs"] - row["gp"], 1)
    if _have(row, "cfo", "capex", "gov_incent", "partner", "fin_lease", "adj_fcf"):
        check("§9.4 调整后 FCF", row["cfo"] - row["capex"] + row["gov_incent"] + row["partner"] - row["fin_lease"] - row["adj_fcf"], 2)
    # §9.5 单季加总 = 年初至今（现金流量表）
    year = [r for r in upto if r["q"][:2] == row["q"][:2]]
    if len(year) == int(row["q"][3]):
        ytd = row.get("ytd", {})
        for k in ("cfo", "capex", "gov_incent"):
            if all(r.get(k) is not None for r in year) and ytd.get(k) is not None:
                check(f"§9.5 {k} 单季加总 vs YTD", sum(r[k] for r in year) - ytd[k], 2)
        if all(r.get("partner") is not None for r in year) and ytd.get("partner_in") is not None:
            diff = sum(r["partner"] for r in year) - (ytd["partner_in"] - (ytd.get("partner_out") or 0))
            if row.get("ytd_partner_split"):
                check("§9.5 partner 单季加总 vs YTD", diff, 2)
            elif abs(diff) > 2:
                warns.append(f"现金流量表未单列合作方分配，partner 与出资总额差 {diff:g}")
    if _have(row, "eq_intel", "nci", "eq_total"):
        check("§9.6 权益", row["eq_intel"] + row["nci"] - row["eq_total"], 1)
    if _have(row, "ni_total", "ni_nci", "ni"):
        check("§9.6 归母净利润", row["ni_total"] - row["ni_nci"] - row["ni"], 1)
    # §9.7 年度加总（Q4 行带全年 YTD）
    if row["q"].endswith("Q4") and len(year) == 4:
        full = row.get("ytd", {})
        for k in ("cfo", "capex"):
            if full.get(k) and all(r.get(k) is not None for r in year):
                check(f"§9.7 全年 {k}", sum(r[k] for r in year) - full[k], 0.005 * abs(full[k]))
    # §9.9 标签与上季不同
    if len(upto) > 1:
        prev = upto[-2].get("labels", {})
        for k, v in row.get("labels", {}).items():
            if k.startswith("xbrl_") or k in ("eq_inv_note", "cash_recon", "cip") or k not in prev:
                continue
            a, b = _label(v), _label(prev[k])
            if not (a <= b or b <= a):  # 某行本季没出现不算变化
                errs.append(f"§9.9 {k} 标签变化：{prev[k]!r} → {v!r}")
    return errs, warns


def validate_qual():
    """angles.json / log.json：来源必填、枚举与日期合法、id 不重复。"""
    angles, log, errs = load("intc", "angles"), load("intc", "log"), []
    ids = {"cash", "foundry", "val"}
    date = re.compile(r"\d{4}-\d{2}(-\d{2})?$")

    def one(name, rows, need, enums):
        seen = set()
        for i, r in enumerate(rows):
            tag = f"{name}[{r.get('id', i)}]"
            errs.extend(f"{tag} 缺 {k}" for k in need if not r.get(k))
            if not str(r.get("source", "")).startswith("http"):
                errs.append(f"{tag} 缺来源 URL")
            if r.get("date") and not date.match(r["date"]):
                errs.append(f"{tag} 日期格式 {r['date']!r}")
            errs.extend(f"{tag} {k}={r.get(k)!r} 不合法" for k, ok in enums.items() if r.get(k) not in ok)
            if r.get("id") in seen:
                errs.append(f"{tag} id 重复")
            seen.add(r.get("id"))

    one("angles", angles["angles"], ["id", "name", "question", "judgment", "basis", "updated"],
        {"id": ids, "status": {"积极", "中性", "警惕"}})
    one("items", angles["items"], ["id", "topic", "date", "text"],
        {"angle": ids, "kind": {"财报", "管理层", "第三方", "市场"}, "secondhand": {True, False}})
    one("customers", angles["customers"], ["id", "name", "type", "tech", "date"],
        {"status": {"已确认", "已确认（匿名）", "报道"}})
    one("milestones", angles["milestones"], ["id", "name", "target"], {"status": {"已完成", "进行中", "未到期", "延期"}})
    one("log", log, ["id", "date", "title"],
        {"kind": {"event", "qa", "view", "team", "financing", "legal", "holder"}})
    for r in log:
        if not set(r.get("angle") or []) <= ids:
            errs.append(f"log[{r.get('id')}] angle={r.get('angle')!r} 不合法")
        if r.get("kind") == "qa" and not (r.get("quarter") and r.get("angle")):
            errs.append(f"log[{r.get('id')}] qa 须带 quarter 和 angle")
    for e in errs:
        print("ERROR", e)
    print(f"intc qual: {len(errs)} errors")
    return 1 if errs else 0


def main():
    if sys.argv[1:] == ["qual"]:
        return validate_qual()
    fin = load("intc", "fin")
    errs, warns = validate_row(fin[-1], fin)
    for w in warns:
        print("WARN", w)
    for e in errs:
        print("ERROR", e)
    print(f"intc {fin[-1]['q']}: {len(errs)} errors")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
