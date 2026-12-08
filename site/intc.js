// 英特尔（INTC）页面。依赖 app.js 里的全局：d3、$、load、fillBody、qn、prevYear。
// 单位：fin.json 为百万美元，页面显示亿美元（÷100）。口径见 SPEC_intc §3、§5、§7。
(() => {
  const S = {};
  const MONO = 'ui-monospace,SFMono-Regular,Menlo,Consolas,monospace';
  const ANGLE = { cash: '一', foundry: '二', val: '三' };
  const TOPICS = {
    cash: ['PC 市场', 'DCAI 供需与定价', '资本开支指引', '融资动作', '成本'],
    foundry: ['良率', '节点进度', '产能与晶圆厂', '外部代工收入表述', '资本开支纪律'],
    val: ['评级变化', '影响净资产的事件', 'TSMC 长期 ROE 目标']
  };
  const ok = (v) => v != null && Number.isFinite(v);
  const num = (v, d = 1) => (ok(v) ? d3.format(',.' + d + 'f')(v) : '—');
  const yi = (v, d = 1) => (ok(v) ? num(v / 100, d) : '—');
  const pct = (v, d = 1) => (ok(v) ? d3.format('.' + d + '%')(v) : '—');
  const usd = (v, d = 1) => (ok(v) ? '$' + num(v, d) : '—');
  const pp = (v) => (ok(v) ? (v > 0 ? '+' : v < 0 ? '−' : '') + num(Math.abs(v) * 100) + 'pp' : '—');
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const link = (text, href, cls) => {
    if (!href) return el('span', cls, text);
    const a = el('a', 'src' + (cls ? ' ' + cls : ''), text);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    return a;
  };
  const sum = (...xs) => (xs.every(ok) ? xs.reduce((a, b) => a + b, 0) : null);
  const div = (a, b) => (ok(a) && ok(b) && b !== 0 ? a / b : null);

  // ---- 派生（不入库） ----
  const at = (i) => S.fin[i] || {};
  const yago = (r) => S.fin.find((x) => x.q === prevYear(r.q || '00Q1')) || {};
  const ttm = (i, f) => (i < 3 ? null : sum(...[0, 1, 2, 3].map((k) => f(at(i - k)))));
  const debtTotal = (r) => sum(r.debt_st, r.debt_lt);
  const cashSti = (r) => (ok(r.cash) && ok(r.sti) ? r.cash + r.sti + (r.trading || 0) : null);
  const netDebt = (r) => (ok(debtTotal(r)) && ok(cashSti(r)) ? debtTotal(r) - cashSti(r) : null);
  const tbv = (r) => (ok(r.eq_intel) && ok(r.goodwill) && ok(r.intang) ? r.eq_intel - r.goodwill - r.intang : null);
  const bvps = (r) => div(r.eq_intel, r.shares_out);
  const tbvps = (r) => div(tbv(r), r.shares_out);
  const gap = (r) => (ok(r.capex) && ok(r.cfo) ? r.capex - r.cfo : null);
  const netDebtIssue = (r) => (ok(r.debt_issue) && ok(r.debt_repay) && ok(r.cp_net) ? r.debt_issue - r.debt_repay + r.cp_net : null);
  const extFund = (r) => sum(netDebtIssue(r), r.eq_public, r.eq_strategic, r.partner, r.sub_sale, r.gov_incent);
  const extDep = (i) => div(ttm(i, extFund), ttm(i, (r) => r.capex));
  const sameSeg = (a, b) => a.seg_basis && a.seg_basis === b.seg_basis;
  const segYoy = (r, k) => { const y = yago(r); return sameSeg(r, y) && ok(r[k]) && y[k] ? r[k] / y[k] - 1 : null; };
  const segMargin = (r, seg) => div(r['op_' + seg], r['rev_' + seg]);
  const decMargin = (i) => {
    const r = at(i), p = at(i - 1);
    if (!ok(r.rev) || !ok(p.rev) || Math.abs(r.rev - p.rev) < 200) return null;
    return (r.gp - p.gp) / (r.rev - p.rev);
  };
  const cipLatest = (i) => { for (let k = i; k >= 0; k--) if (ok(at(k).cip)) return at(k); return null; };

  // ---- 估值（SPEC §5.3） ----
  // 所选净资产口径的总额与每股值；i 为季度下标
  function basis(i, p) {
    const r = at(i);
    const c = cipLatest(i);
    const cut = p.cip > 0 ? (c ? c.cip * p.cip : null) : 0;
    const base = p.basis === 'tangible' ? tbv(r) : r.eq_intel;
    const eq = ok(base) && ok(cut) ? base - cut : null;
    return { eq, B: div(eq, r.shares_out), cip: c };
  }
  const annuity = (r, n) => (1 - Math.pow(1 + r, -n)) / r;
  const impliedRoe = (PB, p) => (!ok(PB) ? null : p.n ? p.r + (PB - 1) / annuity(p.r, p.n) : p.g + PB * (p.r - p.g));
  const tierPrice = (B, roe, p) => (!ok(B) ? null : p.n ? B * (1 + (roe - p.r) * annuity(p.r, p.n)) : (B * (roe - p.g)) / (p.r - p.g));
  const roeAt = (i, p) => impliedRoe(div(S.val.price, basis(i, p).B), p);
  const defaults = () => ({ r: S.cfg.r_default, g: S.cfg.g_default, n: S.cfg.n_default, basis: 'book', cip: 0 });
  const actualRoe = (i, k) => div(ttm(i, (r) => r[k]), i < 4 ? null : (at(i).eq_intel + at(i - 4).eq_intel) / 2);
  const percentile = (vals, v) => (ok(v) && vals.length ? vals.filter((x) => x < v).length / vals.length : null);

  // ---- 通用表格 ----
  // head: 文字数组；rows: {cells:[值|Node|{v,cls}], cls, grp}
  function table(node, head, rows) {
    node.textContent = '';
    const thead = node.createTHead().insertRow();
    head.forEach((h, k) => thead.appendChild(Array.isArray(h) ? el('th', h[1], h[0]) : el('th', k ? 'n' : '', h)));
    const cols = head.length;
    const tb = node.createTBody();
    rows.forEach((row) => {
      if (row.grp) {
        const th = el('th', '', row.grp);
        th.colSpan = cols;
        const tr = tb.insertRow();
        tr.className = 'grp';
        tr.appendChild(th);
        return;
      }
      const tr = tb.insertRow();
      if (row.cls) tr.className = row.cls;
      row.cells.forEach((c, k) => {
        const td = tr.insertCell();
        td.className = k ? 'n' : 'nowrap lv' + (row.lv ?? 'p');
        if (Array.isArray(head[k])) td.className = head[k][1];
        const obj = c && typeof c === 'object' && !(c instanceof Node) ? c : { v: c };
        if (obj.cls) td.className += ' ' + obj.cls;
        if (obj.v instanceof Node) td.appendChild(obj.v);
        else td.textContent = obj.v ?? '—';
      });
    });
  }

  // ---- 顶部 ----
  function renderHead() {
    const i = S.fin.length - 1, L = at(i), v = S.val;
    $('in-date').textContent = `价格 ${v.price_date || '—'}${v.stale ? '（行情未更新）' : ''} · 财务截至 ${L.q}`
      + (L.shares_q !== L.q ? ` · 股本截至 ${L.shares_q} 10-Q` : '');
    const mcap = v.price * v.shares_mn;
    $('in-price').textContent = usd(v.price, 2);
    $('in-mcap').textContent = num(mcap / 100, 0);
    $('in-pb').textContent = num(div(v.price, bvps(L)), 2) + 'x';
    $('in-ptbv').textContent = num(div(v.price, tbvps(L)), 2) + 'x';
    $('in-roe').textContent = pct(roeAt(i, defaults()));
    $('in-roe-lab').textContent = `隐含 ROE（r ${pct(S.cfg.r_default, 0)} · g ${pct(S.cfg.g_default, 0)}）`;
    $('in-pe').textContent = num(div(mcap, ttm(i, (r) => r.ni_ng)), 1) + 'x';
    const nd = netDebt(L);
    $('in-nd-lab').textContent = nd < 0 ? '净现金（亿美元）' : '净债务（亿美元）';
    $('in-nd').textContent = yi(Math.abs(nd), 0);
    $('in-view').textContent = S.cfg.market_view || '';
  }

  // ---- 标签 1：公司档案 ----
  function renderProfile() {
    const F = S.fin, n = F.length, cols = F.slice(-4);
    const rows = [];
    const grp = (g) => rows.push({ grp: g });
    const row = (name, f, lv = 0, ratio = false) => rows.push({ lv, cls: ratio ? 'ratio' : '', cells: [name, ...cols.map((r) => f(r, F.indexOf(r)))] });
    const money = (name, f, lv = 0) => row(name, (r, i) => yi(f(r, i)), lv);
    const ratio = (name, f, lv = 1) => row(name, (r, i) => pct(f(r, i)), lv, true);
    const yoy = (r, k) => (ok(r[k]) && yago(r)[k] ? r[k] / yago(r)[k] - 1 : null);
    grp('收入');
    money('营业收入', (r) => r.rev);
    ratio('同比', (r) => yoy(r, 'rev'));
    [['CCPG', 'rev_ccpg'], ['DCAI', 'rev_dcai'], ['Foundry（含内部）', 'rev_fdy']].forEach(([name, k]) => {
      money(name, (r) => r[k], 1);
      ratio('同比', (r) => segYoy(r, k), 2);
    });
    money('All Other', (r) => r.rev_other, 1);
    grp('利润');
    money('毛利', (r) => r.gp);
    ratio('GAAP 毛利率', (r) => div(r.gp, r.rev));
    ratio('non-GAAP 毛利率', (r) => r.gm_ng);
    money('研发', (r) => r.rd);
    ratio('费用率', (r) => div(r.rd, r.rev));
    money('销售及管理', (r) => r.mga);
    ratio('费用率', (r) => div(r.mga, r.rev));
    money('GAAP 经营利润', (r) => r.op);
    ratio('经营利润率', (r) => div(r.op, r.rev));
    money('归母净利润（GAAP）', (r) => r.ni);
    money('non-GAAP 归母净利润', (r) => r.ni_ng);
    row('稀释 EPS GAAP（美元）', (r) => num(r.eps, 2));
    row('稀释 EPS non-GAAP（美元）', (r) => num(r.eps_ng, 2));
    grp('现金流');
    money('经营现金流', (r) => r.cfo);
    money('资本开支总额', (r) => r.capex);
    money('补贴 + 合作方出资（净额）', (r) => sum(r.gov_incent, r.partner));
    money('调整后 FCF', (r) => r.adj_fcf);
    money('折旧摊销', (r) => sum(r.dep, r.amort));
    grp('资产负债');
    money('现金及短期投资', cashSti);
    money('总债务', debtTotal);
    row('净债务', (r) => { const v = netDebt(r); return v < 0 ? `净现金 ${yi(-v)}` : yi(v); });
    money('物业厂房设备净值', (r) => r.ppe);
    row('其中在建工程', (r) => yi(r.cip), 1, true);
    money('股权投资（账面）', (r) => r.eq_inv);
    const mv = ok(S.cfg.mbly_shares_held_mn) && ok(S.val.mbly_price) ? S.val.mbly_price * S.cfg.mbly_shares_held_mn : null;
    row('Mobileye 持股市值（市值，非账面）', (r, i) => (i === n - 1 ? yi(mv) : '—'), 1);
    money('商誉及无形资产', (r) => sum(r.goodwill, r.intang));
    money('归属 Intel 股东权益', (r) => r.eq_intel);
    money('有形净资产', tbv);
    money('少数股东权益', (r) => r.nci);
    money('存货', (r) => r.inventory);
    grp('股本');
    row('期末流通股数（亿股）', (r) => num(r.shares_out / 100, 2));
    row('稀释加权股数（亿股）', (r) => num(r.wavg_dil / 100, 2));
    row('每股净资产（美元）', (r) => num(bvps(r), 2));
    row('每股有形净资产（美元）', (r) => num(tbvps(r), 2));
    table($('t-in-fin'), ['指标', ...cols.map((r) => r.q)], rows);

    fillBody($('t-in-hold'), S.holders, [
      { f: 'name', cls: 'nowrap' }, { f: 'type' },
      { cls: 'n', fmt: (r) => num(r.shares / 1e8, 2) },
      { cls: 'n', fmt: (r) => pct(r.pct) },
      { fmt: (r) => r.entry || '—' }, { f: 'asof', link: true }, { f: 'note' }
    ]);
    fillBody($('t-in-people'), S.people, [{ f: 'name', cls: 'nowrap' }, { f: 'age', cls: 'n' }, { f: 'title' }, { f: 'edu' }, { f: 'background' }]);
  }

  // ---- 定性 ----
  const statusEl = (s) => el('span', 'status ' + (s === '积极' ? 'up' : s === '警惕' ? 'down' : 'mid'), s);
  const angleById = (id) => S.angles.angles.find((a) => a.id === id);
  const filed = () => at(S.fin.length - 1).filed || '';

  function head(id) {
    const a = angleById(id);
    const box = $('in-head-' + id);
    box.textContent = '';
    const h = el('h3', '', `角度${ANGLE[id]} · ${a.name} `);
    h.appendChild(statusEl(a.status));
    box.appendChild(h);
    box.appendChild(el('p', 'note', '问题：' + a.question));
    box.appendChild(el('p', 'judge', a.judgment));
    const basisLine = el('p', 'note');
    basisLine.appendChild(link(`依据（${a.updated}）：${a.basis}`, a.source));
    if (id === 'foundry') {
      const tier = S.cfg.roe_tiers.find((t) => t.id === S.cfg.foundry_tier);
      const b = el('button', 'opt', `当前情景档：${tier ? tier.name : '—'}`);
      b.addEventListener('click', () => $('in-tiers').scrollIntoView({ behavior: 'smooth' }));
      basisLine.append(' ', b);
    }
    box.appendChild(basisLine);
  }

  function qualRow(it) {
    const p = el('p', 'logrow' + (it.date > filed() ? ' fresh' : ''));
    p.appendChild(el('span', 'd', `${it.date} · ${it.kind}`));
    if (it.secondhand) p.appendChild(el('span', 'tagx', '二手'));
    p.append(' ', link(it.text, it.source));
    return p;
  }

  function qual(id) {
    const box = $('in-qual-' + id);
    box.textContent = '';
    const items = S.angles.items.filter((i) => i.angle === id).sort((a, b) => (a.date < b.date ? 1 : -1));
    const topics = [...TOPICS[id], ...new Set(items.map((i) => i.topic).filter((t) => !TOPICS[id].includes(t)))];
    topics.forEach((topic) => {
      const list = items.filter((i) => i.topic === topic);
      box.appendChild(el('h4', '', topic));
      if (!list.length) box.appendChild(el('p', 'logrow note1', '暂无记录。'));
      list.slice(0, 3).forEach((it) => box.appendChild(qualRow(it)));
      if (list.length > 3) {
        const det = el('details', 'prod');
        det.appendChild(el('summary', 'note1', `更早 ${list.length - 3} 条`));
        list.slice(3).forEach((it) => det.appendChild(qualRow(it)));
        box.appendChild(det);
      }
    });
  }

  function renderCustomers() {
    const t = $('t-in-cust');
    fillBody(t, S.angles.customers, [
      { f: 'name', cls: 'nowrap' }, { f: 'type', cls: 'nowrap' }, { f: 'tech', cls: 'nowrap' }, { f: 'status', cls: 'nowrap' },
      { f: 'date', cls: 'nowrap', link: true }, { f: 'note' }
    ]);
    S.angles.customers.forEach((c, k) => { if (c.status === '报道') t.tBodies[0].rows[k].classList.add('ratio'); });
    fillBody($('t-in-mile'), S.angles.milestones, [
      { f: 'name' }, { f: 'target', cls: 'nowrap' }, { f: 'status', cls: 'nowrap' }, { fmt: (r) => r.note || '来源', link: true }
    ]);
  }

  // ---- 定量指标表 ----
  const dir = (a, b) => (!ok(a) || !ok(b) ? '—' : a - b > 0.005 ? '回升' : a - b < -0.005 ? '下降' : '持平');
  const dirCls = (s) => (s === '回升' ? 'up' : s === '下降' ? 'down' : '');

  function metricTable(node, defs) {
    const i = S.fin.length - 1;
    const y = S.fin.findIndex((r) => r.q === prevYear(at(i).q));
    const rows = defs.map((d) => {
      const a = d.f(i), b = d.f(i - 1), c = y < 0 ? null : d.f(y);
      const fmt = d.type === 'pct' ? pct : d.type === 'pp' ? pp : d.type === 'shares' ? (v) => num(v / 100, 2) : yi;
      const delta = !ok(a) || !ok(b) ? '—' : d.type === 'pct' || d.type === 'pp' ? pp(a - b)
        : (a > b ? '▲ ' : a < b ? '▼ ' : '') + yi(Math.abs(a - b));
      let signal = d.signal ? d.signal(a, b, i) : d.type === 'pct' ? dir(a, b) : '—';
      if (typeof signal === 'string') signal = { v: signal, cls: dirCls(signal) };
      return {
        cells: [d.name, fmt(a), fmt(b), fmt(c),
          { v: d.type === 'shares' && ok(a) && ok(b) ? pct(a / b - 1) : delta, cls: ok(a) && ok(b) ? (a > b ? 'up' : a < b ? 'down' : '') : '' },
          signal]
      };
    });
    table(node, ['指标', '最新季', '上一季', '去年同季', '较上季', '信号'], rows);
  }

  function renderMetrics() {
    const th = S.cfg.cfo_threshold_mn;
    metricTable($('t-in-m1'), [
      { name: 'CCPG 收入同比', type: 'pct', f: (i) => segYoy(at(i), 'rev_ccpg') },
      { name: 'CCPG 经营利润率', type: 'pct', f: (i) => segMargin(at(i), 'ccpg') },
      { name: 'DCAI 收入同比', type: 'pct', f: (i) => segYoy(at(i), 'rev_dcai') },
      { name: 'DCAI 经营利润率', type: 'pct', f: (i) => segMargin(at(i), 'dcai') },
      { name: '递减利润率（Δ毛利 ÷ Δ收入）', type: 'pct', f: decMargin,
        signal: (a, b, i) => (ok(a) && a > 1 && at(i).rev < at(i - 1).rev ? { v: '利润降幅大于收入降幅', cls: 'down' } : '—') },
      { name: '经营现金流（单季，亿美元）', f: (i) => at(i).cfo },
      { name: '经营现金流（TTM）', f: (i) => ttm(i, (r) => r.cfo),
        signal: (a) => (!ok(a) ? '—' : a >= th ? { v: '达到门槛', cls: 'up' } : { v: '低于门槛', cls: 'down' }) },
      { name: '资本开支总额（单季）', f: (i) => at(i).capex },
      { name: '调整后 FCF（单季）', f: (i) => at(i).adj_fcf },
      { name: '期末流通股数（亿股）', type: 'shares', f: (i) => at(i).shares_out,
        signal: (a, b) => (ok(a) && ok(b) && a / b - 1 > 0.005 ? { v: '稀释', cls: 'down' } : '—') }
    ]);
    const guideFor = (q) => S.guide.find((g) => g.for_q === q);
    metricTable($('t-in-m2'), [
      { name: 'Foundry 收入（含内部）同比', type: 'pct', f: (i) => segYoy(at(i), 'rev_fdy') },
      { name: 'Foundry 经营利润（亿美元）', f: (i) => at(i).op_fdy },
      { name: 'Foundry 经营亏损率', type: 'pct', f: (i) => segMargin(at(i), 'fdy') },
      { name: 'GAAP 毛利率', type: 'pct', f: (i) => div(at(i).gp, at(i).rev) },
      { name: 'non-GAAP 毛利率', type: 'pct', f: (i) => at(i).gm_ng },
      { name: 'non-GAAP 毛利率 vs 当季指引', type: 'pp', f: (i) => { const g = guideFor(at(i).q); return g && ok(g.gm_ng) && ok(at(i).gm_ng) ? at(i).gm_ng - g.gm_ng : null; } }
    ]);
  }

  function renderGap() {
    const i = S.fin.length - 1;
    const idx = [i - 3, i - 2, i - 1, i];
    const line = (name, f, lv = 0, cls = '') => ({ lv, cls, cells: [name, ...idx.map((k) => yi(f(at(k)))), yi(ttm(i, f))] });
    table($('t-in-gap'), ['亿美元', ...idx.map((k) => at(k).q), 'TTM'], [
      line('经营现金流', (r) => r.cfo),
      line('资本开支总额', (r) => r.capex),
      line('资金缺口（正数 = 缺钱）', gap),
      { grp: '外部来源' },
      line('债务净额（发行 − 偿还 + 商业票据）', netDebtIssue, 1),
      line('公开发行股票', (r) => r.eq_public, 1),
      line('战略 / 政府入股', (r) => r.eq_strategic, 1),
      line('合作方出资（净额）', (r) => r.partner, 1),
      line('其中：出资', (r) => r.partner_in, 2, 'ratio'),
      line('其中：分配 / 回购（26Q2 回购 Apollo 股权）', (r) => (ok(r.partner) && ok(r.partner_in) ? r.partner - r.partner_in : null), 2, 'ratio'),
      line('出售子公司股权', (r) => r.sub_sale, 1),
      line('政府补贴', (r) => r.gov_incent, 1),
      line('外部融资合计', extFund),
      { lv: 0, cells: ['外部融资依赖度（TTM ÷ 资本开支）', '—', '—', '—', '—', pct(extDep(i))] },
      line('备注：员工计划售股（不计入外部融资）', (r) => r.eq_emp, 0, 'ratio')
    ]);
  }

  function renderGuide() {
    const rows = S.fin.slice(-4).map((r) => ({ r, g: S.guide.find((x) => x.for_q === r.q) }));
    const next = S.guide.filter((g) => qn(g.for_q) > qn(at(S.fin.length - 1).q));
    next.forEach((g) => rows.push({ r: { q: g.for_q }, g }));
    table($('t-in-guide'), ['季度', '营收指引中值', '营收实际', '毛利率指引', '毛利率实际', 'EPS 指引', 'EPS 实际'], rows.map(({ r, g }) => {
      const mid = g && ok(g.rev_low) ? (g.rev_low + g.rev_high) / 2 : null;
      const beat = (a, b) => (ok(a) && ok(b) ? (a > b ? 'up' : a < b ? 'down' : '') : '');
      return {
        cls: r.rev == null ? 'new' : '',
        cells: [g && g.source_url ? link(r.q + (r.rev == null ? '（下季）' : ''), g.source_url) : r.q,
          yi(mid), { v: yi(r.rev), cls: beat(r.rev, mid) },
          pct(g?.gm_ng), { v: pct(r.gm_ng), cls: beat(r.gm_ng, g?.gm_ng) },
          num(g?.eps_ng, 2), { v: num(r.eps_ng, 2), cls: beat(r.eps_ng, g?.eps_ng) }]
      };
    }));
    const g = next[next.length - 1];
    $('in-guide-note').textContent = '营收单位亿美元；毛利率与 EPS 为 non-GAAP。' + (g ? `下季营收区间 ${yi(g.rev_low, 0)}–${yi(g.rev_high, 0)} 亿美元。` : '');
  }

  // ---- 总览条 ----
  function renderOverview() {
    const i = S.fin.length - 1, p = defaults(), th = S.cfg.cfo_threshold_mn;
    const cfo = ttm(i, (r) => r.cfo), cfoP = ttm(i - 1, (r) => r.cfo);
    const loss = segMargin(at(i), 'fdy'), lossP = segMargin(at(i - 1), 'fdy');
    const roe = roeAt(i, p), roeP = roeAt(i - 1, p);
    const box = $('in-over');
    box.textContent = '';
    [
      ['cash', `${yi(cfo, 0)} 亿 / 门槛 ${yi(th, 0)} 亿`, 'TTM 经营现金流', `上季 ${yi(cfoP, 0)} 亿`],
      ['foundry', pct(loss), 'Foundry 经营亏损率（单季）', `上季 ${pct(lossP)}`],
      ['val', `${pct(roe)} · TSMC 的 ${pct(div(roe, S.cfg.tsmc_roe_ref), 0)}`, '现价隐含 ROE 及占 TSMC 比例', `上季数据同价 ${pct(roeP)}`]
    ].forEach(([id, big, label, prev]) => {
      const a = angleById(id);
      const b = el('button', 'fblock');
      const t = el('span', '', `角度${ANGLE[id]} · ${a.name} `);
      t.appendChild(statusEl(a.status));
      b.append(t, el('span', 'note1', a.judgment), el('span', 'num big', big), el('span', 'note1', `${label}；${prev}`));
      b.addEventListener('click', () => $('in-head-' + id).scrollIntoView({ behavior: 'smooth' }));
      box.appendChild(b);
    });
    $('in-points').textContent = `本季要点：① 外部融资依赖度 ${pct(extDep(i - 1), 0)} → ${pct(extDep(i), 0)}；`
      + `② Foundry 经营亏损率 ${pct(lossP)} → ${pct(loss)}；③ 同一股价下隐含 ROE ${pct(roeP)} → ${pct(roe)}。`;
  }

  // ---- 角度三 ----
  function buttons(id, options, current, label, set, disabled) {
    const box = $(id);
    box.textContent = '';
    options.forEach((o) => {
      const b = el('button', 'opt', label(o));
      b.setAttribute('aria-pressed', o === current);
      b.disabled = !!disabled;
      b.addEventListener('click', () => { set(o); renderVal(); });
      box.appendChild(b);
    });
  }

  function renderVal() {
    const i = S.fin.length - 1, L = at(i), P = S.p, price = S.val.price, cfg = S.cfg;
    const eff = { ...P, g: P.n ? 0 : P.g };
    buttons('in-basis', cfg.bv_basis_options, P.basis, (o) => (o === 'book' ? '账面' : '有形'), (o) => { P.basis = o; });
    buttons('in-r', cfg.r_options, P.r, (o) => pct(o, 0), (o) => { P.r = o; });
    buttons('in-g', cfg.g_options, eff.g, (o) => pct(o, 0), (o) => { P.g = o; }, !!P.n);
    $('in-g-note').textContent = P.n ? 'N 年模式下 g = 0' : '';
    buttons('in-n', cfg.n_options, P.n, (o) => (o ? `${o} 年` : '永续'), (o) => { P.n = o; });
    buttons('in-cip', cfg.cip_disc_options, P.cip, (o) => pct(o, 0), (o) => { P.cip = o; });

    const { eq, B, cip } = basis(i, P);
    const perShare = (v) => div(v, L.shares_out);
    const cipCut = cip ? perShare(cip.cip * P.cip) : null;
    table($('t-in-nav'), ['每股（美元）', L.q], [
      { cells: ['账面净资产', num(bvps(L), 2)] },
      { lv: 1, cells: ['减：商誉及无形资产', num(-perShare(L.goodwill + L.intang), 2)] },
      { cells: ['有形净资产', num(tbvps(L), 2)] },
      { lv: 1, cells: [`减：在建工程折扣 ${pct(P.cip, 0)}${cip ? `（在建工程取 ${cip.q} 10-K）` : ''}`, P.cip ? num(-cipCut, 2) : '0.00'] },
      { cells: [`调整后（${P.basis === 'book' ? '账面' : '有形'}口径${P.cip ? '，扣折扣' : ''}）`, num(B, 2)] },
      { cls: 'ratio', cells: ['参考：少数股东权益（不在归属 Intel 权益内）', num(perShare(L.nci), 2)] }
    ]);

    const pb = div(price, bvps(L)), ptbv = div(price, tbvps(L)), adj = div(price, B);
    const hpb = S.hist.map((h) => h.pb), hptbv = S.hist.map((h) => h.ptbv);
    $('in-mult').textContent = `P/B ${num(pb, 2)}x（10 年分位 ${pct(percentile(hpb, pb), 0)}） · P/TBV ${num(ptbv, 2)}x（分位 ${pct(percentile(hptbv, ptbv), 0)}） · 调整后 P/B ${num(adj, 2)}x`;

    const roe = impliedRoe(adj, eff);
    const res = $('in-result');
    res.textContent = '';
    [['现价隐含 ROE', pct(roe)], ['占 TSMC 比例', pct(div(roe, cfg.tsmc_roe_ref), 0)],
      ['实际 ROE TTM（GAAP）', pct(actualRoe(i, 'ni'))], ['实际 ROE TTM（non-GAAP）', pct(actualRoe(i, 'ni_ng'))]].forEach(([k, v]) => {
      const d = el('div', 'tile');
      d.append(el('span', 'lab', k), el('span', 'num', v));
      res.appendChild(d);
    });

    table($('t-in-matrix'), ['r ＼ g', ...(eff.n ? [`0%（${eff.n} 年）`] : cfg.g_options.map((g) => pct(g, 0)))], cfg.r_options.map((r) => ({
      cells: [pct(r, 0), ...(eff.n ? [0] : cfg.g_options).map((g) => {
        const v = impliedRoe(adj, { ...eff, r, g });
        return { v: `${pct(v)}（${pct(div(v, cfg.tsmc_roe_ref), 0)}）`, cls: r === eff.r && g === eff.g ? 'curcell' : '' };
      })]
    })));

    const need = ok(roe) && ok(eq) ? roe * eq : null;
    const rev = ttm(i, (r) => r.rev);
    const levels = [['TTM 营收', rev], ...cfg.rev_levels_mn.map((x) => ['营收', x])];
    table($('t-in-need'), ['', '营收（亿美元）', '净利润（亿美元）', '净利率'], [
      ...levels.map(([name, x]) => ({ cells: [`所需：按${name}`, yi(x, 0), yi(need, 0), pct(div(need, x))] })),
      { cls: 'ratio', cells: ['对照：TTM non-GAAP 归母净利润', yi(rev, 0), yi(ttm(i, (r) => r.ni_ng), 0), pct(div(ttm(i, (r) => r.ni_ng), rev))] },
      { cls: 'ratio', cells: ['对照：TTM GAAP 归母净利润', yi(rev, 0), yi(ttm(i, (r) => r.ni), 0), pct(div(ttm(i, (r) => r.ni), rev))] },
      { cls: 'ratio', cells: ['对照：2021 年', yi(cfg.ref_2021.rev, 0), yi(cfg.ref_2021.ni, 0), pct(div(cfg.ref_2021.ni, cfg.ref_2021.rev))] }
    ]);

    renderTiers(B, eff);

    const q = cfg.tsmc_roe_q[cfg.tsmc_roe_q.length - 1];
    table($('t-in-ladder'), ['参照', 'ROE', ['说明', 'wraptext']], [
      { cells: ['TSMC（参考上限）', pct(cfg.tsmc_roe_ref, 0), cfg.tsmc_roe_note] },
      { cells: ['TSMC 最新季', q ? link(`${pct(q.roe)}（${q.q}）`, q.source) : '—', q ? 'TSMC 季度管理报告' : '待手工录入 config.tsmc_roe_q'] },
      { cells: ['Intel 2021 年', pct(cfg.ref_2021.roe), 'XBRL：归母净利润 ÷ 年初年末平均权益'] },
      { cells: ['一般重资产半导体', '12–15%', '经验区间'] },
      { cells: ['股权成本 r', pct(eff.r, 0), '当前所选'] },
      { cells: ['Intel 当前实际（TTM）', pct(actualRoe(i, 'ni')), `GAAP；non-GAAP ${pct(actualRoe(i, 'ni_ng'))}`] }
    ]);
  }

  function renderTiers(B, p) {
    const L = at(S.fin.length - 1), price = S.val.price;
    const tiers = S.cfg.roe_tiers.map((t) => ({ ...t, price: tierPrice(B, t.roe, p) }));
    const total = tiers.reduce((s, t) => s + S.probs[t.id], 0);
    const valid = Math.abs(total - 100) < 0.01;
    const weighted = valid && ok(B) ? tiers.reduce((s, t) => s + (S.probs[t.id] / 100) * t.price, 0) : null;
    table($('t-in-tiers'), ['情景', 'ROE', ['说明', 'wraptext'], '合理价', '概率 %'], [
      ...tiers.map((t) => {
        const input = el('input', 'prob');
        input.type = 'number';
        input.min = 0;
        input.max = 100;
        input.step = 5;
        input.value = S.probs[t.id];
        input.setAttribute('aria-label', t.name + ' 概率');
        input.addEventListener('change', () => { S.probs[t.id] = Number(input.value) || 0; renderTiers(B, p); });
        return {
          cls: t.id === S.cfg.foundry_tier ? 'curtier' : '',
          cells: [t.name, pct(t.roe, 0), t.desc, usd(t.price), input]
        };
      }),
      { cells: ['概率加权', '', { v: valid ? `较现价 ${pct(weighted / price - 1, 0)}` : `概率合计 ${total}%，须为 100%`, cls: valid ? '' : 'down' }, usd(weighted), `${total}`] }
    ]);
    drawBar([...tiers.map((t) => ({ v: t.price, label: t.name.replace('Foundry ', ''), kind: 'tier' })),
      { v: price, label: '现价', kind: 'price' },
      { v: bvps(L), label: '每股净资产', kind: 'ref' }, { v: tbvps(L), label: '每股有形净资产', kind: 'ref' }]);
  }

  // ---- 图 ----
  function frame(id, H) {
    const box = $(id);
    if (!box || !box.clientWidth) return null;
    box.textContent = '';
    const W = box.clientWidth;
    const svg = d3.select(box).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('font-family', MONO);
    return { box, W, H, svg };
  }

  function drawBar(marks) {
    S.marks = marks;
    const f = frame('in-c-pos', 112);
    if (!f) return;
    const pts = marks.filter((m) => ok(m.v));
    const x = d3.scaleLinear([Math.min(0, d3.min(pts, (m) => m.v)), d3.max(pts, (m) => m.v) * 1.08], [8, f.W - 8]);
    const mid = 56;
    f.svg.append('line').attr('x1', 8).attr('x2', f.W - 8).attr('y1', mid).attr('y2', mid).attr('stroke', 'var(--muted)');
    const used = { up: [], down: [] };
    pts.slice().sort((a, b) => a.v - b.v).forEach((m) => {
      const side = m.kind === 'ref' ? 'down' : 'up';
      const text = `${m.label} ${usd(m.v)}`;
      const w = [...text].reduce((s, c) => s + (c.charCodeAt(0) > 255 ? 11 : 6.6), 0);
      const tx = Math.min(Math.max(x(m.v) - w / 2, 0), f.W - w);
      let lane = 0;
      while (used[side].some((u) => u.lane === lane && tx < u.end + 6 && tx + w > u.start - 6)) lane++;
      used[side].push({ lane, start: tx, end: tx + w });
      const ty = side === 'up' ? mid - 12 - lane * 14 : mid + 20 + lane * 14;
      const color = m.kind === 'ref' ? 'var(--muted)' : 'var(--fg)';
      f.svg.append('line').attr('x1', x(m.v)).attr('x2', x(m.v)).attr('y1', side === 'up' ? ty + 4 : mid).attr('y2', side === 'up' ? mid : ty - 10)
        .attr('stroke', color).attr('stroke-width', m.kind === 'price' ? 2 : 1).attr('stroke-dasharray', m.kind === 'ref' ? '3 3' : null);
      f.svg.append('text').attr('x', tx).attr('y', ty).attr('font-size', 11).attr('fill', color)
        .attr('font-weight', m.kind === 'price' ? 600 : 400).text(text);
    });
  }

  // 通用图：bars（并列或堆叠）+ lines + 参考线；线尾 / 末柱旁标注，不用图例
  function chart(id, { x: labels, bars = [], stacked = false, lines = [], refs = [], fmt, tipFmt = fmt, every = 1, H = 230 }) {
    const f = frame(id, H);
    if (!f) return;
    const { box, W, svg } = f;
    const left = 40, right = Math.min(130, W * 0.32);
    const x = d3.scaleBand(labels, [left, W - right]).padding(0.2);
    const cx = (k) => x(labels[k]) + x.bandwidth() / 2;
    const stacks = labels.map((_, k) => {
      let up = 0, down = 0;
      return bars.map((b) => {
        const v = b.values[k] || 0;
        const from = v >= 0 ? up : down;
        if (v >= 0) up += v; else down += v;
        return [from, from + v];
      });
    });
    const all = [0, ...lines.flatMap((s) => s.values), ...refs.map((r) => r.v),
      ...(stacked ? stacks.flat(2) : bars.flatMap((b) => b.values))].filter(ok);
    const y = d3.scaleLinear(d3.extent(all), [H - 22, 10]).nice();
    y.ticks(4).forEach((t) => {
      svg.append('line').attr('x1', left).attr('x2', W - right).attr('y1', y(t)).attr('y2', y(t))
        .attr('stroke', t === 0 ? 'var(--muted)' : 'var(--line)').attr('stroke-width', t === 0 ? 1 : 0.5);
      svg.append('text').attr('x', left - 4).attr('y', y(t)).attr('dy', '0.32em').attr('text-anchor', 'end').attr('font-size', 10).attr('fill', 'var(--muted)').text(fmt(t));
    });
    const narrow = (W - left - right) / labels.length < 30 ? 2 : 1;
    labels.forEach((l, k) => {
      if ((labels.length - 1 - k) % (every * narrow)) return;
      svg.append('text').attr('x', cx(k)).attr('y', H - 6).attr('text-anchor', 'middle').attr('font-size', 10).attr('fill', 'var(--muted)').text(l);
    });
    const ends = [];
    const bw = stacked ? x.bandwidth() : x.bandwidth() / Math.max(bars.length, 1);
    bars.forEach((b, s) => {
      let lastY = null;
      labels.forEach((_, k) => {
        const v = b.values[k];
        if (!ok(v) || v === 0) return;
        const [a, z] = stacked ? stacks[k][s] : [0, v];
        svg.append('rect').attr('x', x(labels[k]) + (stacked ? 0 : s * bw)).attr('width', Math.max(bw - 1, 1))
          .attr('y', y(Math.max(a, z))).attr('height', Math.max(Math.abs(y(a) - y(z)), 0.5)).attr('fill', 'var(--fg)').attr('fill-opacity', b.opacity);
        lastY = y((a + z) / 2);
      });
      // 堆叠图的标签按堆叠顺序固定排列，避免随末季数值跳动
      ends.push({ y: stacked ? 20 + (bars.length - 1 - s) * 14 : lastY ?? y(0), text: b.name, mark: '■ ', opacity: b.opacity });
    });
    lines.forEach((s) => {
      svg.append('path').datum(s.values).attr('fill', 'none').attr('stroke', s.color).attr('stroke-width', s.w || 1.5).attr('stroke-dasharray', s.dash || null)
        .attr('d', d3.line().defined(ok).x((_, k) => cx(k)).y((v) => y(v)));
      const k = s.values.map(ok).lastIndexOf(true);
      if (k < 0) return;
      svg.append('circle').attr('cx', cx(k)).attr('cy', y(s.values[k])).attr('r', 2.5).attr('fill', s.color);
      ends.push({ y: y(s.values[k]), text: s.end || s.name, color: s.color });
    });
    refs.forEach((r) => {
      svg.append('line').attr('x1', left).attr('x2', W - right).attr('y1', y(r.v)).attr('y2', y(r.v)).attr('stroke', 'var(--muted)').attr('stroke-dasharray', '3 3');
      ends.push({ y: y(r.v), text: r.label, color: 'var(--muted)' });
    });
    ends.sort((a, b) => a.y - b.y);
    ends.forEach((e, k) => { if (k) e.y = Math.max(e.y, ends[k - 1].y + 12); });
    for (let k = ends.length - 1; k >= 0; k--) ends[k].y = Math.min(ends[k].y, (ends[k + 1]?.y ?? H - 4) - (ends[k + 1] ? 12 : 0));
    ends.forEach((e) => {
      const t = svg.append('text').attr('x', W - right + 4).attr('y', e.y).attr('dy', '0.32em').attr('font-size', 10).attr('fill', e.color === 'var(--muted)' ? 'var(--muted)' : 'var(--fg)');
      if (e.mark) t.append('tspan').attr('fill-opacity', e.opacity).text(e.mark);
      t.append('tspan').text(e.text);
    });
    const tip = el('div', 'tip');
    box.appendChild(tip);
    labels.forEach((l, k) => {
      svg.append('rect').attr('x', x(l) - x.step() * x.paddingInner() / 2).attr('y', 0).attr('width', x.step()).attr('height', H).attr('fill', 'transparent')
        .on('mousemove', (ev) => {
          tip.textContent = '';
          tip.appendChild(el('div', 't', l));
          [...bars, ...lines].forEach((s) => tip.appendChild(el('div', '', `${s.name} ${ok(s.values[k]) ? tipFmt(s.values[k]) : '—'}`)));
          const [mx, my] = d3.pointer(ev, box);
          tip.style.opacity = 1;
          tip.style.left = Math.max(0, Math.min(mx + 12, W - tip.offsetWidth)) + 'px';
          tip.style.top = Math.max(0, my - 20) + 'px';
        })
        .on('mouseleave', () => { tip.style.opacity = 0; });
    });
  }

  function redraw() {
    if (!S.fin || $('intc').hidden || $('in-track').hidden) return;
    const last = S.fin.slice(-8);
    const q = last.map((r) => r.q);
    const v = (f) => last.map((r) => { const x = f(r); return ok(x) ? x / 100 : null; });
    const money = d3.format(',.0f');
    chart('in-c-cash', {
      x: q, fmt: money,
      bars: [{ name: '经营现金流', values: v((r) => r.cfo), opacity: 0.85 }, { name: '资本开支', values: v((r) => r.capex), opacity: 0.45 }, { name: '调整后FCF', values: v((r) => r.adj_fcf), opacity: 0.2 }],
      refs: [{ v: S.cfg.cfo_threshold_mn / 400, label: '门槛' }]
    });
    chart('in-c-ext', {
      x: q, fmt: money, stacked: true, H: 260,
      bars: [['债务净额', netDebtIssue, 0.8], ['公开增发', (r) => r.eq_public, 0.62], ['战略入股', (r) => r.eq_strategic, 0.48],
        ['合作方净额', (r) => r.partner, 0.34], ['出售股权', (r) => r.sub_sale, 0.22], ['政府补贴', (r) => r.gov_incent, 0.12]]
        .map(([name, f, opacity]) => ({ name, values: v(f), opacity })),
      lines: [{ name: '资本开支', values: v((r) => r.capex), color: 'var(--bad)' }]
    });
    chart('in-c-seg', {
      x: q, fmt: money,
      lines: [{ name: 'CCPG', values: v((r) => (r.seg_basis ? r.op_ccpg : null)), color: 'var(--muted)' }, { name: 'DCAI', values: v((r) => (r.seg_basis ? r.op_dcai : null)), color: 'var(--fg)', w: 1.75 }]
    });
    chart('in-c-gm', {
      x: q, H: 300, fmt: d3.format('.0%'), tipFmt: pct,
      lines: [{ name: 'non-GAAP 毛利率', end: '毛利率 ' + pct(last[last.length - 1].gm_ng), values: last.map((r) => r.gm_ng), color: 'var(--fg)', w: 1.75 },
        { name: 'Foundry 经营亏损率', end: 'Foundry ' + pct(segMargin(last[last.length - 1], 'fdy'), 0), values: last.map((r) => segMargin(r, 'fdy')), color: 'var(--muted)', dash: '4 3' }],
      refs: [{ v: 0.4, label: '40%' }, { v: 0.42, label: '42%' }, { v: 0.45, label: '45%' }]
    });
    const L = S.fin[S.fin.length - 1];
    const now = { q: '现价', pb: div(S.val.price, bvps(L)), ptbv: div(S.val.price, tbvps(L)) };
    const h = [...S.hist, now];
    chart('in-c-hist', {
      x: h.map((r) => r.q), fmt: d3.format('.0f'), tipFmt: (x) => num(x, 2) + 'x', every: 8,
      lines: [['P/B', 'pb', 'var(--fg)'], ['P/TBV', 'ptbv', 'var(--muted)']].map(([name, k, color]) => ({
        name, color, values: h.map((r) => r[k]), end: `${name} ${num(now[k], 1)}x · ${pct(percentile(S.hist.map((r) => r[k]), now[k]), 0)}分位`
      }))
    });
    if (S.marks) drawBar(S.marks);
  }

  // ---- 问答、日历、事件 ----
  const angleTags = (a) => (a || []).map((x) => '角度' + ANGLE[x]).join(' ');

  function renderQa() {
    const L = at(S.fin.length - 1);
    const qa = S.log.filter((r) => r.kind === 'qa').sort((a, b) => (a.date < b.date ? 1 : -1)).slice(0, 4);
    fillBody($('t-in-qa'), qa, [{ f: 'quarter', cls: 'nowrap' }, { f: 'title', link: true }, { f: 'detail' }, { fmt: (r) => angleTags(r.angle), cls: 'nowrap' }], (r) => r.quarter === L.q);
  }

  function renderEvents() {
    const box = $('in-filter');
    box.textContent = '';
    [['all', '全部'], ['cash', '角度一'], ['foundry', '角度二'], ['val', '角度三']].forEach(([id, name]) => {
      const b = el('button', 'opt', name);
      b.setAttribute('aria-pressed', S.filter === id);
      b.addEventListener('click', () => { S.filter = id; renderEvents(); });
      box.appendChild(b);
    });
    const kinds = { event: '事件', view: '观点', team: '团队', financing: '融资', legal: '法律', holder: '股东' };
    const rows = S.log.filter((r) => kinds[r.kind] && (S.filter === 'all' || (r.angle || []).includes(S.filter))).sort((a, b) => (a.date < b.date ? 1 : -1));
    fillBody($('t-in-event'), rows, [
      { f: 'date', cls: 'nowrap' }, { fmt: (r) => kinds[r.kind], cls: 'nowrap' }, { fmt: (r) => angleTags(r.angle), cls: 'nowrap' },
      { f: 'title', link: true }, { f: 'detail' }
    ], (r) => r.date > filed());
    fillBody($('t-in-cal'), [...S.cfg.calendar].sort((a, b) => a.date.localeCompare(b.date)), [{ f: 'date', cls: 'nowrap' }, { f: 'event' }, { fmt: (r) => angleTags(r.angle), cls: 'nowrap' }]);
  }

  // ---- 导航与入口 ----
  function showIn(id) {
    document.querySelectorAll('.intab').forEach((b) => {
      const on = b.dataset.tab === id;
      b.setAttribute('aria-selected', on);
      $(b.dataset.tab).hidden = !on;
    });
    redraw();
  }
  window.inShown = redraw;

  async function main() {
    const names = ['fin', 'guide', 'val', 'hist', 'config', 'angles', 'log', 'holders', 'people'];
    const data = await Promise.all(names.map((n) => load(`intc/${n}.json`)));
    [S.fin, S.guide, S.val, S.hist, S.cfg, S.angles, S.log, S.holders, S.people] = data;
    S.p = { r: S.cfg.r_default, g: S.cfg.g_default, n: S.cfg.n_default, basis: S.cfg.bv_basis_default, cip: S.cfg.cip_disc_default };
    S.probs = Object.fromEntries(S.cfg.roe_tiers.map((t) => [t.id, Math.round(t.prob * 100)]));
    S.filter = 'all';
    document.querySelectorAll('.intab').forEach((b) => b.addEventListener('click', () => {
      showIn(b.dataset.tab);
      history.replaceState(null, '', '#' + b.dataset.tab);
    }));
    window.addEventListener('resize', redraw);
    renderHead();
    renderProfile();
    renderOverview();
    ['cash', 'foundry', 'val'].forEach((id) => { head(id); qual(id); });
    renderCustomers();
    renderMetrics();
    renderGap();
    renderGuide();
    renderVal();
    renderQa();
    renderEvents();
    const h = location.hash.slice(1);
    showIn(['in-profile', 'in-track', 'in-flow'].includes(h) ? h : 'in-track');
  }

  main().catch((e) => {
    $('intc').prepend(el('div', 'fail', '英特尔数据加载失败：' + e.message));
  });
})();
