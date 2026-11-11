/* ==========================================================================
   SharesIQ : Landing Page Interactive Runtime & Chart Orchestration
   Integrates: B3 (COTAHIST), CVM (DFP/ITR), Banco Central do Brasil (SGS)
   ========================================================================== */
(() => {
  'use strict';

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* 1. Reconciled Dataset: B3 x CVM x BCB (1T24 a 4T25) */
  const QUARTERS = ['1T24', '2T24', '3T24', '4T24', '1T25', '2T25', '3T25', '4T25'];

  const ASSETS = {
    WEGE3: {
      ticker: 'WEGE3',
      name: 'WEG S.A.',
      sector: 'Bens Industriais · Novo Mercado',
      cvmCode: '005410',
      price: 'R$ 54,20',
      priceDelta: '▲ +1,84%',
      priceTone: 'pos',
      pl: '31,4x',
      evEbitda: '22,8x',
      dy: '1,92%',
      roicLast: 34.8,
      selicLast: 11.25,
      retLast: 42.6,
      cdiLast: 21.4,
      seriesRetorno: [4.2, 11.8, 19.5, 26.4, 31.0, 35.8, 39.2, 42.6],
      seriesCdi: [2.6, 5.3, 8.1, 10.9, 13.5, 16.1, 18.7, 21.4],
      seriesRoic: [31.2, 31.8, 32.5, 33.1, 33.6, 34.0, 34.4, 34.8],
      seriesSelic: [10.75, 10.50, 10.75, 11.75, 12.25, 12.00, 11.50, 11.25],
      annotationsRetorno: [
        { at: 2, label: 'ITR 3T24 CVM', short: 'ITR 3T24' },
        { at: 6, label: 'COPOM −25 bps', short: 'COPOM' }
      ],
      annotationsRoic: [
        { at: 3, label: 'DFP 2024 Auditada', short: 'DFP 24' },
        { at: 6, label: 'Selic 11,50%', short: 'Selic' }
      ],
      auditNote: 'DFP/ITR CVM #005410 conciliada com série SGS #432 (Selic) e COTAHIST B3.'
    },
    ITUB4: {
      ticker: 'ITUB4',
      name: 'Itaú Unibanco Holding S.A.',
      sector: 'Intermediários Financeiros · Nível 1',
      cvmCode: '019348',
      price: 'R$ 36,85',
      priceDelta: '▲ +0,92%',
      priceTone: 'pos',
      pl: '8,4x',
      evEbitda: 'N/A (IF)',
      dy: '6,85%',
      roicLast: 22.4,
      selicLast: 11.25,
      retLast: 31.8,
      cdiLast: 21.4,
      seriesRetorno: [3.1, 7.4, 13.2, 18.0, 21.9, 25.4, 28.6, 31.8],
      seriesCdi: [2.6, 5.3, 8.1, 10.9, 13.5, 16.1, 18.7, 21.4],
      seriesRoic: [20.4, 20.8, 21.1, 21.5, 21.8, 22.0, 22.2, 22.4],
      seriesSelic: [10.75, 10.50, 10.75, 11.75, 12.25, 12.00, 11.50, 11.25],
      annotationsRetorno: [
        { at: 3, label: 'JCP Extraordinário', short: 'JCP' }
      ],
      annotationsRoic: [
        { at: 4, label: 'Basileia 15,4%', short: 'Basileia' }
      ],
      auditNote: 'COSIF / DFP CVM #019348 ajustado por provisões PDD e série SGS #4389 (CDI).'
    },
    VALE3: {
      ticker: 'VALE3',
      name: 'Vale S.A.',
      sector: 'Mineração · Novo Mercado',
      cvmCode: '004170',
      price: 'R$ 61,40',
      priceDelta: '▼ −0,64%',
      priceTone: 'neg',
      pl: '6,2x',
      evEbitda: '4,1x',
      dy: '8,10%',
      roicLast: 18.9,
      selicLast: 11.25,
      retLast: 14.2,
      cdiLast: 21.4,
      seriesRetorno: [1.2, -2.4, 3.8, 6.5, 8.9, 10.4, 12.6, 14.2],
      seriesCdi: [2.6, 5.3, 8.1, 10.9, 13.5, 16.1, 18.7, 21.4],
      seriesRoic: [21.0, 19.8, 18.4, 17.9, 18.1, 18.4, 18.6, 18.9],
      seriesSelic: [10.75, 10.50, 10.75, 11.75, 12.25, 12.00, 11.50, 11.25],
      annotationsRetorno: [
        { at: 1, label: 'Ajuste PTAX BCB', short: 'PTAX' }
      ],
      annotationsRoic: [
        { at: 3, label: 'Provisão CVM Nota 21', short: 'Nota 21' }
      ],
      auditNote: 'Receita em USD convertida pela PTAX venda (SGS #1) do encerramento de cada trimestre.'
    },
    PETR4: {
      ticker: 'PETR4',
      name: 'Petróleo Brasileiro S.A.',
      sector: 'Petróleo, Gás e Biocombustíveis · Nível 2',
      cvmCode: '009512',
      price: 'R$ 38,90',
      priceDelta: '▲ +1,15%',
      priceTone: 'pos',
      pl: '4,8x',
      evEbitda: '3,2x',
      dy: '11,40%',
      roicLast: 24.6,
      selicLast: 11.25,
      retLast: 29.4,
      cdiLast: 21.4,
      seriesRetorno: [5.4, 9.8, 14.6, 19.2, 22.0, 24.8, 27.1, 29.4],
      seriesCdi: [2.6, 5.3, 8.1, 10.9, 13.5, 16.1, 18.7, 21.4],
      seriesRoic: [26.2, 25.8, 25.1, 24.9, 24.4, 24.3, 24.5, 24.6],
      seriesSelic: [10.75, 10.50, 10.75, 11.75, 12.25, 12.00, 11.50, 11.25],
      annotationsRetorno: [
        { at: 4, label: 'Dividendos + JCP B3', short: 'Proventos' }
      ],
      annotationsRoic: [
        { at: 2, label: 'Capex Pré-Sal ITR', short: 'Capex' }
      ],
      auditNote: 'Série histórica ajustada por dividendos e JCP na base COTAHIST B3.'
    }
  };

  /* Self-verification assertions (app-screens.md data integrity gate) */
  Object.values(ASSETS).forEach((a) => {
    console.assert(a.seriesRetorno.length === QUARTERS.length, `Length mismatch on ${a.ticker} retorno`);
    console.assert(a.seriesRoic.at(-1) === a.roicLast, `ROIC last mismatch on ${a.ticker}`);
    console.assert(a.seriesRetorno.at(-1) === a.retLast, `Return last mismatch on ${a.ticker}`);
  });

  /* 2. Formatters for pt-BR financial notation */
  const fmtPct = (v) => `${v.toFixed(1).replace('.', ',')}%`;
  const fmtSignedPct = (v) => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(1).replace('.', ',')}%`;
  const fmtSignedBps = (v) => {
    const bps = Math.round(v * 100);
    return `${bps >= 0 ? '▲ +' : '▼ −'}${Math.abs(bps)} bps`;
  };

  /* 3. Interactive Workbench: Decompositor B3 x CVM x BCB */
  let activeTicker = 'WEGE3';
  let activeLens = 'roic';

  const chartHost = document.getElementById('workbench-chart');
  const legendHost = document.getElementById('workbench-legend');
  const elSub = document.getElementById('wb-asset-sub');
  const elKpiPrice = document.getElementById('wb-kpi-price');
  const elKpiPriceDelta = document.getElementById('wb-kpi-price-delta');
  const elKpiRoic = document.getElementById('wb-kpi-roic');
  const elKpiSpread = document.getElementById('wb-kpi-spread');
  const elKpiPl = document.getElementById('wb-kpi-pl');
  const elKpiDy = document.getElementById('wb-kpi-dy');
  const elKpiAlpha = document.getElementById('wb-kpi-alpha');
  const elKpiCdi = document.getElementById('wb-kpi-cdi');
  const elAuditNote = document.getElementById('wb-audit-note');

  function renderWorkbench() {
    const asset = ASSETS[activeTicker];
    if (!asset || !chartHost || !window.Charts) return;

    const spreadRoic = +(asset.roicLast - asset.selicLast).toFixed(2);
    const alphaCdi = +(asset.retLast - asset.cdiLast).toFixed(2);

    if (elSub) {
      elSub.innerHTML = `<code class="fig">${asset.ticker}</code> · ${asset.name} · CVM <code class="fig">#${asset.cvmCode}</code> · ${asset.sector}`;
    }
    if (elKpiPrice) elKpiPrice.textContent = asset.price;
    if (elKpiPriceDelta) {
      elKpiPriceDelta.textContent = `${asset.priceDelta} no pregão B3`;
      elKpiPriceDelta.className = `ui-kpi-delta ${asset.priceTone === 'pos' ? 'ui-delta-pos' : 'ui-delta-neg'}`;
    }
    if (elKpiRoic) elKpiRoic.textContent = fmtPct(asset.roicLast);
    if (elKpiSpread) {
      elKpiSpread.textContent = `${fmtSignedBps(spreadRoic)} vs. Selic`;
      elKpiSpread.className = `ui-kpi-delta ${spreadRoic >= 0 ? 'ui-delta-pos' : 'ui-delta-neg'}`;
    }
    if (elKpiPl) elKpiPl.textContent = asset.pl;
    if (elKpiDy) elKpiDy.textContent = `DY ${asset.dy} · EV/EBITDA ${asset.evEbitda}`;
    if (elKpiAlpha) elKpiAlpha.textContent = fmtSignedPct(alphaCdi);
    if (elKpiCdi) {
      elKpiCdi.textContent = `${alphaCdi >= 0 ? '▲ Acima' : '▼ Abaixo'} do CDI (${fmtPct(asset.cdiLast)})`;
      elKpiCdi.className = `ui-kpi-delta ${alphaCdi >= 0 ? 'ui-delta-pos' : 'ui-delta-neg'}`;
    }
    if (elAuditNote) elAuditNote.textContent = asset.auditNote;

    if (activeLens === 'roic') {
      window.Charts.line(chartHost, {
        labels: QUARTERS,
        height: 224,
        format: fmtPct,
        tickFormat: (v) => `${Math.round(v)}%`,
        series: [
          { name: `ROIC ${asset.ticker} (CVM)`, values: asset.seriesRoic, colour: 'var(--chart-1)' },
          { name: 'Meta Selic (BCB #432)', values: asset.seriesSelic, colour: 'var(--chart-2)', dash: true }
        ],
        annotations: asset.annotationsRoic,
        legend: legendHost
      });
    } else {
      window.Charts.line(chartHost, {
        labels: QUARTERS,
        height: 224,
        fill: true,
        format: fmtSignedPct,
        tickFormat: (v) => `${Math.round(v)}%`,
        series: [
          { name: `Retorno Total ${asset.ticker} (B3)`, values: asset.seriesRetorno, colour: 'var(--chart-1)' },
          { name: 'CDI Acumulado (BCB #4389)', values: asset.seriesCdi, colour: 'var(--chart-2)', dash: true }
        ],
        annotations: asset.annotationsRetorno,
        legend: legendHost
      });
    }
  }

  /* Bind Ticker & Lens Controls */
  document.querySelectorAll('[data-ticker-btn]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeTicker = btn.getAttribute('data-ticker-btn');
      document.querySelectorAll('[data-ticker-btn]').forEach((b) => {
        b.setAttribute('aria-selected', String(b === btn));
      });
      renderWorkbench();
    });
  });

  document.querySelectorAll('[data-lens-btn]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeLens = btn.getAttribute('data-lens-btn');
      document.querySelectorAll('[data-lens-btn]').forEach((b) => {
        b.setAttribute('aria-pressed', String(b === btn));
      });
      renderWorkbench();
    });
  });

  /* 4. Section 2 ("One row, three states"): Interactive Middle Row Button */
  const btnReconcile = document.getElementById('btn-reconcile-row');
  const rowMiddle = document.getElementById('state-row-middle');
  const rowFinal = document.getElementById('state-row-final');
  const middlePlVal = document.getElementById('middle-pl-val');
  const middleEbitdaVal = document.getElementById('middle-ebitda-val');
  const middleStatusBadge = document.getElementById('middle-status-badge');

  if (btnReconcile) {
    let reconciled = false;
    btnReconcile.addEventListener('click', () => {
      reconciled = !reconciled;
      btnReconcile.setAttribute('aria-pressed', String(reconciled));
      if (reconciled) {
        btnReconcile.textContent = 'Conciliado com Nota 18';
        if (middlePlVal) middlePlVal.textContent = '28,9x (ajustado)';
        if (middleEbitdaVal) middleEbitdaVal.textContent = 'R$ 8,42 bi';
        if (middleStatusBadge) {
          middleStatusBadge.className = 'ui-badge-pos';
          middleStatusBadge.textContent = '▲ Limpo · +R$ 310 mi';
        }
        if (rowFinal) rowFinal.classList.add('is-active-state');
        if (rowMiddle) rowMiddle.classList.add('is-active-state');
      } else {
        btnReconcile.textContent = 'Expurgar efeito não recorrente';
        if (middlePlVal) middlePlVal.textContent = '31,4x (nominal)';
        if (middleEbitdaVal) middleEbitdaVal.textContent = 'R$ 8,11 bi';
        if (middleStatusBadge) {
          middleStatusBadge.className = 'ui-badge-warn';
          middleStatusBadge.textContent = '◆ 1 ajuste pendente';
        }
        if (rowFinal) rowFinal.classList.remove('is-active-state');
        if (rowMiddle) rowMiddle.classList.remove('is-active-state');
      }
    });
  }

  /* 5. Section 3 ("Call and response"): Copy SQL/ETL buttons & Sector Chart */
  document.querySelectorAll('.how-copy-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetId = btn.getAttribute('data-copy-target');
      const codeEl = targetId ? document.getElementById(targetId) : null;
      const text = codeEl ? codeEl.textContent : '';
      if (navigator.clipboard && text) {
        navigator.clipboard.writeText(text).catch(() => {});
      }
      const prev = btn.textContent;
      btn.textContent = 'SQL copiado';
      setTimeout(() => { btn.textContent = prev; }, 1600);
    });
  });

  const sectorChartHost = document.getElementById('how-sector-chart');
  let activeSectorMode = 'bullet';

  function renderSectorChart() {
    if (!sectorChartHost || !window.Charts) return;
    if (activeSectorMode === 'bullet') {
      window.Charts.bullet(
        sectorChartHost,
        [
          { label: 'Bens Industriais (WEGE3)', value: 0.348, target: 0.1125, tolerance: 0.02 },
          { label: 'Petróleo & Gás (PETR4)', value: 0.246, target: 0.1125, tolerance: 0.02 },
          { label: 'Bancos & IFs (ITUB4)', value: 0.224, target: 0.1125, tolerance: 0.02 },
          { label: 'Mineração (VALE3)', value: 0.189, target: 0.1125, tolerance: 0.02 },
          { label: 'Varejo Cíclico (Média B3)', value: 0.084, target: 0.1125, tolerance: 0.01 }
        ],
        {
          format: (v) => `${(v * 100).toFixed(1).replace('.', ',')}%`,
          max: 0.40
        }
      );
    } else {
      window.Charts.diverging(sectorChartHost, {
        labels: ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago'],
        up: [1.8, 2.4, 1.1, 3.2, 2.9, 1.6, 3.8, 4.1],
        down: [0.9, 1.5, 2.1, 0.8, 1.2, 1.9, 0.7, 0.6],
        above: 'Entrada líquida (R$ bi)',
        below: 'Saída líquida (R$ bi)',
        mark: [3, 7],
        markLabel: 'Corte Selic COPOM',
        height: 196,
        format: (v) => `R$ ${v.toFixed(1).replace('.', ',')} bi`
      });
    }
  }

  document.querySelectorAll('[data-sector-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeSectorMode = btn.getAttribute('data-sector-mode');
      document.querySelectorAll('[data-sector-mode]').forEach((b) => {
        b.setAttribute('aria-pressed', String(b === btn));
      });
      renderSectorChart();
    });
  });

  /* 6. Motion: Shutter Image & Staggered Scroll Reveals */
  function initMotion() {
    const shutters = document.querySelectorAll('.shutter');
    const reveals = document.querySelectorAll('.reveal-item');

    if (reducedMotion || !('IntersectionObserver' in window)) {
      shutters.forEach((el) => el.classList.add('in'));
      reveals.forEach((el) => el.classList.add('in'));
      return;
    }

    requestAnimationFrame(() => {
      shutters.forEach((el) => el.classList.add('in'));
    });

    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('in');
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12, rootMargin: '0px 0px -32px 0px' }
    );

    reveals.forEach((el, idx) => {
      if (!el.style.getPropertyValue('--d')) {
        el.style.setProperty('--d', `${(idx % 4) * 70}ms`);
      }
      io.observe(el);
    });
  }

  /* 7. Viewport Video Play/Pause Observer */
  function initVideos() {
    const videos = document.querySelectorAll('video[data-viewport-video]');
    videos.forEach((v) => {
      v.muted = true;
      if (reducedMotion) {
        v.pause();
        return;
      }
      if ('IntersectionObserver' in window) {
        const vio = new IntersectionObserver(
          (entries) => {
            entries.forEach((e) => {
              if (e.isIntersecting) {
                v.play().catch(() => {});
              } else {
                v.pause();
              }
            });
          },
          { threshold: 0.25 }
        );
        vio.observe(v);
      }
    });
  }

  /* 8. Progressive Enhancement: Hydrate from Python REST API (/api/* & /api/dw/*) when active */
  async function hydrateFromRestApi() {
    if (!window.location.protocol.startsWith('http')) return;
    try {
      const macroResp = await fetch('/api/macro/atual');
      if (macroResp.ok) {
        const macroPayload = await macroResp.json();
        const macro = macroPayload && macroPayload.dados;
        if (macro && typeof macro.selic === 'number') {
          Object.values(ASSETS).forEach((asset) => {
            asset.selicLast = macro.selic;
            asset.seriesSelic[asset.seriesSelic.length - 1] = macro.selic;
          });
        }
      }

      const tickers = Object.keys(ASSETS);
      await Promise.all(
        tickers.map(async (ticker) => {
          const resp = await fetch(`/api/ativos/${ticker}?limite_cotacoes=8`);
          if (!resp.ok) return;
          const payload = await resp.json();
          const d = payload && payload.dados;
          if (!d) return;

          const target = ASSETS[ticker];
          if (d.empresa && d.empresa.nome) target.name = d.empresa.nome;
          if (d.ultima_cotacao && typeof d.ultima_cotacao.fechamento === 'number') {
            target.price = `R$ ${d.ultima_cotacao.fechamento.toFixed(2).replace('.', ',')}`;
            if (typeof d.ultima_cotacao.abertura === 'number' && d.ultima_cotacao.abertura > 0) {
              const varPct = ((d.ultima_cotacao.fechamento - d.ultima_cotacao.abertura) / d.ultima_cotacao.abertura) * 100;
              target.priceTone = varPct >= 0 ? 'pos' : 'neg';
              target.priceDelta = `${varPct >= 0 ? '▲ +' : '▼ −'}${Math.abs(varPct).toFixed(2).replace('.', ',')}%`;
            }
          }
          if (Array.isArray(d.fundamentos) && d.fundamentos.length > 0) {
            const ultFund = d.fundamentos[0];
            if (ultFund.indicadores_calculados && typeof ultFund.indicadores_calculados.roic_percentual === 'number') {
              target.roicLast = ultFund.indicadores_calculados.roic_percentual;
              target.seriesRoic[target.seriesRoic.length - 1] = target.roicLast;
            }
          }
        })
      );

      renderWorkbench();
    } catch (_) {
      /* Fallback silencioso para o dataset estático caso o servidor API não esteja ativo */
    }
  }

  /* Initialize all modules */
  renderWorkbench();
  renderSectorChart();
  initMotion();
  initVideos();
  hydrateFromRestApi();
})();
