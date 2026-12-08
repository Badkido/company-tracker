# 公司追踪看板

静态网站 + Python 定时任务。设计与口径见 [SPEC.md](SPEC.md)。目前有 PDD、腾讯（0700.HK，说明见 SPEC_tencent）和英特尔（INTC）。

## 目录
- `site/` 前端（HTML + d3，读 `data/` 下的 JSON）；`data/<公司>/` 数据；`scripts/` 抽取脚本；`.github/workflows/` 定时任务与部署。
- 本地预览：在仓库根目录 `python3 -m http.server`，打开 `http://localhost:8000/site/`。

## 手动触发各任务
GitHub → Actions → 选 `price` / `edgar` / `13f` / `qual` / `deploy` → Run workflow。本地：
```bash
pip install -r requirements.txt
cd scripts
python price.py pdd
SEC_USER_AGENT="姓名 邮箱" python edgar_pdd.py check      # 或 backfill（回补并与 seed 核对）
SEC_USER_AGENT="姓名 邮箱" python thirteenf.py pdd
ANTHROPIC_API_KEY=... python qual_draft.py weekly          # 或 qa <文字稿.txt>
python validate.py pdd
```
需要的仓库 Secrets：`SEC_USER_AGENT`（"姓名 邮箱"）、`ANTHROPIC_API_KEY`。

## 投资人持仓
`scripts/investors.py` 抓 `data/investors/config.json` 里各家最近 8 季的 13F 全部持仓，写 `holdings.json`；任一申报与其封面页合计对不上就整体不写。随 `13f` 任务每周运行。港股由 `scripts/hk_investors.py` 按 `config.json` 的 `hk_names` 查披露易，写 `hk.json`（`hkdi` 任务每周一运行）。其他市场清单 `other.json` 手工维护（只收原始披露），建议每季 13F 截止后更新。

## 改手工参数
只改 `data/pdd/config.json`（税率、`eps26e_rmb`、`market_view`、13F 名单与 CIK/CUSIP、模型名）。其他 JSON 由脚本生成；情景表 `scen.json` 手工维护。

## 新增一家公司
1. `data/companies.json` 加一行；建 `data/<id>/`，放 `config.json`、`fin.json` 等同结构文件（不适用字段为 `null`）。
2. 在 `scripts/` 写该公司的 adapter（输出与 `fin.json` 相同字段），在 workflows 里加任务。
3. 前端：复制 `index.html` 里 `#pdd` 区块并按 id 改名，`app.js` 的 `main()` 按公司 id 读取数据（目前仅 PDD 已接通）。

## 待办 / 未验证
- `edgar_pdd.py` 只用合成的新闻稿 HTML 测过，需要用真实 6-K 跑 `backfill` 验收（SPEC 3.4、9.2）。
- `thirteenf.py` 需先填 CIK 与 CUSIP（config.json 里为 `null`）。
- 净现金按 SPEC 4.1 自动计算；6-K 无长期投资科目，用 config.json 的 `lt_inv_manual_rmb_mn`（46046，由原手工 74.0 倒推），每年 20-F 后更新。

## 腾讯（0700.HK）
- 数据：`data/tencent/`。`fin.json`（12 个季度，来自港交所披露易业绩公告）、`shares.json`（月报表股本）、`val.json`（行情与汇率）、`config.json`（手工参数）、`ai.json`/`log.json`（定性，Claude 起草后人工审核）。`holders.json`（权益披露，`hkex_di.py`）、`people.json`（年报“董事及高级管理层”，手工整理自 2025 年年报，年度更新）。
- 页面：`site/tencent.js`，四个标签页；估值框架在前端按 `config.json` 参数实时计算（每股价值 = ① 核心业务 ＋ ② 投资组合 ＋ ③ 净现金 − ④ AI 拖累，公式见 SPEC_tencent §5.2）。
- 手动触发（GitHub → Actions → `tencent`，选 `price` / `results` / `monthly`）。本地：
```bash
cd scripts
python hkex_tencent.py backfill 12   # 回补 12 个季度（会缓存 PDF 文本到 scripts/.cache_tencent）
python hkex_tencent.py check         # 只处理新公告
python hkex_monthly.py 14
python hkex_di.py                    # 主要股东（权益披露）
python price_tencent.py
python validate_tencent.py
```
- `config.json` 参数：`pe_options/pe_default` 核心 PE；`disc_options/disc_default` 投资组合折扣；`ai_modes/ai_mode_default` AI 拖累口径（不扣 / 近 4 季 / 最新季 ×4）；`r_options/r_default` 零增长要求回报率；`tax_override` 非空则覆盖有效税率；`market_view` 一行市场观点。
- 不做：日度回购、南向资金。定性内容不走 `qual_draft.py`，由外部 agent 按 `inbox/AGENT_PROMPT_tencent.md` 提交 PR。未完成：`op_exai` 之前季度的 AI 拖累（公司未披露，按 0 计）。研发费用公告不单列，表中为含研发的一般及行政。

## 英特尔（INTC）
- 数据：`data/intc/`。自动生成：`fin.json`（SEC 8-K 业绩新闻稿 + 10-Q / 10-K，百万美元）、`guide.json`、`val.json`、`hist.json`（XBRL，40 个季度）。手工或审核维护：`config.json`、`angles.json`、`log.json`、`holders.json`、`people.json`。页面：`site/intc.js`。
- 任务：`edgar_intc`（每天两次；校验通过直接上线，未过开 PR，**合并即上线**；分部重述另开 issue）、`price`（含 INTC、MBLY）。定性内容由外部 agent 按 `inbox/AGENT_PROMPT_intc.md` 开 PR，`intc-qual-check` 校验格式，人工审核合并。
- 手动触发：GitHub → Actions → `edgar_intc` / `price` → Run workflow。本地：
```bash
cd scripts
SEC_USER_AGENT="姓名 邮箱" python edgar_intc.py check      # 或 backfill（回补 12 季）
SEC_USER_AGENT="姓名 邮箱" python xbrl_intc_hist.py
python price.py intc
python validate_intc.py          # 校验最新季；validate_intc.py qual 校验定性文件
```
- `config.json` 参数：`r_options/r_default` 要求回报率；`g_options/g_default` 永续增长；`n_options/n_default` 超额回报期限（`null` = 永续）；`bv_basis_options/bv_basis_default` 账面 `book` / 有形 `tangible`；`cip_disc_options/cip_disc_default` 在建工程折扣；`roe_tiers` 三档情景（ROE、说明、默认概率）；`foundry_tier` 角度二当前判定的档位；`tsmc_roe_ref`、`tsmc_roe_note`、`tsmc_roe_q`（手工录入 `{"q","roe","source"}`）；`ref_2021`；`cfo_threshold_mn` 经营现金流门槛（TTM）；`rev_levels_mn` ROE 换算利润用的营收档；`mbly_shares_held_mn` Mobileye 持股数（百万股）；`price_ticker`、`mbly_ticker`；`market_view`；`calendar`。
- 估值公式（前端实时计算）：B = 每股净资产（账面或有形）− 在建工程 × 折扣 ÷ 股数；P/B = 股价 ÷ B。永续：隐含 ROE = g + P/B ×（r − g），情景价 = B ×（ROE − g）÷（r − g）。N 年（g = 0）：AF =（1 −（1 + r）^−N）÷ r，隐含 ROE = r +（P/B − 1）÷ AF，情景价 = B ×（1 +（ROE − r）× AF）。实际 ROE = TTM 归母净利润 ÷（本季与 4 季前权益均值）。
- 口径：资本开支为总额（含筹资活动中的购置设备付款）；合作方出资为扣除分配后的净额（26Q2 含回购 Apollo 持有的 Fab 34 股权）；在建工程只有 10-K 披露。
