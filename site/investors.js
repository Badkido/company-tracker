// 投资人页：data/investors/holdings.json（13F，脚本生成）+ other.json（非美股，手工）
(() => {
  const ACT = { new: '新建', add: '加仓', trim: '减仓', exit: '清仓', hold: '不变' };
  const MARK = { new: '新', add: '▲', trim: '▼', exit: '清' };
  const tone = (a) => (a === 'new' || a === 'add' ? 'up' : a === 'trim' || a === 'exit' ? 'down' : '');
  const pct = d3.format('.1%');
  const key = (p) => p.cusip + (p.put_call || '');
  const label = (p, all) => {
    const twin = all.some((o) => o.name === p.name && o.cusip !== p.cusip);
    return p.name + (twin ? ` · ${p.cls}` : '') + (p.put_call ? `（${p.put_call === 'Put' ? '看跌' : '看涨'}期权）` : '');
  };
  const prevWeight = (inv, p) => inv.quarters[1]?.positions.find((o) => key(o) === key(p))?.weight ?? 0;

  function cell(tr, text, cls, tag = 'td') {
    const el = document.createElement(tag);
    el.textContent = text;
    if (cls) el.className = cls;
    tr.appendChild(el);
    return el;
  }
  function body(table, rows, draw, empty) {
    const tb = table.querySelector('tbody');
    tb.textContent = '';
    rows.forEach((r) => draw(tb.appendChild(document.createElement('tr')), r));
    if (!rows.length) cell(tb.appendChild(document.createElement('tr')), empty).colSpan = table.querySelectorAll('thead th').length;
  }
  function head(table, cols) {
    const tr = table.querySelector('thead tr');
    tr.textContent = '';
    cols.forEach(([t, cls]) => cell(tr, t, cls, 'th'));
  }
  function link(td, href, text) {
    const a = document.createElement('a');
    a.href = href; a.target = '_blank'; a.rel = 'noopener'; a.textContent = text; a.style.color = 'inherit';
    td.appendChild(a);
  }
  const changeText = (p) => (p.split ? `拆股${p.chg ? ' ' + d3.format('+.1%')(p.chg) : ''}` : p.chg ? (Math.abs(p.chg) > 10 ? `${d3.format(',.0f')(p.chg + 1)} 倍` : d3.format('+.1%')(p.chg)) : '—');

  function changes(investors) {
    const rows = investors.flatMap((inv) => {
      const q = inv.quarters[0];
      return q.positions
        .filter((p) => p.action === 'new' || p.action === 'exit' || Math.abs(p.chg ?? 0) > 0.1)
        .map((p) => ({ inv, q, p, before: prevWeight(inv, p) }))
        .sort((a, b) => Math.max(b.p.weight, b.before) - Math.max(a.p.weight, a.before));
    });
    body($('t-iv-chg'), rows, (tr, { inv, q, p, before }) => {
      cell(tr, `${inv.alias} ${q.q}`, 'nowrap');
      cell(tr, label(p, q.positions));
      cell(tr, ACT[p.action], `nowrap ${tone(p.action)}`);
      cell(tr, changeText(p), 'n');
      cell(tr, before ? pct(before) : '—', 'n');
      cell(tr, p.shares ? pct(p.weight) : '—', 'n');
    }, '没有重要变动');
  }

  function common(investors) {
    const by = new Map();  // 前 6 位 CUSIP = 发行人
    investors.forEach((inv) => inv.quarters[0].positions.filter((p) => p.shares && !p.put_call).forEach((p) => {
      const id = p.cusip.slice(0, 6);
      const row = by.get(id) || { name: p.name, w: {} };
      row.w[inv.id] = (row.w[inv.id] || 0) + p.weight;
      by.set(id, row);
    }));
    const rows = [...by.values()].filter((r) => Object.keys(r.w).length > 1)
      .sort((a, b) => Object.keys(b.w).length - Object.keys(a.w).length || d3.sum(Object.values(b.w)) - d3.sum(Object.values(a.w)));
    head($('t-iv-common'), [['公司'], ...investors.map((i) => [i.alias, 'n'])]);
    body($('t-iv-common'), rows, (tr, r) => {
      cell(tr, r.name);
      investors.forEach((i) => cell(tr, r.w[i.id] == null ? '' : pct(r.w[i.id]), 'n'));
    }, '没有共同持仓');
  }

  function holdings(inv) {
    const qs = inv.quarters;
    const rows = new Map();  // 按最新出现的顺序：先本季持仓（按市值），再历史上持有过的
    qs.forEach((q) => q.positions.forEach((p) => {
      if (!rows.has(key(p))) rows.set(key(p), { p, at: {} });
      rows.get(key(p)).at[q.q] = p;
    }));
    const all = [...rows.values()].map((r) => r.p);
    const now = qs[0];
    const meta = $('iv-meta');
    meta.textContent = `${inv.name}：${now.q} 持仓 ${now.positions.filter((p) => p.shares).length} 项，市值 ${d3.format(',.1f')(now.total / 1e8)} 亿美元，申报日 ${now.filed}（`;
    link(meta, now.sources[0], '原文');
    meta.append(`）。${inv.note || ''} 右侧各列为组合占比；▲ 加仓、▼ 减仓、新 = 新建、清 = 清仓。`);
    head($('t-iv-hold'), [['股票'], ['股数（万）', 'n'], ['市值（亿美元）', 'n'], ['本季股数变化', 'n'], ...qs.map((q) => [q.q, 'n'])]);
    body($('t-iv-hold'), [...rows.values()], (tr, r) => {
      const p = r.at[now.q];
      cell(tr, label(r.p, all));
      cell(tr, p?.shares ? d3.format(',.1f')(p.shares / 1e4) : '—', 'n');
      cell(tr, p?.shares ? d3.format(',.2f')(p.value / 1e8) : '—', 'n');
      cell(tr, !p ? '—' : p.action === 'new' || p.action === 'exit' ? ACT[p.action] : changeText(p), `n ${tone(p?.action)}`);
      qs.forEach((q) => {
        const x = r.at[q.q];
        const text = !x ? '' : [MARK[x.action], x.shares ? pct(x.weight) : ''].filter(Boolean).join(' ');
        cell(tr, text, `n ${tone(x?.action)}`);
      });
    }, '没有持仓');
  }

  async function main() {
    const [data, manual, hk] = await Promise.all(['holdings', 'other', 'hk'].map((n) => load(`investors/${n}.json`)));
    const other = [...hk.entries, ...manual.entries];  // 港股自动查询，其余手工
    const list = data.investors;
    $('inv-date').textContent = `13F 更新于 ${data.updated}`;
    changes(list);
    common(list);
    const buttons = list.map((inv) => {
      const b = document.createElement('button');
      b.className = 'opt';
      b.textContent = inv.alias;
      b.addEventListener('click', () => pick(inv));
      $('iv-pick').appendChild(b);
      return b;
    });
    const pick = (inv) => {
      buttons.forEach((b, i) => b.setAttribute('aria-pressed', list[i] === inv));
      holdings(inv);
    };
    pick(list[0]);

    const name = Object.fromEntries(list.map((i) => [i.id, i.alias]));
    const none = list.filter((i) => !other.some((e) => e.investor === i.id)).map((i) => i.alias);
    $('iv-other-note').textContent = `只收原始披露。港股每周自动查询（最近 ${hk.checked}，近 30 天有申报的高亮）；其他市场手工维护（${manual.updated}）。${none.length ? `暂无记录：${none.join('、')}（不代表没有非美股持仓）。` : ''}`;
    body($('t-iv-other'), other, (tr, e) => {
      if (e.market === '香港' && Date.parse(hk.checked) - Date.parse(e.asof) <= 30 * 864e5) tr.className = 'new';
      cell(tr, name[e.investor], 'nowrap');
      cell(tr, e.name + (e.note ? `（${e.note}）` : ''));
      cell(tr, e.market, 'nowrap');
      cell(tr, e.value_usd_mn == null ? '—' : d3.format(',')(e.value_usd_mn), 'n');
      cell(tr, e.pct_company == null ? '—' : d3.format(e.market === '香港' ? '.2%' : '.1%')(e.pct_company), 'n');  // 5% 门槛附近要两位小数
      cell(tr, e.weight == null ? '—' : pct(e.weight), 'n');
      cell(tr, e.asof, 'nowrap');
      link(cell(tr, ''), e.source, e.via);
    }, '暂无记录');
  }

  main().catch((e) => {
    $('inv-date').textContent = '数据加载失败：' + e.message;
  });
})();
