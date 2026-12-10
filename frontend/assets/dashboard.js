/* ==========================================================================
   SharesIQ · Central de Dashboards Cruzados & Simulador Histórico (2016–2026)
   Consome /api/dw/resumo, /api/dw/bi/central e /api/dw/bi/simulador
   ========================================================================== */
(() => {
  'use strict';

  const API_BASE = window.location.protocol === 'file:' ? 'http://127.0.0.1:8000' : '';

  const estado = {
    abaAtiva: 'central',
    granularidade: 'mensal',
    ano: 2025,
    setor: '',
    ticker: 'WEGE3',
    filtrosPopulados: false,
    simuladorCarregado: false,
    catalogoSimPopulado: false,
  };

  // Utilitários de formatação PT-BR
  const nfInt = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
  const nfDec = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[c]);

  const num = (v) => (v == null || v === '' ? null : Number(v));

  function fmtInt(v) {
    const n = num(v);
    return n == null || Number.isNaN(n) ? '--' : nfInt.format(n);
  }

  function fmtMoneyCompact(v) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    const abs = Math.abs(n);
    const sinal = n < 0 ? '−' : '';
    if (abs >= 1e12) return `${sinal}R$ ${nfDec.format(abs / 1e12)} tri`;
    if (abs >= 1e9) return `${sinal}R$ ${nfDec.format(abs / 1e9)} bi`;
    if (abs >= 1e6) return `${sinal}R$ ${nfDec.format(abs / 1e6)} mi`;
    return `${sinal}R$ ${nfDec.format(abs)}`;
  }

  function fmtBRL(v, signed = false) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    const sinal = signed ? (n > 0 ? '+' : n < 0 ? '−' : '') : (n < 0 ? '−' : '');
    return `${sinal}R$ ${nfDec.format(Math.abs(n))}`;
  }

  function fmtUSD(v) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    const sinal = n < 0 ? '−' : '';
    return `${sinal}US$ ${nfDec.format(Math.abs(n))}`;
  }

  function fmtCountCompact(v) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    if (Math.abs(n) >= 1e9) return `${nfDec.format(n / 1e9)} bi`;
    if (Math.abs(n) >= 1e6) return `${nfDec.format(n / 1e6)} mi`;
    return nfInt.format(n);
  }

  function fmtPrice(v) {
    const n = num(v);
    return n == null || Number.isNaN(n) ? '--' : `R$ ${nfDec.format(n)}`;
  }

  function fmtPct(v, signed = false) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    const sinal = signed ? (n > 0 ? '+' : n < 0 ? '−' : '') : (n < 0 ? '−' : '');
    return `${sinal}${nfDec.format(Math.abs(n))}%`;
  }

  function fmtPP(v) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    const sinal = n > 0 ? '+' : n < 0 ? '−' : '';
    return `${sinal}${nfDec.format(Math.abs(n))} p.p.`;
  }

  function fmtMult(v) {
    const n = num(v);
    if (n == null || Number.isNaN(n)) return '--';
    const sinal = n < 0 ? '−' : '';
    return `${sinal}${nfDec.format(Math.abs(n))}x`;
  }

  function fmtDataBR(iso) {
    if (!iso) return '--';
    const p = String(iso).slice(0, 10).split('-');
    return p.length === 3 ? `${p[2]}/${p[1]}/${p[0]}` : iso;
  }

  function clsSign(v) {
    const n = num(v);
    if (n == null || Number.isNaN(n) || n === 0) return 'val-neu';
    return n > 0 ? 'val-pos' : 'val-neg';
  }

  function setText(id, txt) {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  }

  function mostrarAlerta(msg) {
    const box = document.getElementById('dash-alert');
    if (!box) return;
    if (!msg) {
      box.hidden = true;
      box.textContent = '';
      return;
    }
    box.hidden = false;
    box.textContent = msg;
  }

  async function apiGet(rota) {
    const resp = await fetch(`${API_BASE}${rota}`);
    const json = await resp.json();
    if (!resp.ok) {
      throw new Error(json.erro || json.detalhe_tecnico || `HTTP ${resp.status}`);
    }
    return json;
  }

  function vazioChart(elId, msg = 'Sem dados suficientes para este recorte.') {
    const el = document.getElementById(elId);
    if (el) {
      el.innerHTML = `<p style="padding:28px 12px;color:#3D362B;font-size:14px">${esc(msg)}</p>`;
    }
  }

  // ------------------------------------------------------------------------
  // 0. TROCA DE ABAS PRINCIPAIS (CENTRAL vs SIMULADOR)
  // ------------------------------------------------------------------------
  function ativarAba(nome) {
    const alvo = nome === 'simulador' ? 'simulador' : 'central';
    estado.abaAtiva = alvo;

    document.getElementById('tab-btn-central')?.setAttribute('aria-selected', String(alvo === 'central'));
    document.getElementById('tab-btn-simulador')?.setAttribute('aria-selected', String(alvo === 'simulador'));

    const vCentral = document.getElementById('view-central');
    const vSim = document.getElementById('view-simulador');
    const jumps = document.getElementById('central-jump-links');
    if (vCentral) vCentral.hidden = alvo !== 'central';
    if (vSim) vSim.hidden = alvo !== 'simulador';
    if (jumps) jumps.hidden = alvo !== 'central';

    if (alvo === 'simulador') {
      setText('main-page-title', 'Simulador Histórico de Investimentos (2016–2026)');
      setText(
        'main-page-subtitle',
        'Simule aportes em qualquer ação brasileira da B3 entre duas datas exatas com desconto de taxas B3, IR (15%), inflação IPCA, Selic líquida, Dólar PTAX e fundamentos CVM.'
      );
      if (!estado.simuladorCarregado) {
        rodarSimulador();
      }
    } else {
      setText('main-page-title', 'Central de Dashboards Cruzados');
      setText(
        'main-page-subtitle',
        'Cinco painéis interconectados sobre o Esquema Estrela (schema dw) com alternância de granularidade Ano a Ano (2016–2026) e Mês a Mês (Jan–Dez), comparativo setorial, estrutura de capital e drill-down por companhia.'
      );
    }
    mostrarAlerta('');
  }

  // ------------------------------------------------------------------------
  // 1. STATUS GLOBAL DO DW
  // ------------------------------------------------------------------------
  async function carregarResumoDW() {
    try {
      const res = await apiGet('/api/dw/resumo');
      const d = res.dados || {};
      setText('st-mercado', fmtInt(d.total_fatos_mercado));
      setText('st-fundamentos', fmtInt(d.total_fatos_fundamentos));
      setText('st-macro', fmtInt(d.total_fatos_macro));
    } catch {
      // erro principal tratado na carga da central
    }
  }

  // ------------------------------------------------------------------------
  // 2. PREENCHIMENTO DOS FILTROS GLOBAIS (ABA CENTRAL)
  // ------------------------------------------------------------------------
  function popularFiltrosDisponiveis(disp) {
    if (!disp) return;

    const selSetor = document.getElementById('global-setor');
    const selAno = document.getElementById('global-ano');
    const dlTickers = document.getElementById('lista-tickers');

    if (!estado.filtrosPopulados) {
      if (Array.isArray(disp.anos) && disp.anos.length) {
        const optsAno = disp.anos
          .map((a) => `<option value="${a}" ${Number(a) === Number(estado.ano) ? 'selected' : ''}>${a}</option>`)
          .join('');
        if (selAno) selAno.innerHTML = optsAno;
        document.querySelectorAll('.sync-ano-select').forEach((el) => {
          el.innerHTML = optsAno;
        });
      }
      if (selSetor && Array.isArray(disp.setores)) {
        selSetor.innerHTML = '<option value="">Todos os setores</option>' + disp.setores
          .map((s) => `<option value="${esc(s)}">${esc(s)}</option>`)
          .join('');
      }
      estado.filtrosPopulados = true;
    }

    if (dlTickers && Array.isArray(disp.tickers_destaque)) {
      dlTickers.innerHTML = disp.tickers_destaque
        .map((t) => `<option value="${esc(t.ticker)}">${esc(t.empresa)} · ${esc(t.setor)}</option>`)
        .join('');
    }

    if (selAno) selAno.value = String(estado.ano);
    document.querySelectorAll('.sync-ano-select').forEach((el) => {
      el.value = String(estado.ano);
    });
    if (selSetor) selSetor.value = estado.setor;
    const inpTk = document.getElementById('global-ticker');
    if (inpTk) inpTk.value = estado.ticker;

    document.getElementById('btn-gran-mensal')?.setAttribute('aria-pressed', String(estado.granularidade === 'mensal'));
    document.getElementById('btn-gran-anual')?.setAttribute('aria-pressed', String(estado.granularidade === 'anual'));
  }

  // ------------------------------------------------------------------------
  // 3. RENDERIZAÇÃO DOS 5 DASHBOARDS DA CENTRAL
  // ------------------------------------------------------------------------
  function renderResumoGlobal(d) {
    const rg = d.resumo_global || {};
    const fa = d.filtros_aplicados || {};

    const granTxt = fa.granularidade === 'anual' ? 'Ano a Ano (2016–2026)' : `Mês a Mês (Jan–Dez/${fa.ano})`;
    const setorTxt = fa.setor || 'Todos os setores';
    setText(
      'dash-context-strip',
      `Recorte ativo · Granularidade: ${granTxt} · Ano: ${fa.ano} · Setor: ${setorTxt} · Raio-X: ${fa.ticker}`
    );

    setText('g-kpi-volume', fmtMoneyCompact(rg.volume_total));
    setText('g-kpi-ativos', `${fmtInt(rg.ativos_filtrados)} ativos · ${fmtInt(rg.empresas_3_bases)} empresas 3 bases`);
    setText('g-kpi-negocios', `${fmtCountCompact(rg.negocios_total)} neg.`);
    setText('g-kpi-titulos', `${fmtCountCompact(rg.titulos_total)} títulos negociados`);

    const elRet = document.getElementById('g-kpi-retorno');
    if (elRet) {
      elRet.textContent = fmtPct(rg.retorno_medio_pct, true);
      elRet.className = `dash-kpi-val fig ${clsSign(rg.retorno_medio_pct)}`;
    }
    setText('g-kpi-retorno-sub', `Média simples das ações em ${fa.ano}`);
    setText('g-kpi-roe-roic', `${fmtPct(rg.roe_medio_pct)} / ${fmtPct(rg.roic_medio_pct)}`);

    const elSpr = document.getElementById('g-kpi-spread');
    if (elSpr) {
      elSpr.textContent = fmtPP(rg.spread_medio_pp);
      elSpr.className = `dash-kpi-val fig ${clsSign(rg.spread_medio_pp)}`;
    }
    setText('g-kpi-selic-sub', `Selic média ${fa.ano}: ${fmtPct(rg.selic_media_pct)} · Dólar: ${fmtPrice(rg.dolar_medio)}`);
  }

  function renderDashboard1(d1, ano) {
    const granLabel = d1.granularidade === 'anual' ? 'Ano a Ano (2016–2026)' : `Mês a Mês (${ano})`;
    setText('d1-gran-pill', `Granularidade: ${granLabel}`);
    setText('d1-chart-vol-title', `Volume Financeiro B3 · ${granLabel} (R$ bilhões)`);
    setText('d1-chart-ret-title', `Retorno Médio das Ações B3 · ${granLabel} (%)`);

    const serie = d1.serie_temporal || [];
    if (serie.length && window.Charts) {
      const labels = serie.map((s) => s.periodo);
      const vols = serie.map((s) => num(s.volume_bi) || 0);
      const hiIdx = d1.granularidade === 'anual'
        ? serie.findIndex((s) => Number(s.ano) === Number(ano))
        : vols.indexOf(Math.max(...vols));

      window.Charts.bars(document.getElementById('chart-d1-volume'), {
        labels,
        values: vols,
        highlight: hiIdx >= 0 ? hiIdx : null,
        colour: '#000000',
        mutedColour: '#99775C',
        format: (v) => `R$ ${nfDec.format(v)} bi`,
        tickFormat: (v) => `${nfInt.format(v)} bi`,
        height: 235,
      });

      const rets = serie.map((s) => num(s.retorno_medio_pct) || 0);
      window.Charts.diverging(document.getElementById('chart-d1-retorno'), {
        labels,
        values: rets,
        above: 'Alta média (%)',
        below: 'Queda média (%)',
        format: (v) => `${nfDec.format(v)}%`,
        tickFormat: (v) => `${nfInt.format(v)}%`,
        legend: '#leg-d1-retorno',
        height: 235,
      });
    } else {
      vazioChart('chart-d1-volume');
      vazioChart('chart-d1-retorno');
    }

    const tbody = document.getElementById('tbody-d1-ativos');
    if (!tbody) return;
    const rows = d1.top_ativos || [];
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="10">Nenhum ativo encontrado para os filtros aplicados.</td></tr>';
      return;
    }
    tbody.innerHTML = rows.map((r) => `
      <tr class="${r.ticker === estado.ticker ? 'is-active-row' : ''}">
        <td><button type="button" class="dash-link-btn" data-select-ticker="${esc(r.ticker)}">${esc(r.ticker)}</button></td>
        <td>${esc(r.empresa)}</td>
        <td>${esc(r.setor)}</td>
        <td class="num">${fmtPrice(r.preco_inicial)}</td>
        <td class="num">${fmtPrice(r.preco_final)}</td>
        <td class="num">${fmtPrice(r.preco_medio)}</td>
        <td class="num ${clsSign(r.retorno_pct)}">${fmtPct(r.retorno_pct, true)}</td>
        <td class="num">${fmtMoneyCompact(r.volume)}</td>
        <td class="num">${fmtPct(r.roe_pct)}</td>
        <td class="num ${clsSign(r.spread_roic_selic_pp)}">${fmtPP(r.spread_roic_selic_pp)}</td>
      </tr>
    `).join('');
  }

  function renderDashboard2(d2, ano) {
    const granLabel = d2.granularidade === 'anual' ? 'Ano a Ano (2016–2026)' : `Mês a Mês (${ano})`;
    setText('d2-gran-pill', `Granularidade: ${granLabel}`);
    setText('d2-chart-ciclo-title', `Retorno B3 (%) vs. Meta Selic (%) e IPCA (%) · ${granLabel}`);
    setText('d2-chart-cambio-title', `Dólar PTAX (R$) & Inadimplência (%) · ${granLabel}`);

    const km = d2.kpis_macro || {};
    setText('d2-kpi-selic', fmtPct(km.selic_atual));
    setText('d2-kpi-ipca', fmtPct(km.ipca_mensal));
    setText('d2-kpi-ipca-ano', `Acumulado ${ano}: ${fmtPct(km.ipca_acumulado_ano)}`);
    setText('d2-kpi-dolar', fmtPrice(km.dolar_ptax));
    setText('d2-kpi-ibc', km.ibc_br != null ? nfDec.format(num(km.ibc_br)) : '--');
    setText('d2-kpi-credito', km.saldo_credito_mi != null ? `R$ ${nfDec.format(num(km.saldo_credito_mi) / 1e6)} tri` : '--');
    setText('d2-kpi-inad', fmtPct(km.inadimplencia_pct));

    const serie = d2.serie_cruzada || [];
    if (serie.length && window.Charts) {
      const labels = serie.map((s) => s.periodo);

      window.Charts.line(document.getElementById('chart-d2-ciclo'), {
        labels,
        series: [
          { name: 'Retorno B3 (%)', values: serie.map((s) => num(s.retorno_b3_pct)), colour: '#00D6B5' },
          { name: 'Meta Selic (% a.a.)', values: serie.map((s) => num(s.selic_pct)), colour: '#000000' },
          { name: d2.granularidade === 'anual' ? 'IPCA Acum. (%)' : 'IPCA Mensal (%)', values: serie.map((s) => num(s.ipca_pct)), colour: '#FF765E' },
        ],
        format: (v) => `${nfDec.format(v)}%`,
        tickFormat: (v) => `${nfInt.format(v)}%`,
        legend: '#leg-d2-ciclo',
        height: 245,
      });

      window.Charts.line(document.getElementById('chart-d2-cambio'), {
        labels,
        series: [
          { name: 'Dólar PTAX (R$)', values: serie.map((s) => num(s.dolar_ptax)), colour: '#99775C' },
          { name: 'Inadimplência (%)', values: serie.map((s) => num(s.inadimplencia_pct)), colour: '#FF765E' },
        ],
        format: (v) => nfDec.format(v),
        tickFormat: (v) => nfDec.format(v),
        legend: '#leg-d2-cambio',
        height: 245,
      });
    } else {
      vazioChart('chart-d2-ciclo');
      vazioChart('chart-d2-cambio');
    }
  }

  function renderDashboard3(d3, selicRef) {
    const setores = d3.ranking_setores || [];
    const selicAlvo = num(selicRef) || 12.0;

    if (setores.length && window.Charts) {
      const comRoic = setores
        .filter((s) => num(s.roic_medio_pct) != null && num(s.roic_medio_pct) > 0)
        .slice(0, 8);
      if (comRoic.length) {
        window.Charts.bullet(
          document.getElementById('chart-d3-bullet'),
          comRoic.map((s) => ({
            label: s.setor.length > 26 ? `${s.setor.slice(0, 25)}…` : s.setor,
            value: num(s.roic_medio_pct) / 100,
            target: selicAlvo / 100,
            tolerance: 0.01,
          })),
          {
            format: (v) => `${nfDec.format(v * 100)}%`,
          }
        );
      } else {
        vazioChart('chart-d3-bullet', 'ROIC setorial indisponível para este recorte.');
      }

      window.Charts.barList(
        document.getElementById('chart-d3-volume'),
        setores.slice(0, 8).map((s) => ({
          label: s.setor,
          value: num(s.volume_b3_bi) || 0,
        })),
        {
          format: (v) => `R$ ${nfDec.format(v)} bi`,
          colour: '#FFD2A6',
        }
      );
    } else {
      vazioChart('chart-d3-bullet');
      vazioChart('chart-d3-volume');
    }

    const tbSet = document.getElementById('tbody-d3-setores');
    if (tbSet) {
      tbSet.innerHTML = setores.length
        ? setores.map((s) => `
          <tr class="${estado.setor && s.setor.toUpperCase() === estado.setor.toUpperCase() ? 'is-active-row' : ''}">
            <td><button type="button" class="dash-text-btn" data-select-setor="${esc(s.setor)}">${esc(s.setor)}</button></td>
            <td class="num">${fmtInt(s.qtd_empresas)}</td>
            <td class="num">R$ ${nfDec.format(num(s.volume_b3_bi) || 0)}</td>
            <td class="num ${clsSign(s.retorno_medio_pct)}">${fmtPct(s.retorno_medio_pct, true)}</td>
            <td class="num">R$ ${nfDec.format(num(s.receita_cvm_bi) || 0)}</td>
            <td class="num">R$ ${nfDec.format(num(s.lucro_cvm_bi) || 0)}</td>
            <td class="num">${fmtPct(s.roe_medio_pct)}</td>
            <td class="num">${fmtPct(s.roic_medio_pct)}</td>
            <td class="num">${fmtPct(s.margem_ebit_media_pct)}</td>
            <td class="num">${fmtPct(s.margem_liquida_media_pct)}</td>
            <td class="num ${clsSign(s.spread_roic_selic_pp)}">${fmtPP(s.spread_roic_selic_pp)}</td>
          </tr>
        `).join('')
        : '<tr><td colspan="11">Sem dados setoriais para o recorte atual.</td></tr>';
    }

    const tbEmp = document.getElementById('tbody-d3-empresas');
    if (tbEmp) {
      const emps = d3.top_criacao_valor || [];
      tbEmp.innerHTML = emps.length
        ? emps.map((e) => `
          <tr class="${e.ticker === estado.ticker ? 'is-active-row' : ''}">
            <td><button type="button" class="dash-link-btn" data-select-ticker="${esc(e.ticker)}">${esc(e.ticker)}</button></td>
            <td>${esc(e.empresa)}</td>
            <td>${esc(e.setor)}</td>
            <td class="num">${esc(e.ano_fundamento || '--')}</td>
            <td class="num ${clsSign(e.retorno_pct)}">${fmtPct(e.retorno_pct, true)}</td>
            <td class="num">${fmtMoneyCompact(e.receita_liquida)}</td>
            <td class="num">${fmtMoneyCompact(e.ebitda)}</td>
            <td class="num">${fmtMoneyCompact(e.lucro_liquido)}</td>
            <td class="num">${fmtPct(e.roe_pct)}</td>
            <td class="num">${fmtPct(e.roic_pct)}</td>
            <td class="num ${clsSign(e.spread_roic_selic_pp)}">${fmtPP(e.spread_roic_selic_pp)}</td>
          </tr>
        `).join('')
        : '<tr><td colspan="11">Nenhuma empresa com balanço CVM disponível para os filtros atuais.</td></tr>';
    }
  }

  function renderDashboard4(d4) {
    const kf = d4.kpis_fundamentos || {};
    setText('d4-kpi-receita', fmtMoneyCompact(kf.receita_total));
    setText('d4-kpi-emp', `${fmtInt(kf.empresas_dfp)} companhias DFP`);
    setText('d4-kpi-ebitda', fmtMoneyCompact(kf.ebitda_total));
    setText('d4-kpi-lucro', fmtMoneyCompact(kf.lucro_total));
    setText('d4-kpi-divida', fmtMoneyCompact(kf.divida_liq_total));
    setText('d4-kpi-margens', `${fmtPct(kf.margem_ebit_media_pct)} / ${fmtPct(kf.margem_liquida_media_pct)}`);
    setText('d4-kpi-alav', fmtMult(kf.alavancagem_media_x));

    const evol = d4.evolucao_anual || [];
    if (evol.length && window.Charts) {
      const labels = evol.map((e) => String(e.ano));
      window.Charts.line(document.getElementById('chart-d4-dre'), {
        labels,
        series: [
          { name: 'Receita Líq. (R$ bi)', values: evol.map((e) => num(e.receita_bi)), colour: '#000000' },
          { name: 'EBITDA (R$ bi)', values: evol.map((e) => num(e.ebitda_bi)), colour: '#99775C' },
          { name: 'Lucro Líq. (R$ bi)', values: evol.map((e) => num(e.lucro_bi)), colour: '#00D6B5' },
        ],
        format: (v) => `R$ ${nfDec.format(v)} bi`,
        tickFormat: (v) => `${nfInt.format(v)} bi`,
        legend: '#leg-d4-dre',
        height: 240,
      });

      window.Charts.line(document.getElementById('chart-d4-margens'), {
        labels,
        series: [
          { name: 'Margem EBIT Média (%)', values: evol.map((e) => num(e.margem_ebit_pct)), colour: '#000000' },
          { name: 'Margem Líquida Média (%)', values: evol.map((e) => num(e.margem_liquida_pct)), colour: '#FF765E' },
        ],
        format: (v) => `${nfDec.format(v)}%`,
        tickFormat: (v) => `${nfInt.format(v)}%`,
        legend: '#leg-d4-margens',
        height: 240,
      });
    } else {
      vazioChart('chart-d4-dre');
      vazioChart('chart-d4-margens');
    }

    const tb = document.getElementById('tbody-d4-eficiencia');
    if (tb) {
      const rows = d4.top_eficiencia || [];
      tb.innerHTML = rows.length
        ? rows.map((r) => `
          <tr class="${r.ticker === estado.ticker ? 'is-active-row' : ''}">
            <td><button type="button" class="dash-link-btn" data-select-ticker="${esc(r.ticker)}">${esc(r.ticker)}</button></td>
            <td>${esc(r.empresa)}</td>
            <td>${esc(r.setor)}</td>
            <td class="num">${esc(r.ano_fundamento || '--')}</td>
            <td class="num">${fmtMoneyCompact(r.receita_liquida)}</td>
            <td class="num">${fmtMoneyCompact(r.ebit)}</td>
            <td class="num">${fmtMoneyCompact(r.ebitda)}</td>
            <td class="num ${clsSign(r.lucro_liquido)}">${fmtMoneyCompact(r.lucro_liquido)}</td>
            <td class="num">${fmtMoneyCompact(r.divida_liquida)}</td>
            <td class="num">${fmtMult(r.divida_liq_ebitda)}</td>
            <td class="num">${fmtPct(r.margem_ebit_pct)}</td>
            <td class="num">${fmtPct(r.margem_liquida_pct)}</td>
            <td class="num">${fmtPct(r.roe_pct)}</td>
          </tr>
        `).join('')
        : '<tr><td colspan="13">Sem demonstrações contábeis disponíveis para o recorte atual.</td></tr>';
    }
  }

  function renderDashboard5(d5, gran, ano) {
    const p = d5.perfil;
    const granLabel = gran === 'anual' ? 'Ano a Ano (2016–2026)' : `Mês a Mês (${ano})`;
    setText('d5-gran-pill', gran === 'anual' ? 'Anual (16–26)' : `Mensal (${ano})`);

    document.querySelectorAll('#d5-quick-tickers .dash-chip').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.ticker === (p ? p.ticker : estado.ticker));
    });

    if (!p) {
      setText('d5-titulo', `Raio-X Individual: ${estado.ticker} (não encontrado)`);
      vazioChart('chart-d5-preco');
      vazioChart('chart-d5-ret');
      return;
    }

    setText('d5-titulo', `Raio-X Individual: ${p.ticker} · ${p.empresa}`);
    setText(
      'd5-subtitulo',
      `CNPJ ${p.cnpj || '--'} · Setor: ${p.setor} · Referência de mercado: ${p.ano_referencia}`
    );

    setText('d5-kpi-preco', fmtPrice(p.preco_final));
    setText('d5-kpi-pmedio', `Preço médio: ${fmtPrice(p.preco_medio)}`);
    const elRet = document.getElementById('d5-kpi-retorno');
    if (elRet) {
      elRet.textContent = fmtPct(p.retorno_ano_pct, true);
      elRet.className = `dash-kpi-val fig ${clsSign(p.retorno_ano_pct)}`;
    }
    setText('d5-kpi-volume', `Volume: ${fmtMoneyCompact(p.volume_ano)}`);
    setText('d5-kpi-receita', fmtMoneyCompact(p.receita_liquida));
    setText('d5-kpi-dfp', `Balanço DFP ref.: ${p.ano_fundamento || '--'}`);
    setText('d5-kpi-lucro', fmtMoneyCompact(p.lucro_liquido));
    setText('d5-kpi-margem', `Margem líquida: ${fmtPct(p.margem_liquida_pct)}`);
    setText('d5-kpi-roeroic', `${fmtPct(p.roe_pct)} / ${fmtPct(p.roic_pct)}`);

    const elSpr = document.getElementById('d5-kpi-spread');
    if (elSpr) {
      elSpr.textContent = fmtPP(p.spread_roic_selic_pp);
      elSpr.className = `dash-kpi-val fig ${clsSign(p.spread_roic_selic_pp)}`;
    }
    setText('d5-kpi-alav', `Dív./EBITDA: ${fmtMult(p.divida_liq_ebitda)}`);

    setText('d5-chart-preco-title', `Evolução de Preço ${p.ticker} · ${granLabel} (R$)`);
    setText('d5-chart-ret-title', `Retorno ${p.ticker} (%) vs. Meta Selic (%) · ${granLabel}`);

    const serie = d5.serie_preco_macro || [];
    if (serie.length && window.Charts) {
      const labels = serie.map((s) => s.periodo);
      window.Charts.line(document.getElementById('chart-d5-preco'), {
        labels,
        series: [
          { name: 'Fechamento (R$)', values: serie.map((s) => num(s.fechamento)), colour: '#000000' },
          { name: 'Preço Médio (R$)', values: serie.map((s) => num(s.preco_medio)), colour: '#99775C' },
        ],
        format: (v) => `R$ ${nfDec.format(v)}`,
        tickFormat: (v) => `R$ ${nfInt.format(v)}`,
        legend: '#leg-d5-preco',
        height: 235,
      });

      window.Charts.line(document.getElementById('chart-d5-ret'), {
        labels,
        series: [
          { name: `Retorno ${p.ticker} (%)`, values: serie.map((s) => num(s.retorno_pct)), colour: '#00D6B5' },
          { name: 'Meta Selic (% a.a.)', values: serie.map((s) => num(s.selic_pct)), colour: '#FF765E' },
        ],
        format: (v) => `${nfDec.format(v)}%`,
        tickFormat: (v) => `${nfInt.format(v)}%`,
        legend: '#leg-d5-ret',
        height: 235,
      });
    } else {
      vazioChart('chart-d5-preco', `Sem pregões de ${p.ticker} no período selecionado.`);
      vazioChart('chart-d5-ret', `Sem retorno calculado para ${p.ticker} no período.`);
    }

    const tbFund = document.getElementById('tbody-d5-fundamentos');
    if (tbFund) {
      const hist = d5.historico_fundamentos || [];
      tbFund.innerHTML = hist.length
        ? hist.map((f) => `
          <tr>
            <td><strong>${esc(f.ano)}</strong></td>
            <td class="num">${fmtMoneyCompact(f.receita_liquida)}</td>
            <td class="num">${fmtMoneyCompact(f.ebit)}</td>
            <td class="num">${fmtMoneyCompact(f.ebitda)}</td>
            <td class="num ${clsSign(f.lucro_liquido)}">${fmtMoneyCompact(f.lucro_liquido)}</td>
            <td class="num">${fmtMoneyCompact(f.divida_liquida)}</td>
            <td class="num">${fmtMoneyCompact(f.patrimonio_liquido)}</td>
            <td class="num">${fmtPct(f.roe_pct)}</td>
            <td class="num">${fmtPct(f.roic_pct)}</td>
            <td class="num">${fmtPct(f.margem_ebit_pct)}</td>
            <td class="num">${fmtPct(f.margem_liquida_pct)}</td>
            <td class="num ${clsSign(f.spread_roic_selic_pp)}">${fmtPP(f.spread_roic_selic_pp)}</td>
          </tr>
        `).join('')
        : '<tr><td colspan="12">Sem histórico contábil CVM DFP cadastrado para esta companhia.</td></tr>';
    }
  }

  // ------------------------------------------------------------------------
  // 4. SIMULADOR HISTÓRICO DE INVESTIMENTOS (ABA 2)
  // ------------------------------------------------------------------------
  function renderSimulador(d) {
    const atv = d.ativo || {};
    const pr = d.parametros || {};
    const res = d.resultado || {};
    const mac = d.correcao_macro || {};
    const rsk = d.risco || {};

    if (!estado.catalogoSimPopulado && Array.isArray(d.catalogo_ativos)) {
      const dlSim = document.getElementById('lista-tickers-sim');
      if (dlSim) {
        dlSim.innerHTML = d.catalogo_ativos
          .map((t) => `<option value="${esc(t.ticker)}">${esc(t.empresa)} · ${esc(t.setor)}</option>`)
          .join('');
      }
      estado.catalogoSimPopulado = true;
    }

    document.querySelectorAll('#sim-quick-tickers .dash-chip').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.simTicker === atv.ticker);
    });

    setText(
      'sim-context-strip',
      `${atv.ticker} (${atv.empresa}) · Pregão compra: ${fmtDataBR(pr.data_compra_efetiva)} (${fmtPrice(res.preco_compra)}) → Pregão venda: ${fmtDataBR(pr.data_venda_efetiva)} (${fmtPrice(res.preco_venda)}) · ${fmtInt(pr.pregoes)} pregões (${fmtInt(pr.dias_corridos)} dias) · Base DW disponível: ${fmtDataBR(atv.primeira_data_dw)} a ${fmtDataBR(atv.ultima_data_dw)}`
    );

    // 6 KPIs principais
    setText('sim-kpi-bruto', fmtBRL(res.valor_bruto_final));
    setText('sim-kpi-bruto-sub', `Retorno bruto: ${fmtPct(res.retorno_bruto_pct, true)} (${nfDec.format(num(res.qtd_acoes) || 0)} ações)`);

    setText('sim-kpi-custos', `−${fmtBRL(res.total_custos_impostos_brl)}`);
    setText(
      'sim-kpi-custos-sub',
      `B3: ${fmtBRL(res.total_taxas_b3_brl)} · IR (${pr.aliquota_ir_acoes_pct}%): ${fmtBRL(res.ir_acoes_brl)}`
    );

    const elLiq = document.getElementById('sim-kpi-liquido');
    if (elLiq) {
      elLiq.textContent = fmtBRL(res.valor_liquido_final);
      elLiq.className = `dash-kpi-val fig ${clsSign(res.lucro_liquido_nominal_brl)}`;
    }
    setText(
      'sim-kpi-liquido-sub',
      `Lucro líq. nominal: ${fmtBRL(res.lucro_liquido_nominal_brl, true)} (${fmtPct(res.retorno_liquido_nominal_pct, true)})`
    );

    const elReal = document.getElementById('sim-kpi-real');
    if (elReal) {
      elReal.textContent = fmtBRL(mac.lucro_liquido_real_brl, true);
      elReal.className = `dash-kpi-val fig ${clsSign(mac.lucro_liquido_real_brl)}`;
    }
    setText(
      'sim-kpi-real-sub',
      `Retorno real Fisher: ${fmtPct(mac.retorno_real_pct, true)} (IPCA: ${fmtPct(mac.ipca_acumulado_pct)})`
    );

    setText('sim-kpi-selic', fmtBRL(mac.selic_liquido_final_brl));
    const subSel = document.getElementById('sim-kpi-selic-sub');
    if (subSel) {
      subSel.textContent = `Alpha vs. Selic: ${fmtBRL(mac.alpha_vs_selic_brl, true)} (${fmtPP(mac.alpha_vs_selic_pp)})`;
      subSel.className = `dash-kpi-sub ${clsSign(mac.alpha_vs_selic_brl)}`;
    }

    setText('sim-kpi-usd', fmtUSD(mac.patrimonio_liquido_usd));
    const subUsd = document.getElementById('sim-kpi-usd-sub');
    if (subUsd) {
      subUsd.textContent = `Retorno USD: ${fmtPct(mac.retorno_liquido_usd_pct, true)} (Dólar: ${fmtPct(mac.variacao_dolar_pct, true)})`;
      subUsd.className = `dash-kpi-sub ${clsSign(mac.retorno_liquido_usd_pct)}`;
    }

    // Risco
    const elCagr = document.getElementById('sim-risk-cagr');
    if (elCagr) {
      elCagr.textContent = fmtPct(res.cagr_liquido_pct, true);
      elCagr.className = `dash-kpi-val fig ${clsSign(res.cagr_liquido_pct)}`;
    }
    setText('sim-risk-dd', fmtPct(rsk.drawdown_max_pct));
    setText('sim-risk-vol', fmtPct(rsk.volatilidade_anual_pct));
    setText('sim-risk-pico', fmtBRL(rsk.patrimonio_pico_brl));
    setText('sim-risk-pico-dt', `Em ${fmtDataBR(rsk.data_pico)}`);
    setText('sim-risk-vale', fmtBRL(rsk.patrimonio_vale_brl));
    setText('sim-risk-vale-dt', `Em ${fmtDataBR(rsk.data_vale)}`);

    setText('sim-graf-titulo', `Evolução do Capital em ${atv.ticker} vs. Selic Acumulada vs. Correção IPCA`);

    // Gráfico 1: Curva Patrimonial Cruzada
    const serie = d.serie_evolucao || [];
    if (serie.length && window.Charts) {
      const labels = serie.map((p) => p.label);
      window.Charts.line(document.getElementById('chart-sim-curva'), {
        labels,
        series: [
          { name: `${atv.ticker} (B3)`, values: serie.map((p) => num(p.patrimonio_b3)), colour: '#000000' },
          { name: 'Selic Acumulada (BCB)', values: serie.map((p) => num(p.patrimonio_selic)), colour: '#00D6B5' },
          { name: 'Capital Corrigido IPCA', values: serie.map((p) => num(p.capital_ipca)), colour: '#FF765E' },
        ],
        format: (v) => fmtBRL(v),
        tickFormat: (v) => fmtMoneyCompact(v),
        legend: '#leg-sim-curva',
        height: 255,
      });

      // Gráfico 2: Comparativo Final de Valores
      window.Charts.bars(document.getElementById('chart-sim-comp'), {
        labels: ['Aporte', 'Corrig. IPCA', 'Selic Líq.', `${atv.ticker} Bruto`, `${atv.ticker} Líq.`],
        values: [
          num(pr.valor_investido) || 0,
          num(mac.capital_corrigido_ipca_brl) || 0,
          num(mac.selic_liquido_final_brl) || 0,
          num(res.valor_bruto_final) || 0,
          num(res.valor_liquido_final) || 0,
        ],
        highlight: 4,
        colour: '#000000',
        mutedColour: '#99775C',
        format: (v) => fmtBRL(v),
        tickFormat: (v) => fmtMoneyCompact(v),
        height: 255,
      });
    } else {
      vazioChart('chart-sim-curva');
      vazioChart('chart-sim-comp');
    }

    // Tabela 1: Memória de Cálculo Auditável
    const tbExt = document.getElementById('tbody-sim-extrato');
    if (tbExt) {
      const linhas = [
        ['Capital Inicial Aportado', fmtBRL(pr.valor_investido), `${fmtDataBR(pr.data_compra_efetiva)} · ${fmtPrice(res.preco_compra)}`, ''],
        ['Taxa B3 na Compra (emolumentos + liquidação)', `−${fmtBRL(res.taxa_b3_compra_brl)}`, `${pr.taxa_b3_pct}%`, 'val-neg'],
        ['Valor Bruto no Resgate (B3)', fmtBRL(res.valor_bruto_final), `${fmtDataBR(pr.data_venda_efetiva)} · ${fmtPrice(res.preco_venda)}`, ''],
        ['Proventos Cadastrados no Período', fmtBRL(res.proventos_periodo, true), 'Isento IR (dividendos)', clsSign(res.proventos_periodo)],
        ['Taxa B3 na Venda + Corretagem Total', `−${fmtBRL((num(res.taxa_b3_venda_brl) || 0) + (num(res.total_corretagem_brl) || 0))}`, `${pr.taxa_b3_pct}% + ${fmtBRL(res.total_corretagem_brl)}`, 'val-neg'],
        ['Imposto de Renda sobre Ganho de Capital', `−${fmtBRL(res.ir_acoes_brl)}`, pr.isento_ir_20k_aplicado ? 'Isento (≤ R$ 20k)' : `${pr.aliquota_ir_acoes_pct}% sobre lucro`, num(res.ir_acoes_brl) > 0 ? 'val-neg' : 'val-neu'],
        ['Patrimônio Líquido Final em Conta', fmtBRL(res.valor_liquido_final), fmtPct(res.retorno_liquido_nominal_pct, true), clsSign(res.lucro_liquido_nominal_brl), true],
        ['Lucro Líquido Nominal do Investidor', fmtBRL(res.lucro_liquido_nominal_brl, true), 'Após B3 + Corretagem + IR', clsSign(res.lucro_liquido_nominal_brl)],
        ['Correção Monetária pelo IPCA (BCB)', fmtBRL(mac.capital_corrigido_ipca_brl), `IPCA acum.: ${fmtPct(mac.ipca_acumulado_pct)}`, ''],
        ['Lucro Líquido Real (Acima da Inflação)', fmtBRL(mac.lucro_liquido_real_brl, true), `Ganho real: ${fmtPct(mac.retorno_real_pct, true)}`, clsSign(mac.lucro_liquido_real_brl), true],
        ['Poder de Compra em Reais da Data da Compra', fmtBRL(mac.valor_liquido_real_data_compra_brl), 'Valor líq. deflacionado', ''],
        ['Benchmark: Selic Líquida (IR RF ' + pr.aliquota_ir_selic_pct + '%)', fmtBRL(mac.selic_liquido_final_brl), `Selic líq.: ${fmtPct(mac.selic_liquido_pct, true)}`, ''],
        ['Alpha do Investidor sobre a Selic Líquida', fmtBRL(mac.alpha_vs_selic_brl, true), fmtPP(mac.alpha_vs_selic_pp), clsSign(mac.alpha_vs_selic_brl)],
        ['Conversão Dólar PTAX (BCB)', fmtUSD(mac.patrimonio_liquido_usd), `${fmtPrice(mac.dolar_compra)} → ${fmtPrice(mac.dolar_venda)}`, clsSign(mac.retorno_liquido_usd_pct)],
      ];
      tbExt.innerHTML = linhas.map(([rub, val, imp, cls, hi]) => `
        <tr class="${hi ? 'sim-highlight-row' : ''}">
          <td>${esc(rub)}</td>
          <td class="num ${cls}">${esc(val)}</td>
          <td class="num">${esc(imp)}</td>
        </tr>
      `).join('');
    }

    // Tabela 2: Fundamentos CVM no período
    const tbFund = document.getElementById('tbody-sim-fundamentos');
    if (tbFund) {
      const fds = d.fundamentos_periodo || [];
      tbFund.innerHTML = fds.length
        ? fds.map((f) => `
          <tr>
            <td><strong>${esc(f.ano)}</strong></td>
            <td class="num">${fmtMoneyCompact(f.receita_liquida)}</td>
            <td class="num">${fmtMoneyCompact(f.ebitda)}</td>
            <td class="num ${clsSign(f.lucro_liquido)}">${fmtMoneyCompact(f.lucro_liquido)}</td>
            <td class="num">${fmtPct(f.roe_pct)}</td>
            <td class="num">${fmtPct(f.roic_pct)}</td>
            <td class="num">${fmtPct(f.margem_liquida_pct)}</td>
          </tr>
        `).join('')
        : '<tr><td colspan="7">Sem balanços CVM DFP cadastrados neste intervalo para o ativo.</td></tr>';
    }
  }

  async function rodarSimulador() {
    mostrarAlerta('');
    const ticker = (document.getElementById('sim-ticker')?.value || 'WEGE3').trim().toUpperCase();
    const dtCompra = document.getElementById('sim-data-compra')?.value || '2020-03-23';
    const dtVenda = document.getElementById('sim-data-venda')?.value || '2025-12-30';
    const valor = document.getElementById('sim-valor')?.value || '10000';
    const taxaB3 = document.getElementById('sim-taxa-b3')?.value || '0.03';
    const corretagem = document.getElementById('sim-corretagem')?.value || '0';
    const isencao20k = document.getElementById('sim-isencao-20k')?.checked ? 'true' : 'false';

    const qs = new URLSearchParams({
      ticker,
      data_compra: dtCompra,
      data_venda: dtVenda,
      valor_investido: valor,
      taxa_b3_pct: taxaB3,
      corretagem_brl: corretagem,
      isencao_20k: isencao20k,
    });

    try {
      const res = await apiGet(`/api/dw/bi/simulador?${qs.toString()}`);
      estado.simuladorCarregado = true;
      renderSimulador(res.dados || {});
    } catch (err) {
      mostrarAlerta(`Erro na simulação: ${err.message}`);
    }
  }

  // ------------------------------------------------------------------------
  // 5. ORQUESTRADOR DA CENTRAL
  // ------------------------------------------------------------------------
  async function carregarCentral(scrollParaD5 = false) {
    mostrarAlerta('');
    const qs = new URLSearchParams({
      granularidade: estado.granularidade,
      ano: String(estado.ano),
      ticker: estado.ticker || 'WEGE3',
    });
    if (estado.setor) qs.set('setor', estado.setor);

    try {
      const res = await apiGet(`/api/dw/bi/central?${qs.toString()}`);
      const d = res.dados || {};
      if (d.filtros_aplicados && d.filtros_aplicados.ticker) {
        estado.ticker = d.filtros_aplicados.ticker;
      }
      popularFiltrosDisponiveis(d.filtros_disponiveis);
      renderResumoGlobal(d);
      renderDashboard1(d.d1_mercado_temporal || {}, estado.ano);
      renderDashboard2(d.d2_macro_ciclos || {}, estado.ano);
      renderDashboard3(d.d3_setores_valor || {}, (d.resumo_global || {}).selic_media_pct);
      renderDashboard4(d.d4_fundamentos_eficiencia || {});
      renderDashboard5(d.d5_raio_x_ativo || {}, estado.granularidade, estado.ano);

      if (scrollParaD5) {
        document.getElementById('dash-5')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    } catch (err) {
      mostrarAlerta(
        `Não foi possível consultar a Central do Data Warehouse (${err.message}). Inicie o servidor local com: python -m api.servidor --porta 8000`
      );
    }
  }

  // ------------------------------------------------------------------------
  // 6. EVENTOS GLOBAIS, CROSS-FILTERING E SIMULADOR
  // ------------------------------------------------------------------------
  function iniciarEventos() {
    document.getElementById('tab-btn-central')?.addEventListener('click', () => ativarAba('central'));
    document.getElementById('tab-btn-simulador')?.addEventListener('click', () => ativarAba('simulador'));

    // Botão no Dashboard 5 que abre o Simulador já preenchido com o ativo atual
    document.getElementById('btn-simular-ativo-d5')?.addEventListener('click', () => {
      const inpSim = document.getElementById('sim-ticker');
      if (inpSim) inpSim.value = estado.ticker || 'WEGE3';
      estado.simuladorCarregado = false;
      ativarAba('simulador');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    const lerControles = () => {
      estado.ano = Number(document.getElementById('global-ano')?.value || 2025);
      estado.setor = document.getElementById('global-setor')?.value || '';
      const tk = (document.getElementById('global-ticker')?.value || '').trim().toUpperCase();
      if (tk) estado.ticker = tk;
    };

    document.getElementById('btn-gran-mensal')?.addEventListener('click', () => {
      estado.granularidade = 'mensal';
      lerControles();
      carregarCentral();
    });

    document.getElementById('btn-gran-anual')?.addEventListener('click', () => {
      estado.granularidade = 'anual';
      lerControles();
      carregarCentral();
    });

    ['global-ano', 'global-setor'].forEach((id) => {
      document.getElementById(id)?.addEventListener('change', () => {
        lerControles();
        carregarCentral();
      });
    });

    // Sincronização dos filtros de Ano locais (Dashboards 02, 03 e 05) com a barra global
    document.querySelectorAll('.sync-ano-select').forEach((sel) => {
      sel.addEventListener('change', () => {
        const novoAno = Number(sel.value || 2025);
        estado.ano = novoAno;
        const gAno = document.getElementById('global-ano');
        if (gAno) gAno.value = String(novoAno);
        document.querySelectorAll('.sync-ano-select').forEach((s) => {
          s.value = String(novoAno);
        });
        carregarCentral();
      });
    });

    // Botão rápido de alternar granularidade (Mensal <-> Anual 2016-2026) nos Dashboards 02 e 05
    document.querySelectorAll('[data-toggle-gran]').forEach((btn) => {
      btn.addEventListener('click', () => {
        estado.granularidade = estado.granularidade === 'mensal' ? 'anual' : 'mensal';
        carregarCentral();
      });
    });

    document.getElementById('btn-aplicar-global')?.addEventListener('click', () => {
      lerControles();
      carregarCentral();
    });

    document.getElementById('global-ticker')?.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        lerControles();
        carregarCentral(true);
      }
    });

    document.getElementById('btn-limpar-global')?.addEventListener('click', () => {
      estado.granularidade = 'mensal';
      estado.ano = 2025;
      estado.setor = '';
      estado.ticker = 'WEGE3';
      carregarCentral();
    });

    // Formulário do Simulador
    document.getElementById('form-simulador')?.addEventListener('submit', (ev) => {
      ev.preventDefault();
      rodarSimulador();
    });

    document.getElementById('btn-preset-5a')?.addEventListener('click', () => {
      const c = document.getElementById('sim-data-compra');
      const v = document.getElementById('sim-data-venda');
      if (c) c.value = '2021-01-04';
      if (v) v.value = '2025-12-30';
      rodarSimulador();
    });

    document.getElementById('btn-preset-10a')?.addEventListener('click', () => {
      const c = document.getElementById('sim-data-compra');
      const v = document.getElementById('sim-data-venda');
      if (c) c.value = '2016-01-04';
      if (v) v.value = '2025-12-30';
      rodarSimulador();
    });

    document.getElementById('sim-isencao-20k')?.addEventListener('change', () => rodarSimulador());

    // Delegação global para cross-filtering e atalhos
    document.addEventListener('click', (ev) => {
      const btnSimTk = ev.target.closest('[data-sim-ticker]');
      if (btnSimTk) {
        const tk = (btnSimTk.dataset.simTicker || '').toUpperCase();
        const inp = document.getElementById('sim-ticker');
        if (inp && tk) {
          inp.value = tk;
          rodarSimulador();
        }
        return;
      }

      const btnTicker = ev.target.closest('[data-select-ticker], [data-ticker]');
      if (btnTicker) {
        const tk = (btnTicker.dataset.selectTicker || btnTicker.dataset.ticker || '').toUpperCase();
        if (tk) {
          estado.ticker = tk;
          const inp = document.getElementById('global-ticker');
          if (inp) inp.value = tk;
          carregarCentral(Boolean(btnTicker.dataset.selectTicker));
        }
        return;
      }

      const btnSetor = ev.target.closest('[data-select-setor]');
      if (btnSetor) {
        const stClicado = btnSetor.dataset.selectSetor || '';
        estado.setor = estado.setor === stClicado ? '' : stClicado;
        carregarCentral();
      }
    });

    // Integração Metabase Embed
    const inputMb = document.getElementById('metabase-url-input');
    const wrapMb = document.getElementById('metabase-frame-wrap');
    const iframeMb = document.getElementById('metabase-iframe');
    const salvo = localStorage.getItem('sharesiq_metabase_url');
    if (salvo && inputMb && iframeMb && wrapMb) {
      inputMb.value = salvo;
      iframeMb.src = salvo;
      wrapMb.hidden = false;
    }

    document.getElementById('btn-carregar-metabase')?.addEventListener('click', () => {
      const url = (inputMb?.value || '').trim();
      if (!url) return;
      if (!/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?\//i.test(url)) {
        mostrarAlerta('Informe um endereço válido do seu Metabase local (ex.: http://localhost:3000/public/dashboard/...).');
        return;
      }
      mostrarAlerta('');
      localStorage.setItem('sharesiq_metabase_url', url);
      if (iframeMb && wrapMb) {
        iframeMb.src = url;
        wrapMb.hidden = false;
      }
    });
  }

  iniciarEventos();
  carregarResumoDW();
  carregarCentral();
  if (window.location.hash === '#simulador') {
    ativarAba('simulador');
  }
})();
