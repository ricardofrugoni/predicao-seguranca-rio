/* Painel de alerta — segurança pública na cidade do Rio de Janeiro.
   Sem dependências: lê dados/painel.json (gerado por src/predicao_seguranca_rio/painel.py)
   e desenha gráficos em SVG. Textos vindos dos dados entram sempre via textContent. */
'use strict';

(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  const nf = new Intl.NumberFormat('pt-BR');
  const nfc = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
  const $ = (id) => document.getElementById(id);

  const estado = { indicador: 'roubo_rua', visao: 'mensal', periodo: 'tudo', grupo: 'todos' };
  let D = null;

  // ---------- utilitários ----------
  function el(tag, attrs, ...filhos) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'texto') n.textContent = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? '' : v);
    }
    for (const f of filhos) if (f !== null && f !== undefined) n.append(f);
    return n;
  }
  function sv(tag, attrs, estilo) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== undefined && v !== null) n.setAttribute(k, v);
    if (estilo) Object.assign(n.style, estilo);
    return n;
  }
  const rotMes = (m) => `${MESES[+m.slice(5) - 1]}/${m.slice(0, 4)}`;
  const rotMesCurto = (m) => `${MESES[+m.slice(5) - 1]}/${m.slice(2, 4)}`;
  const fmt = (v) => (v === null || v === undefined ? '—' : nf.format(Math.round(v)));
  function fmtPct(v) {
    if (v === null || v === undefined) return '—';
    const s = Math.abs(v).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    return (v > 0 ? '+' : v < 0 ? '−' : '') + s + '%';
  }
  function fmtData(iso) {
    return new Date(iso).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'America/Sao_Paulo' });
  }
  const deslocar = (mes, p) => {
    const t = +mes.slice(0, 4) * 12 + (+mes.slice(5) - 1) + p;
    return `${String(Math.floor(t / 12)).padStart(4, '0')}-${String((t % 12) + 1).padStart(2, '0')}`;
  };
  const regime = (mes, marcos) => marcos.filter((m) => mes >= m.mes).length;
  const indicador = (id) => D.indicadores.find((i) => i.id === id);
  const PALAVRA = { aumento: 'aumento', reducao: 'redução', estavel: 'estável' };
  const ICONE = { aumento: '▲', reducao: '▼', estavel: '●' };

  function ticks(max, n) {
    if (!(max > 0)) return [0, 1];
    const bruto = max / (n || 4);
    const mag = 10 ** Math.floor(Math.log10(bruto));
    const passo = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => s >= bruto);
    const out = [];
    for (let v = 0; v <= max + passo * 0.999; v += passo) out.push(+v.toFixed(6));
    return out;
  }
  const fmtEixo = (topo) => (v) => (topo >= 10000 ? nfc.format(v) : nf.format(v));

  // ---------- tooltip ----------
  const tip = $('tooltip');
  function mostrarTip(cx, cy, titulo, linhas, extra) {
    tip.replaceChildren();
    tip.append(el('div', { class: 'tooltip__titulo', texto: titulo }));
    for (const l of linhas) {
      const chave = el('span', { class: 'chave-linha' + (l.tracejada ? ' chave-linha--tracejada' : '') });
      chave.style.borderTopColor = l.cor;
      tip.append(el('div', { class: 'tooltip__linha' }, chave, el('strong', { texto: l.valor }), el('span', { texto: l.nome })));
    }
    if (extra) tip.append(el('div', { class: 'tooltip__titulo', texto: extra }));
    tip.hidden = false;
    const r = tip.getBoundingClientRect();
    let x = cx + 14, y = cy + 14;
    if (x + r.width > window.innerWidth - 8) x = cx - r.width - 14;
    if (y + r.height > window.innerHeight - 8) y = cy - r.height - 14;
    tip.style.left = Math.max(8, x) + 'px';
    tip.style.top = Math.max(8, y) + 'px';
  }
  const esconderTip = () => { tip.hidden = true; };

  // ---------- gráfico de linhas ----------
  function graficoLinhas(container, cfg) {
    container.replaceChildren();
    const meses = cfg.meses, n = meses.length;
    const W = Math.max(300, container.clientWidth), H = cfg.altura || 300;
    const estreito = W < 560;
    const m = { t: 26, r: cfg.rotuloFim === false ? 16 : (estreito ? 60 : 92), b: 30, l: estreito ? 44 : 56 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const passoX = n > 1 ? iw / (n - 1) : 0;
    const x = (i) => m.l + (n > 1 ? i * passoX : iw / 2);
    let max = 0;
    for (const s of cfg.series) for (const v of s.valores) if (v !== null && v > max) max = v;
    const yt = ticks(max, estreito ? 3 : 4), topo = yt[yt.length - 1];
    const y = (v) => m.t + (1 - v / topo) * ih;
    const fe = fmtEixo(topo);

    const svg = sv('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img', tabindex: 0, 'aria-label': cfg.ariaLabel || '' });
    // faixas
    for (const f of cfg.faixas || []) {
      const a = meses.indexOf(f.de), b = meses.indexOf(f.ate);
      if (a < 0 || b < 0) continue;
      const x0 = Math.max(m.l, x(a) - passoX / 2), x1 = Math.min(W - m.r, x(b) + passoX / 2);
      if (f.preencher !== false) svg.append(sv('rect', { x: x0, y: m.t - 18, width: x1 - x0, height: ih + 18 }, { fill: 'var(--faixa)' }));
      const t = sv('text', { x: x0 + 6, y: m.t - 6, class: 'eixo-texto' });
      t.textContent = f.rotulo;
      svg.append(t);
    }
    // grade e eixo y
    for (const v of yt) {
      svg.append(sv('line', { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), 'stroke-width': 1 }, { stroke: v === 0 ? 'var(--eixo)' : 'var(--grade)' }));
      const t = sv('text', { x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'eixo-texto' });
      t.textContent = fe(v);
      svg.append(t);
    }
    // eixo x
    const minPx = estreito ? 52 : 64;
    let rotulos = [];
    if (n > 30) {
      const anosPasso = Math.max(1, Math.ceil(minPx / (12 * passoX)));
      meses.forEach((mes, i) => { if (mes.endsWith('-01') && (+mes.slice(0, 4)) % anosPasso === 0) rotulos.push([i, mes.slice(0, 4)]); });
    } else {
      const k = [1, 2, 3, 6, 12].find((k) => k * passoX >= minPx) || 12;
      meses.forEach((mes, i) => { if ((+mes.slice(5) - 1) % k === 0) rotulos.push([i, rotMesCurto(mes)]); });
    }
    for (const [i, txt] of rotulos) {
      svg.append(sv('line', { x1: x(i), x2: x(i), y1: H - m.b, y2: H - m.b + 4 }, { stroke: 'var(--eixo)' }));
      const t = sv('text', { x: x(i), y: H - m.b + 18, 'text-anchor': 'middle', class: 'eixo-texto' });
      t.textContent = txt;
      svg.append(t);
    }
    // marcos de definição
    for (const mk of cfg.marcos || []) {
      const i = meses.indexOf(mk.mes);
      if (i <= 0) continue;
      const xm = x(i) - passoX / 2;
      svg.append(sv('line', { x1: xm, x2: xm, y1: m.t - 10, y2: H - m.b, 'stroke-width': 1 }, { stroke: 'var(--texto-2)', opacity: 0.55 }));
      const t = sv('text', { x: xm, y: m.t - 14, 'text-anchor': 'middle', class: 'rotulo-marco' });
      t.textContent = mk.letra;
      svg.append(t);
    }
    // séries
    for (const s of cfg.series) {
      let solido = '', tracejado = '';
      for (let i = 1; i < n; i++) {
        const a = s.valores[i - 1], b = s.valores[i];
        if (a === null || b === null) continue;
        const seg = `M${x(i - 1).toFixed(1)},${y(a).toFixed(1)}L${x(i).toFixed(1)},${y(b).toFixed(1)}`;
        if (s.provisorio && s.provisorio[i]) tracejado += seg; else solido += seg;
      }
      const base = { fill: 'none', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
      if (solido) svg.append(sv('path', { ...base, d: solido }, { stroke: s.cor }));
      if (tracejado) svg.append(sv('path', { ...base, d: tracejado, 'stroke-dasharray': '5 4' }, { stroke: s.cor }));
      s.valores.forEach((v, i) => {
        const isolado = v !== null && (i === 0 || s.valores[i - 1] === null) && (i === n - 1 || s.valores[i + 1] === null);
        if (isolado) svg.append(sv('circle', { cx: x(i), cy: y(v), r: 5, 'stroke-width': 2 }, { fill: s.cor, stroke: 'var(--superficie)' }));
      });
    }
    // rótulos de fim (somente se não colidem)
    if (cfg.rotuloFim !== false) {
      const fins = cfg.series.map((s) => {
        let i = s.valores.length - 1;
        while (i >= 0 && s.valores[i] === null) i--;
        return i >= 0 ? { s, i, v: s.valores[i] } : null;
      }).filter(Boolean);
      const escolhidos = cfg.rotuloSeries ? fins.filter((f) => cfg.rotuloSeries.includes(cfg.series.indexOf(f.s))) : fins;
      const colidem = escolhidos.some((a, k) => escolhidos.some((b, j) => j > k && Math.abs(y(a.v) - y(b.v)) < 16 && Math.abs(x(a.i) - x(b.i)) < 70));
      if (!colidem) {
        for (const f of escolhidos) {
          svg.append(sv('circle', { cx: x(f.i), cy: y(f.v), r: 4, 'stroke-width': 2 }, { fill: f.s.cor, stroke: 'var(--superficie)' }));
          const t = sv('text', { x: x(f.i) + 9, y: y(f.v) + 4, class: 'rotulo-fim' });
          t.textContent = fmt(f.v) + (f.s.sufixo ? ' ' + f.s.sufixo : '');
          svg.append(t);
        }
      }
    }
    // camada de interação
    const cruz = sv('line', { y1: m.t, y2: H - m.b, 'stroke-width': 1, visibility: 'hidden' }, { stroke: 'var(--texto-2)' });
    const pontos = cfg.series.map((s) => sv('circle', { r: 4.5, 'stroke-width': 2, visibility: 'hidden' }, { fill: s.cor, stroke: 'var(--superficie)' }));
    svg.append(cruz, ...pontos);
    const alvo = sv('rect', { x: m.l - passoX / 2, y: 0, width: iw + passoX, height: H }, { fill: 'transparent' });
    svg.append(alvo);
    let atual = -1;
    function marcar(i, cx, cy) {
      atual = i;
      cruz.setAttribute('x1', x(i)); cruz.setAttribute('x2', x(i)); cruz.setAttribute('visibility', 'visible');
      const linhas = [];
      cfg.series.forEach((s, k) => {
        const v = s.valores[i];
        if (v === null) { pontos[k].setAttribute('visibility', 'hidden'); return; }
        pontos[k].setAttribute('cx', x(i)); pontos[k].setAttribute('cy', y(v)); pontos[k].setAttribute('visibility', 'visible');
        linhas.push({ cor: s.cor, valor: fmt(v), nome: s.nome, tracejada: s.provisorio && s.provisorio[i] });
      });
      if (!linhas.length) linhas.push({ cor: 'transparent', valor: '—', nome: 'sem dado' });
      const extra = cfg.extraTooltip ? cfg.extraTooltip(i) : null;
      mostrarTip(cx, cy, rotMes(meses[i]), linhas, extra);
    }
    function limpar() {
      atual = -1; cruz.setAttribute('visibility', 'hidden');
      pontos.forEach((p) => p.setAttribute('visibility', 'hidden'));
      esconderTip();
    }
    alvo.addEventListener('pointermove', (e) => {
      const r = svg.getBoundingClientRect();
      const px = (e.clientX - r.left) * (W / r.width);
      const i = Math.max(0, Math.min(n - 1, Math.round((px - m.l) / (passoX || 1))));
      marcar(i, e.clientX, e.clientY);
    });
    alvo.addEventListener('pointerleave', limpar);
    svg.addEventListener('blur', limpar);
    svg.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return;
      e.preventDefault();
      let i = atual < 0 ? n - 1 : atual;
      if (e.key === 'ArrowLeft') i = Math.max(0, i - 1);
      if (e.key === 'ArrowRight') i = Math.min(n - 1, i + 1);
      if (e.key === 'Home') i = 0;
      if (e.key === 'End') i = n - 1;
      const r = svg.getBoundingClientRect();
      marcar(i, r.left + x(i) * (r.width / W), r.top + m.t);
    });
    container.append(svg);
  }

  // ---------- gráfico de colunas ----------
  function graficoColunas(container, itens, ariaLabel) {
    container.replaceChildren();
    const W = Math.max(300, container.clientWidth), H = 220;
    const estreito = W < 560;
    const m = { t: 22, r: 8, b: 28, l: estreito ? 44 : 56 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const banda = iw / itens.length, larg = Math.min(24, banda * 0.6);
    const max = Math.max(...itens.map((d) => d.valor));
    const yt = ticks(max, 3), topo = yt[yt.length - 1];
    const y = (v) => m.t + (1 - v / topo) * ih;
    const fe = fmtEixo(topo);
    const svg = sv('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'img', 'aria-label': ariaLabel });
    for (const v of yt) {
      svg.append(sv('line', { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }, { stroke: v === 0 ? 'var(--eixo)' : 'var(--grade)' }));
      const t = sv('text', { x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'eixo-texto' });
      t.textContent = fe(v);
      svg.append(t);
    }
    const ultimoCompleto = itens.map((d) => !d.parcial).lastIndexOf(true);
    itens.forEach((d, i) => {
      const cx = m.l + banda * (i + 0.5), x0 = cx - larg / 2, y0 = y(d.valor), base = y(0);
      const r = Math.min(4, (base - y0) / 2);
      const caminho = `M${x0},${base}V${y0 + r}Q${x0},${y0} ${x0 + r},${y0}H${x0 + larg - r}Q${x0 + larg},${y0} ${x0 + larg},${y0 + r}V${base}Z`;
      const barra = sv('path', { d: caminho }, { fill: 'var(--serie-1)', opacity: d.parcial ? 0.4 : 1 });
      svg.append(barra);
      const mostrarAno = !estreito || i % 2 === 0 || i === itens.length - 1;
      if (mostrarAno) {
        const t = sv('text', { x: cx, y: H - m.b + 18, 'text-anchor': 'middle', class: 'eixo-texto' });
        t.textContent = d.rotulo + (d.mistura ? '*' : '');
        svg.append(t);
      }
      if (i === ultimoCompleto || (d.parcial && !estreito)) {
        const t = sv('text', { x: cx, y: y0 - 6, 'text-anchor': 'middle', class: 'rotulo-fim' });
        t.textContent = d.parcial ? 'parcial' : (W < 700 ? nfc.format(d.valor) : fmt(d.valor));
        svg.append(t);
      }
      const hit = sv('rect', { x: cx - banda / 2, y: m.t, width: banda, height: ih }, { fill: 'transparent' });
      hit.addEventListener('pointermove', (e) => {
        barra.style.opacity = d.parcial ? 0.55 : 0.8;
        mostrarTip(e.clientX, e.clientY, d.rotulo, [{ cor: 'var(--serie-1)', valor: fmt(d.valor), nome: d.detalhe }], d.nota);
      });
      hit.addEventListener('pointerleave', () => { barra.style.opacity = d.parcial ? 0.4 : 1; esconderTip(); });
      svg.append(hit);
    });
    container.append(svg);
  }

  // ---------- sparkline ----------
  function sparkline(valores) {
    const W = 200, H = 36, n = valores.length;
    const vals = valores.filter((v) => v !== null);
    const max = Math.max(...vals), min = Math.min(...vals);
    const x = (i) => 2 + (i * (W - 8)) / (n - 1);
    const y = (v) => 4 + (1 - (v - min) / (max - min || 1)) * (H - 8);
    let d = '';
    valores.forEach((v, i) => {
      if (v === null) return;
      d += (i === 0 || valores[i - 1] === null ? 'M' : 'L') + x(i).toFixed(1) + ',' + y(v).toFixed(1);
    });
    const svg = sv('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, 'aria-hidden': 'true', preserveAspectRatio: 'none' });
    svg.append(sv('path', { d, fill: 'none', 'stroke-width': 1.5, 'stroke-linejoin': 'round', 'vector-effect': 'non-scaling-stroke' }, { stroke: 'var(--texto-2)', opacity: 0.6 }));
    const u = n - 1;
    if (valores[u] !== null) svg.append(sv('circle', { cx: x(u), cy: y(valores[u]), r: 3 }, { fill: 'var(--serie-1)' }));
    return svg;
  }

  // ---------- séries derivadas ----------
  function soma12(ind) {
    const v = D.series[ind.id], f = D.fases;
    const valores = [], provisorio = [];
    for (let i = 0; i < v.length; i++) {
      if (i < 11) { valores.push(null); provisorio.push(false); continue; }
      const janela = v.slice(i - 11, i + 1);
      const mesmoRegime = regime(D.meses[i - 11], ind.marcos) === regime(D.meses[i], ind.marcos);
      valores.push(janela.includes(null) || !mesmoRegime ? null : janela.reduce((a, b) => a + b, 0));
      provisorio.push(f.slice(i - 11, i + 1).includes(2));
    }
    return { valores, provisorio };
  }

  // ---------- seções ----------
  function deltaTexto(comp) {
    if (comp.estado !== 'comparavel') return null;
    return `${fmtPct(comp.variacao_pct)}`;
  }

  function renderCabecalho() {
    const r = D.recorte;
    const prov = r.meses_provisorios;
    $('subtitulo').textContent =
      `Registros mensais oficiais do ISP, de ${rotMes(r.inicio)} a ${rotMes(r.fim)}, organizados para acompanhar tendências e acender alertas na capital.` +
      (prov.length ? ` Os ${prov.length} meses mais recentes (${rotMes(prov[0])} a ${rotMes(prov[prov.length - 1])}) ainda são provisórios.` : '');
    $('meta').textContent = `Fonte: ${D.fonte.nome}` + (D.fonte.coletado_em ? ` · arquivo coletado em ${fmtData(D.fonte.coletado_em)}` : '');
    $('rodape').textContent =
      `Fonte: ${D.fonte.nome}, arquivo BaseMunicipioMensal.csv (SHA-256 ${D.fonte.snapshot_sha256.slice(0, 12)}…). ` +
      `Painel gerado em ${fmtData(D.gerado_em)}. Projeto independente de portfólio, sem vínculo com o ISP.`;
  }

  function renderResumo() {
    const comp = D.indicadores.filter((i) => i.doze_meses.estado === 'comparavel');
    const cont = { aumento: [], reducao: [], estavel: [] };
    comp.forEach((i) => cont[i.doze_meses.classe].push(i));
    const z = D.indicadores.find((i) => i.doze_meses.atual).doze_meses;
    const lim = nf.format(D.regras.limiar_estavel_pct);
    const maiores = cont.aumento.slice().sort((a, b) => b.doze_meses.variacao_pct - a.doze_meses.variacao_pct).slice(0, 3);
    $('resumo-frase').textContent =
      `De ${rotMes(z.atual[0])} a ${rotMes(z.atual[1])}, comparado aos 12 meses anteriores: ${cont.aumento.length} indicadores aumentaram, ` +
      `${cont.reducao.length} diminuíram e ${cont.estavel.length} ficaram estáveis (variação menor que ${lim}%).` +
      (maiores.length ? ` Maiores altas: ${maiores.map((i) => `${i.nome.toLowerCase()} (${fmtPct(i.doze_meses.variacao_pct)})`).join(', ')}.` : '');

    const box = $('tiles');
    box.replaceChildren();
    for (const ind of D.indicadores.filter((i) => i.destaque)) {
      const z12 = ind.doze_meses;
      let delta;
      if (z12.estado === 'comparavel') {
        delta = el('div', { class: `tile__delta tile__delta--${z12.classe}` },
          el('span', { 'aria-hidden': 'true', texto: ICONE[z12.classe] }),
          el('span', { texto: `${fmtPct(z12.variacao_pct)} · ${PALAVRA[z12.classe]}` }));
      } else {
        delta = el('div', { class: 'tile__delta tile__delta--bloqueada', texto: `Sem comparação: ${z12.motivo}` });
      }
      const ultimos = D.series[ind.id].slice(-36);
      const tile = el('button', { class: 'tile', type: 'button', onclick: () => selecionar(ind.id, true) },
        el('span', { class: 'tile__rotulo', texto: ind.nome }),
        el('span', { class: 'tile__valor', texto: fmt(z12.total_atual) }),
        el('span', { class: 'tile__contexto', texto: `${ind.unidade} nos últimos 12 meses` }),
        delta,
        sparkline(ultimos));
      tile.setAttribute('aria-label', `${ind.nome}: ${fmt(z12.total_atual)} ${ind.unidade} nos últimos 12 meses. ` +
        (z12.estado === 'comparavel' ? `${fmtPct(z12.variacao_pct)}, ${PALAVRA[z12.classe]}.` : `Sem comparação: ${z12.motivo}`) + ' Abrir no explorador.');
      box.append(tile);
    }
  }

  function renderFiltroGrupos() {
    const box = $('filtro-grupos');
    box.replaceChildren();
    const opcoes = [{ id: 'todos', nome: 'Todos' }, ...D.grupos];
    for (const g of opcoes) {
      box.append(el('button', {
        type: 'button', class: 'chip', 'aria-pressed': String(estado.grupo === g.id), texto: g.nome,
        onclick: () => { estado.grupo = g.id; renderFiltroGrupos(); renderDivergente(); },
      }));
    }
  }

  function renderDivergente() {
    const z0 = D.indicadores.find((i) => i.doze_meses.atual).doze_meses;
    $('variacao-descricao').textContent =
      `Variação da soma de ${rotMes(z0.atual[0])}–${rotMes(z0.atual[1])} em relação a ${rotMes(z0.anterior[0])}–${rotMes(z0.anterior[1])}. ` +
      `Clique em uma linha para ver a série completa.`;
    const lista = D.indicadores.filter((i) => estado.grupo === 'todos' || i.grupo === estado.grupo);
    const comp = lista.filter((i) => i.doze_meses.estado === 'comparavel')
      .sort((a, b) => b.doze_meses.variacao_pct - a.doze_meses.variacao_pct);
    const box = $('divergente');
    box.replaceChildren();
    const lim = D.regras.limiar_estavel_pct;
    const leg = el('div', { class: 'legenda-div', 'aria-hidden': 'true' });
    for (const [cor, txt] of [['var(--aumento)', `aumento (≥ ${nf.format(lim)}%)`], ['var(--estavel)', 'estável'], ['var(--reducao)', `redução (≤ −${nf.format(lim)}%)`]]) {
      const k = el('span', { class: 'chave' }); k.style.background = cor;
      leg.append(el('span', {}, k, txt));
    }
    box.append(leg);
    const maxAbs = Math.max(10, ...comp.map((i) => Math.abs(i.doze_meses.variacao_pct)));
    for (const ind of comp) {
      const z = ind.doze_meses, p = z.variacao_pct;
      const largura = (Math.abs(p) / maxAbs) * 40; // % da área; deixa espaço para o rótulo
      const barra = el('span', { class: 'linha-div__barra ' + (p >= 0 ? 'linha-div__barra--pos' : 'linha-div__barra--neg') });
      barra.style.width = `max(2px, ${largura}%)`;
      barra.style.background = z.classe === 'aumento' ? 'var(--aumento)' : z.classe === 'reducao' ? 'var(--reducao)' : 'var(--estavel)';
      const valor = el('span', { class: 'linha-div__valor', texto: fmtPct(p) });
      if (p >= 0) valor.style.left = `calc(50% + ${largura}% + 6px)`;
      else valor.style.right = `calc(50% + ${largura}% + 6px)`;
      const nome = el('span', { class: 'linha-div__nome', texto: ind.nome });
      if (z.contagem_baixa) nome.append(el('small', { texto: 'poucos casos' }));
      const linha = el('button', {
        type: 'button', class: 'linha-div', onclick: () => selecionar(ind.id, true),
        'aria-label': `${ind.nome}: ${fmtPct(p)} (${fmt(z.total_anterior)} para ${fmt(z.total_atual)} ${ind.unidade}).`,
      }, nome, el('span', { class: 'linha-div__area' }, el('span', { class: 'linha-div__zero' }), barra, valor));
      linha.addEventListener('pointermove', (e) => mostrarTip(e.clientX, e.clientY, ind.nome, [
        { cor: 'var(--texto-2)', valor: fmt(z.total_anterior), nome: `${rotMesCurto(z.anterior[0])}–${rotMesCurto(z.anterior[1])}` },
        { cor: 'var(--texto)', valor: fmt(z.total_atual), nome: `${rotMesCurto(z.atual[0])}–${rotMesCurto(z.atual[1])}` },
      ], `${z.variacao_absoluta >= 0 ? '+' : '−'}${fmt(Math.abs(z.variacao_absoluta))} ${ind.unidade}` +
        (z.contagem_baixa ? ' · poucos casos: o percentual oscila muito' : '') +
        (z.meses_provisorios ? ` · inclui ${z.meses_provisorios} meses provisórios` : '')));
      linha.addEventListener('pointerleave', esconderTip);
      box.append(el('div', { role: 'listitem' }, linha));
    }
    const bloq = lista.filter((i) => i.doze_meses.estado !== 'comparavel');
    $('bloqueados').textContent = bloq.length
      ? `Sem comparação: ${bloq.map((i) => `${i.nome} (${i.doze_meses.motivo.replace(/\.$/, '')})`).join('; ')}. A série continua disponível no explorador abaixo.`
      : '';
  }

  function renderSeletor() {
    const sel = $('sel-indicador');
    sel.replaceChildren();
    for (const g of D.grupos) {
      const og = el('optgroup', { label: g.nome });
      for (const i of D.indicadores.filter((i) => i.grupo === g.id)) og.append(el('option', { value: i.id, texto: i.nome }));
      sel.append(og);
    }
    sel.value = estado.indicador;
    sel.addEventListener('change', () => selecionar(sel.value, false));
    for (const [grupoId, chave] of [['sel-visao', 'visao'], ['sel-periodo', 'periodo']]) {
      $(grupoId).addEventListener('click', (e) => {
        const b = e.target.closest('button');
        if (!b) return;
        estado[chave] = b.dataset.valor;
        for (const o of $(grupoId).querySelectorAll('button')) o.setAttribute('aria-pressed', String(o === b));
        renderExplorador();
      });
    }
  }

  function selecionar(id, rolar) {
    estado.indicador = id;
    $('sel-indicador').value = id;
    renderExplorador();
    if (rolar) $('explorar').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function fato(rotulo, valor, delta) {
    return el('div', { class: 'fato' },
      el('div', { class: 'fato__rotulo', texto: rotulo }),
      el('div', { class: 'fato__valor', texto: valor }),
      el('div', { class: 'fato__delta', texto: delta }));
  }

  function renderExplorador() {
    const ind = indicador(estado.indicador);
    const grupo = D.grupos.find((g) => g.id === ind.grupo).nome;
    $('exp-titulo').textContent = ind.nome;
    $('exp-subtitulo').textContent = `${grupo} · contagem mensal de ${ind.unidade} na capital · série desde ${rotMes(ind.inicio)}`;

    const um = ind.ultimo_mes, aa = ind.acumulado_ano, z = ind.doze_meses;
    const provUlt = D.fases[D.fases.length - 1] === 2 ? ' (provisório)' : '';
    $('exp-fatos').replaceChildren(
      fato(`Último mês: ${rotMes(um.mes)}${provUlt}`, fmt(um.valor),
        um.estado === 'comparavel' ? `${fmtPct(um.variacao_pct)} vs. ${rotMes(um.mes_anterior)}` : `Sem comparação: ${um.motivo}`),
      fato(aa.recorte ? `No ano: ${rotMesCurto(aa.recorte[0])}–${rotMesCurto(aa.recorte[1])}` : 'No ano', fmt(aa.total_atual),
        aa.estado === 'comparavel' ? `${fmtPct(aa.variacao_pct)} vs. mesmo período de ${aa.recorte_anterior[0].slice(0, 4)}` : `Sem comparação: ${aa.motivo}`),
      fato('Últimos 12 meses', fmt(z.total_atual),
        z.estado === 'comparavel' ? `${fmtPct(z.variacao_pct)} vs. 12 meses anteriores · ${PALAVRA[z.classe]}` : `Sem comparação: ${z.motivo}`));

    let valores, provisorio, nomeSerie;
    if (estado.visao === 'acumulado') {
      ({ valores, provisorio } = soma12(ind));
      nomeSerie = `${ind.unidade} em 12 meses`;
    } else {
      valores = D.series[ind.id];
      provisorio = D.fases.map((f) => f === 2);
      nomeSerie = `${ind.unidade} no mês`;
    }
    let inicio = estado.periodo === 'tudo' ? 0 : Math.max(0, D.meses.length - +estado.periodo);
    const pIni = D.meses.indexOf(ind.inicio);
    if (estado.periodo === 'tudo' && pIni > 0) inicio = Math.max(0, pIni - 1);
    const meses = D.meses.slice(inicio);
    const letras = 'ABCDEFG';
    const marcos = ind.marcos.map((mk, k) => ({ ...mk, letra: letras[k] }));
    graficoLinhas($('grafico-serie'), {
      meses, altura: 320,
      series: [{ nome: nomeSerie, cor: 'var(--serie-1)', valores: valores.slice(inicio), provisorio: provisorio.slice(inicio) }],
      marcos,
      ariaLabel: `${ind.nome}: ${nomeSerie}, de ${rotMes(meses[0])} a ${rotMes(meses[meses.length - 1])}. Use as setas para percorrer os meses.`,
      extraTooltip: (i) => (D.fases[inicio + i] === 2 ? 'Provisório (fase 2): pode ser revisado' : null),
    });
    const ul = $('exp-marcos');
    ul.replaceChildren();
    const temProv = D.fases.includes(2);
    if (temProv) {
      const k = el('span', { class: 'chave-linha chave-linha--tracejada' }); k.style.borderTopColor = 'var(--serie-1)';
      ul.append(el('li', {}, k, 'Trecho tracejado: meses provisórios, sujeitos a revisão pelo ISP.'));
    }
    for (const mk of marcos) {
      ul.append(el('li', {}, el('b', { texto: `${mk.letra} · ${rotMes(mk.mes)}: ` }), mk.descricao));
    }
    if (estado.visao === 'acumulado') ul.append(el('li', { texto: 'Soma de 12 meses: cada ponto soma o mês e os 11 anteriores, o que elimina o efeito das estações. Somas que atravessam uma mudança de definição não são calculadas.' }));
    $('exp-nota').textContent = ind.nota || '';

    // anual
    const anuais = ind.anuais;
    const parcial = anuais.find((a) => !a.completo);
    $('anual-descricao').textContent = (parcial ? `${parcial.ano} é parcial (${parcial.meses} meses) e aparece mais claro. ` : '') +
      (anuais.some((a) => a.mistura_definicoes) ? '* Ano que mistura duas definições do indicador: não compare diretamente com os demais.' : '');
    graficoColunas($('grafico-anual'), anuais.map((a) => ({
      rotulo: String(a.ano), valor: a.total, parcial: !a.completo, mistura: a.mistura_definicoes,
      detalhe: a.completo ? ind.unidade : `${ind.unidade} em ${a.meses} meses`,
      nota: a.mistura_definicoes ? 'Mistura duas definições do indicador' : null,
    })), `${ind.nome}: total por ano`);

    // tabela
    const t = $('tabela-mensal');
    t.replaceChildren();
    const s12 = soma12(ind).valores;
    t.append(el('thead', {}, el('tr', {}, el('th', { texto: 'Mês' }), el('th', { texto: ind.unidade[0].toUpperCase() + ind.unidade.slice(1) }), el('th', { texto: 'Soma de 12 meses' }), el('th', { texto: 'Situação' }))));
    const tb = el('tbody');
    for (let i = D.meses.length - 1; i >= 0; i--) {
      const v = D.series[ind.id][i];
      if (v === null && i < D.meses.indexOf(ind.inicio)) continue;
      tb.append(el('tr', {}, el('td', { texto: rotMes(D.meses[i]) }), el('td', { texto: fmt(v) }), el('td', { texto: fmt(s12[i]) }),
        el('td', { texto: D.fases[i] === 2 ? 'provisório' : 'consolidado' })));
    }
    t.append(tb);
  }

  function renderPrevisao() {
    const P = D.previsao;
    const ind = indicador('roubo_rua');
    const emissao = P.emissoes[P.emissoes.length - 1];
    const finais = P.origens.filter((o) => o.bloco === 'avaliacao_final');
    const mFinal = P.metricas.find((m) => m.periodo === 'reserva_2024_2025' && m.metodo === 'ultimo_valor');
    const mediaObs = finais.reduce((a, o) => a + o.observado, 0) / finais.length;
    $('previsao-lead').textContent =
      'Além de mostrar o passado, o projeto testa se é possível antecipar o volume de roubos de rua com dois meses de antecedência, tempo suficiente para planejar. ' +
      'Foram comparados métodos simples e uma regressão, sempre prevendo apenas com dados disponíveis na época. ' +
      'O vencedor foi o mais simples: a previsão para daqui a dois meses é o último valor publicado. ' +
      `Na avaliação final (2024–2025), ele errou em média ${fmt(mFinal.mae)} registros por mês, cerca de ${nf.format(Math.round((100 * mFinal.mae) / mediaObs))}% do volume mensal, ` +
      `e reduziu o erro em ${nf.format(Math.round(100 * mFinal.ganho_mae_vs_sazonal))}% frente a repetir o mesmo mês do ano anterior.`;

    const box = $('previsao-tiles');
    box.replaceChildren();
    if (emissao) {
      const rot = emissao.rotulo;
      const situacao = rot
        ? `Publicado: ${fmt(rot.valor)}${rot.fase === 2 ? ' (provisório)' : ''} · erro ${fmt(emissao.previsao - rot.valor)}`
        : `Aguardando a publicação de ${rotMes(emissao.mes_alvo)} pelo ISP`;
      box.append(el('div', { class: 'tile tile--estatico' },
        el('span', { class: 'tile__rotulo', texto: `Previsão oficial para ${rotMes(emissao.mes_alvo)}` }),
        el('span', { class: 'tile__valor', texto: fmt(emissao.previsao) }),
        el('span', { class: 'tile__contexto', texto: `registros, emitida em ${fmtData(emissao.emitida_em)} com dados até ${rotMes(emissao.origem)}` }),
        el('span', { class: 'tile__delta tile__delta--bloqueada', texto: situacao })));
    }
    const u = D.meses.length - 1;
    const um = ind.ultimo_mes;
    box.append(el('div', { class: 'tile tile--estatico' },
      el('span', { class: 'tile__rotulo', texto: `Último mês publicado: ${rotMes(D.meses[u])}` }),
      el('span', { class: 'tile__valor', texto: fmt(D.series.roubo_rua[u]) }),
      el('span', { class: 'tile__contexto', texto: D.fases[u] === 2 ? 'registros, ainda provisório (fase 2)' : 'registros' }),
      el('span', { class: 'tile__delta tile__delta--bloqueada', texto: um.estado === 'comparavel' ? `${fmtPct(um.variacao_pct)} vs. ${rotMes(um.mes_anterior)}` : '' })));
    const pe = P.proxima_emissao;
    box.append(el('div', { class: 'tile tile--estatico' },
      el('span', { class: 'tile__rotulo', texto: 'Próxima previsão oficial' }),
      el('span', { class: 'tile__valor', texto: rotMes(pe.mes_alvo) }),
      el('span', { class: 'tile__contexto', texto: `se os dados de ${rotMes(pe.origem)} forem publicados ainda em ${rotMes(pe.competencia)}` }),
      el('span', { class: 'tile__delta tile__delta--bloqueada', texto: 'Sem dado a tempo, a previsão é cancelada, sem trocar o mês-alvo.' })));

    // situação atual
    const ini = Math.max(0, D.meses.length - 22);
    const alvoFinal = emissao && emissao.mes_alvo > D.meses[u] ? emissao.mes_alvo : D.meses[u];
    const meses = D.meses.slice(ini);
    while (meses[meses.length - 1] < alvoFinal) meses.push(deslocar(meses[meses.length - 1], 1));
    const obs = meses.map((mm) => { const i = D.meses.indexOf(mm); return i < 0 ? null : D.series.roubo_rua[i]; });
    const prov = meses.map((mm) => { const i = D.meses.indexOf(mm); return i >= 0 && D.fases[i] === 2; });
    const prev = meses.map((mm) => (emissao && mm === emissao.mes_alvo ? emissao.previsao : null));
    const legA = $('legenda-atual');
    legA.replaceChildren();
    for (const [cor, txt, tr] of [['var(--serie-1)', 'Registrado', false], ['var(--serie-1)', 'Registrado, provisório', true], ['var(--serie-2)', 'Previsão oficial', false]]) {
      const k = el('span', { class: 'chave-linha' + (tr ? ' chave-linha--tracejada' : '') }); k.style.borderTopColor = cor;
      legA.append(el('span', {}, k, txt));
    }
    graficoLinhas($('grafico-atual'), {
      meses, altura: 280,
      series: [
        { nome: 'registrado', cor: 'var(--serie-1)', valores: obs, provisorio: prov },
        { nome: 'previsão oficial', cor: 'var(--serie-2)', valores: prev, sufixo: 'previsto' },
      ],
      rotuloSeries: [1],
      ariaLabel: 'Roubo de rua mensal recente e previsão oficial emitida.',
      extraTooltip: (i) => (prov[i] ? 'Provisório (fase 2)' : null),
    });

    // histórico
    const hm = P.origens.map((o) => o.mes_alvo);
    const todos = [];
    for (let mm = hm[0]; mm <= hm[hm.length - 1]; mm = deslocar(mm, 1)) todos.push(mm);
    const porMes = Object.fromEntries(P.origens.map((o) => [o.mes_alvo, o]));
    const legH = $('legenda-historico');
    legH.replaceChildren();
    for (const [cor, txt] of [['var(--serie-1)', 'Registrado'], ['var(--serie-2)', 'Previsto 2 meses antes (último valor)']]) {
      const k = el('span', { class: 'chave-linha' }); k.style.borderTopColor = cor;
      legH.append(el('span', {}, k, txt));
    }
    const dev = P.origens.filter((o) => o.bloco === 'desenvolvimento');
    graficoLinhas($('grafico-historico'), {
      meses: todos, altura: 300,
      series: [
        { nome: 'registrado', cor: 'var(--serie-1)', valores: todos.map((mm) => (porMes[mm] ? porMes[mm].observado : null)) },
        { nome: 'previsto', cor: 'var(--serie-2)', valores: todos.map((mm) => (porMes[mm] ? porMes[mm].ultimo_valor : null)) },
      ],
      faixas: [
        { de: dev[0].mes_alvo, ate: dev[dev.length - 1].mes_alvo, rotulo: 'Desenvolvimento', preencher: false },
        { de: finais[0].mes_alvo, ate: finais[finais.length - 1].mes_alvo, rotulo: 'Avaliação final' },
      ],
      ariaLabel: 'Roubo de rua registrado e previsto dois meses antes, 2018 a 2025.',
      extraTooltip: (i) => {
        const o = porMes[todos[i]];
        return o ? `Erro: ${o.ultimo_valor - o.observado >= 0 ? '+' : '−'}${fmt(Math.abs(o.ultimo_valor - o.observado))} · previsão feita com ${rotMes(o.origem)}` : null;
      },
    });

    const NOMES_P = { desenvolvimento: 'Desenvolvimento (2018–2023)', reserva_2024_2025: 'Avaliação final (2024–2025)', 2024: '  2024', 2025: '  2025' };
    const NOMES_M = { ultimo_valor: 'Último valor (escolhido)', sazonal_ingenuo: 'Mesmo mês do ano anterior (referência)' };
    const t = $('tabela-metricas');
    t.replaceChildren();
    t.append(el('thead', {}, el('tr', {}, ...['Período', 'Método', 'Previsões', 'Erro médio', 'RMSE', 'Viés', 'MASE'].map((h) => el('th', { texto: h })))));
    const tb = el('tbody');
    for (const mt of P.metricas) {
      tb.append(el('tr', {},
        el('td', { texto: NOMES_P[mt.periodo] || mt.periodo }), el('td', { texto: NOMES_M[mt.metodo] || mt.metodo }),
        el('td', { texto: String(mt.n_origens) }), el('td', { texto: fmt(mt.mae) }), el('td', { texto: fmt(mt.rmse) }),
        el('td', { texto: (mt.vies >= 0 ? '+' : '−') + fmt(Math.abs(mt.vies)) }),
        el('td', { texto: mt.mase.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) })));
    }
    t.append(tb);
  }

  function renderGraficos() {
    renderExplorador();
    renderPrevisao();
  }

  function configurarTema() {
    $('botao-tema').addEventListener('click', () => {
      const raiz = document.documentElement;
      const escuroAtual = raiz.dataset.theme ? raiz.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
      const novo = escuroAtual ? 'light' : 'dark';
      raiz.setAttribute('data-theme', novo);
      try { localStorage.setItem('painel-tema', novo); } catch (e) { /* armazenamento indisponível */ }
    });
  }

  async function iniciar() {
    configurarTema();
    try {
      const resp = await fetch('dados/painel.json', { cache: 'no-cache' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      D = await resp.json();
    } catch (e) {
      $('subtitulo').textContent = 'Não foi possível carregar os dados do painel. Se abriu o arquivo direto do disco, sirva a pasta por HTTP (veja o README).';
      return;
    }
    renderCabecalho();
    renderResumo();
    renderFiltroGrupos();
    renderDivergente();
    renderSeletor();
    renderGraficos();
    let largura = window.innerWidth, espera;
    window.addEventListener('resize', () => {
      clearTimeout(espera);
      espera = setTimeout(() => { if (window.innerWidth !== largura) { largura = window.innerWidth; renderGraficos(); } }, 150);
    });
  }

  iniciar();
})();
