/* ═══════════════════════════════════════════════════════════
   TradeSphere Web — фронтенд
   ═══════════════════════════════════════════════════════════ */

const content = document.getElementById('content');
const navBtns = document.querySelectorAll('.nav-btn');
const $ = (id) => document.getElementById(id);
const el = (tag, cls, html) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html) e.innerHTML = html;
  return e;
};

const fmt = (v) => v == null ? '—' : '$' + Number(v).toLocaleString('ru-RU', { maximumFractionDigits: 2 });

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Ошибка сервера');
  }
  return res.json();
}

const loadingHtml = '<div class="loading"><div class="spinner"></div>Анализ...</div>';

function showLoadingIn(resultId) {
  const r = $(resultId);
  if (r) r.innerHTML = loadingHtml;
}

function switchTab(tab) {
  navBtns.forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  renderers[tab]();
}

// ════════════ АНАЛИЗ ════════════
function chartTab() {
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> АНАЛИЗ ГРАФИКА</div><div class="panel-body">
      <div class="upload-zone" id="dropZone">
        <div id="dropText"><span class="up-icon">📷</span><br>Нажмите, чтобы выбрать скриншот</div>
      </div>
      <input type="file" id="fileInput" accept="image/*" hidden>
      <div class="tf-group">
        <label class="tf-label">ТАЙМФРЕЙМ:</label>
        <div class="tf-buttons" id="tfButtons">
          <button class="tf-btn" data-tf="Авто">Авто</button>
          <button class="tf-btn" data-tf="S5">S5</button>
          <button class="tf-btn" data-tf="S10">S10</button>
          <button class="tf-btn" data-tf="S15">S15</button>
          <button class="tf-btn" data-tf="S30">S30</button>
          <button class="tf-btn" data-tf="M1">M1</button>
          <button class="tf-btn active" data-tf="M5">M5</button>
          <button class="tf-btn" data-tf="M15">M15</button>
          <button class="tf-btn" data-tf="M30">M30</button>
          <button class="tf-btn" data-tf="H1">H1</button>
          <button class="tf-btn" data-tf="H4">H4</button>
          <button class="tf-btn" data-tf="D1">D1</button>
        </div>
      </div>
      <input class="input" id="prefsInput" placeholder="Пожелания: скальпинг, трендовые индикаторы...">
      <label class="check"><input type="checkbox" id="useKb" checked> Использовать знания</label>
      <button class="btn" id="analyzeBtn">▶ ЗАПУСТИТЬ АНАЛИЗ</button>
    </div></div>
    <div id="result"></div>`;

  let selectedFile = null;
  let selectedTF = 'M5';
  const zone = $('dropZone'), fileInput = $('fileInput');

  zone.addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', (e) => {
    selectedFile = e.target.files[0];
    if (selectedFile) {
      const img = document.createElement('img');
      img.src = URL.createObjectURL(selectedFile);
      zone.innerHTML = '';
      zone.appendChild(img);
    }
  });

  $('tfButtons').addEventListener('click', (e) => {
    const btn = e.target.closest('.tf-btn');
    if (!btn) return;
    document.querySelectorAll('.tf-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    selectedTF = btn.dataset.tf;
  });

  $('analyzeBtn').addEventListener('click', async () => {
    if (!selectedFile) {
      $('result').innerHTML = '<div class="error">⚠ Выберите скриншот</div>';
      return;
    }
    showLoadingIn('result');
    const fd = new FormData();
    fd.append('image', selectedFile);
    fd.append('timeframe', selectedTF);
    fd.append('use_knowledge', $('useKb').checked);
    fd.append('preferences', $('prefsInput').value);
    try {
      const d = await api('/api/analyze-chart', { method: 'POST', body: fd });
      $('result').innerHTML = renderAnalysis(d);
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${e.message}</div>`; }
  });
}

function renderAnalysis(d) {
  const dec = d.decision || 'WAIT';
  const cls = dec === 'BUY' ? '' : dec === 'SELL' ? 'badge-sell' : 'badge-wait';
  const label = dec === 'BUY' ? '📈 ПОКУПКА' : dec === 'SELL' ? '📉 ПРОДАЖА' : '⏸ ОЖИДАНИЕ';
  const conf = d.probability || d.confidence || 0;
  const dur = d.trade_duration_minutes || d.duration;
  const inds = d.recommended_indicators || [];
  const kUsed = d.knowledge_used;

  const info = [];
  if (inds.length) info.push('📊 Индикаторы: ' + inds.map(i => `${i.name} ${i.parameters || ''}`).join(', '));
  if (d.timeframe) info.push(`⏱ Таймфрейм: ${d.timeframe}`);
  if (dur) info.push(`🕐 Сделка: ~${dur} мин`);
  if (kUsed) info.push('📚 Использованы ваши знания');

  let html = `<div class="result"><div class="badge ${cls}">${label}</div>`;
  if (info.length) html += `<div class="info">${info.join('\n')}</div>`;

  if (dec !== 'WAIT') {
    html += `
      <div class="r-line"><span class="r-label">АКТИВ</span><span class="r-val">${d.asset || '—'}</span></div>
      <div class="r-line"><span class="r-label">ВХОД</span><span class="r-val">${fmt(d.entry_price)}</span></div>
      <div class="r-line"><span class="r-label">СТОП</span><span class="r-val red">${fmt(d.stop_loss)}</span></div>
      <div class="r-line"><span class="r-label">ТЕЙКИ</span><span class="r-val">${(d.take_profits || []).map(fmt).join(' / ') || '—'}</span></div>
      <div class="r-line"><span class="r-label">ВЕРОЯТНОСТЬ</span><span class="r-val">${conf}%</span></div>
      ${d.risk_reward ? `<div class="r-line"><span class="r-label">R/R</span><span class="r-val">${d.risk_reward}</span></div>` : ''}
      ${d.strategy_used ? `<div class="r-line"><span class="r-label">СТРАТЕГИЯ</span><span class="r-val">${d.strategy_used}</span></div>` : ''}
      ${d.invalidation ? `<div class="r-line"><span class="r-label">ОТМЕНА</span><span class="r-val red">${d.invalidation}</span></div>` : ''}`;
  }

  if (inds.length) {
    html += '<div style="margin-top:12px">';
    inds.forEach(i => {
      html += `<div class="indicator"><b>${i.name}</b> <span class="params">(${i.parameters || '—'})</span><span class="reason">${i.reason || ''}</span></div>`;
    });
    html += '</div>';
  }

  html += `<div class="reasoning">${d.reasoning || '—'}</div>`;
  (d.warnings || []).forEach(w => { html += `<div class="warnings"><div class="warn">⚠ ${w}</div></div>`; });

  // Расчётные индикаторы
  const ci = d.calculated_indicators;
  if (ci) {
    html += '<div class="indicators-panel">';
    html += '<div class="ind-title">📊 РАСЧЁТНЫЕ ИНДИКАТОРЫ (реальные данные)</div>';
    const items = [];
    if (ci.rsi != null) items.push(`<div class="ind-item"><span class="ind-name">RSI(14)</span><span class="ind-val ${ci.rsi > 70 ? 'red' : ci.rsi < 30 ? 'green' : ''}">${ci.rsi}</span></div>`);
    if (ci.stochastic_k != null) items.push(`<div class="ind-item"><span class="ind-name">Stoch K</span><span class="ind-val">${ci.stochastic_k}</span></div>`);
    if (ci.adx != null) items.push(`<div class="ind-item"><span class="ind-name">ADX(14)</span><span class="ind-val">${ci.adx}</span></div>`);
    if (ci.bb_position != null) items.push(`<div class="ind-item"><span class="ind-name">BB Position</span><span class="ind-val">${ci.bb_position}%</span></div>`);
    if (ci.atr != null) items.push(`<div class="ind-item"><span class="ind-name">ATR(14)</span><span class="ind-val">${ci.atr}</span></div>`);
    if (ci.ema_trend) items.push(`<div class="ind-item"><span class="ind-name">EMA Trend</span><span class="ind-val">${ci.ema_trend}</span></div>`);
    if (ci.macd && ci.macd.histogram != null) items.push(`<div class="ind-item"><span class="ind-name">MACD Hist</span><span class="ind-val ${ci.macd.histogram > 0 ? 'green' : 'red'}">${ci.macd.histogram > 0 ? '+' : ''}${ci.macd.histogram}</span></div>`);
    if (ci.supertrend) items.push(`<div class="ind-item"><span class="ind-name">SuperTrend</span><span class="ind-val ${ci.supertrend === 'UP' ? 'green' : 'red'}">${ci.supertrend}</span></div>`);
    if (ci.williams_r != null) items.push(`<div class="ind-item"><span class="ind-name">Williams %R</span><span class="ind-val ${ci.williams_r > -20 ? 'red' : ci.williams_r < -80 ? 'green' : ''}">${ci.williams_r}</span></div>`);
    if (ci.mfi != null) items.push(`<div class="ind-item"><span class="ind-name">MFI</span><span class="ind-val ${ci.mfi > 80 ? 'red' : ci.mfi < 20 ? 'green' : ''}">${ci.mfi}</span></div>`);
    if (ci.cmf != null) items.push(`<div class="ind-item"><span class="ind-name">CMF</span><span class="ind-val ${ci.cmf > 0 ? 'green' : 'red'}">${ci.cmf}</span></div>`);
    if (ci.psar) items.push(`<div class="ind-item"><span class="ind-name">PSAR</span><span class="ind-val ${ci.psar === 'buy' ? 'green' : 'red'}">${ci.psar}</span></div>`);
    if (ci.ichimoku) items.push(`<div class="ind-item"><span class="ind-name">Ichimoku</span><span class="ind-val">${ci.ichimoku}</span></div>`);
    if (ci.market_structure) items.push(`<div class="ind-item"><span class="ind-name">Structure</span><span class="ind-val">${ci.market_structure}</span></div>`);
    if (ci.vwap != null) items.push(`<div class="ind-item"><span class="ind-name">VWAP</span><span class="ind-val">${fmt(ci.vwap)}</span></div>`);
    if (ci.cci != null) items.push(`<div class="ind-item"><span class="ind-name">CCI(20)</span><span class="ind-val ${ci.cci > 100 ? 'red' : ci.cci < -100 ? 'green' : ''}">${ci.cci}</span></div>`);
    if (ci.confluence != null) items.push(`<div class="ind-item"><span class="ind-name">Confluence</span><span class="ind-val ${ci.confluence > 60 ? 'green' : ci.confluence < 40 ? 'red' : ''}">${ci.confluence}%</span></div>`);
    if (ci.divergences && ci.divergences.length) ci.divergences.forEach(d => items.push(`<div class="ind-item" style="border-color:var(--yellow)"><span class="ind-name" style="color:var(--yellow)">${d}</span></div>`));
    html += items.join('');
    html += '</div>';

    // Уровни
    if ((ci.supports && ci.supports.length) || (ci.resistances && ci.resistances.length)) {
      html += '<div class="levels-panel">';
      html += '<div class="ind-title">🎯 УРОВНИ (агрегированы из всех индикаторов)</div>';
      if (ci.supports && ci.supports.length) html += `<div class="level-row"><span class="level-label">Поддержка:</span><span class="level-val green">${ci.supports.map(v => fmt(v)).join(' / ')}</span></div>`;
      if (ci.resistances && ci.resistances.length) html += `<div class="level-row"><span class="level-label">Сопротивление:</span><span class="level-val red">${ci.resistances.map(v => fmt(v)).join(' / ')}</span></div>`;
      if (ci.pivots && ci.pivots.PP) html += `<div class="level-row"><span class="level-label">Pivot:</span><span class="level-val">PP: ${fmt(ci.pivots.PP)} | R1: ${fmt(ci.pivots.R1)} | S1: ${fmt(ci.pivots.S1)}</span></div>`;
      html += '</div>';
    }
  }

  html += '</div>';
  return html;
}

// ════════════ СИГНАЛЫ ════════════
const CATEGORY_ICONS = { crypto: '₿', forex: '💱', commodities: '🛢', stocks: '📊' };

let signalCategory = 'crypto';
// Единый источник правды — бэкенд (/api/signal/pairs). Активы подгружаются динамически.
let signalAssets = null;

async function loadSignalAssets() {
  signalAssets = await api('/api/signal/pairs');
  return signalAssets;
}

function signalsTab() {
  const tfs = ['1m','5m','15m','30m','1h','4h','1d'];
  const tfOpts = tfs.map(t => `<option value="${t}"${t==='5m'?' selected':''}>${t.toUpperCase()}</option>`).join('');

  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ТОРГОВЫЕ СИГНАЛЫ</div><div class="panel-body">
      <div class="signal-desc">AI-агент анализирует индикаторы в реальном времени и выдаёт сигнал: <b>КУПИТЬ</b> или <b>ПРОДАТЬ</b> с указанием времени сделки</div>

      <div class="signal-cats" id="signalCats"></div>

      <div class="signal-form">
        <div class="signal-field" style="flex:2">
          <label class="tf-label">АКТИВ</label>
          <select id="signalPair"></select>
        </div>
        <div class="signal-field" style="flex:1">
          <label class="tf-label">ТАЙМФРЕЙМ</label>
          <select id="signalTF">${tfOpts}</select>
        </div>
      </div>
      <button class="btn btn-signal" id="signalBtn">⚡ ПОЛУЧИТЬ СИГНАЛ</button>
    </div></div>
    <div id="result"></div>`;

  // Переключение категорий
  $('signalCats').addEventListener('click', (e) => {
    const btn = e.target.closest('.sig-cat');
    if (!btn) return;
    signalCategory = btn.dataset.cat;
    document.querySelectorAll('.sig-cat').forEach(b => b.classList.toggle('active', b.dataset.cat === signalCategory));
    renderSignalPairs();
  });

  $('signalBtn').addEventListener('click', async () => {
    const symbol = $('signalPair').value;
    const timeframe = $('signalTF').value;
    if (!symbol) { $('result').innerHTML = '<div class="error">⚠ Выберите актив</div>'; return; }
    showLoadingIn('result');
    try {
      const d = await api('/api/signal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol, category: signalCategory, timeframe })
      });
      $('result').innerHTML = renderSignal(d);
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${e.message}</div>`; }
  });

  renderSignalCategories();
}

function renderSignalCategories() {
  const catsEl = $('signalCats');
  if (!catsEl) return; // вкладка уже переключена

  if (!signalAssets) {
    catsEl.innerHTML = '<div class="kb-empty">Загрузка активов…</div>';
    loadSignalAssets()
      .then(() => { renderSignalCategories(); renderSignalPairs(); })
      .catch(e => {
        const el = $('signalCats');
        if (el) el.innerHTML = `<div class="error">⚠ ${e.message}</div>`;
      });
    return;
  }

  catsEl.innerHTML = Object.entries(signalAssets).map(([k, v]) =>
    `<button class="sig-cat${k===signalCategory?' active':''}" data-cat="${k}">${CATEGORY_ICONS[k] || ''} ${v.label}</button>`
  ).join('');
}

function renderSignalPairs() {
  const sel = $('signalPair');
  if (!sel || !signalAssets) return;
  const cat = signalAssets[signalCategory];
  sel.innerHTML = (cat && cat.pairs ? cat.pairs : []).map(p => `<option value="${p}">${p}</option>`).join('');
}

function renderSignal(d) {
  const hasSignal = d.signal === true;
  const direction = d.direction || 'WAIT';
  const isBuy = direction.includes('КУПИТЬ') || direction.includes('ПОКУПКА') || direction.includes('BUY');
  const isSell = direction.includes('ПРОДАТЬ') || direction.includes('ПРОДАЖА') || direction.includes('SELL');
  const cls = hasSignal ? (isBuy ? '' : isSell ? 'badge-sell' : 'badge-wait') : 'badge-wait';
  const label = hasSignal
    ? (isBuy ? '📈 КУПИТЬ' : isSell ? '📉 ПРОДАТЬ' : `⏸ ${direction}`)
    : '⏸ НЕ ТОРГОВАТЬ';
  const conf = d.confidence || 0;

  let html = `<div class="result"><div class="badge ${cls}">${label}</div>`;

  // Главная строка: актив + время
  if (hasSignal) {
    const duration = d.trade_duration || d.timeframe || '—';
    const exch = (d.exchanges && d.exchanges.length) ? d.exchanges.join(' + ') : '';
    html += `<div class="signal-main">
      <div class="signal-main-pair">${d.pair || '—'}</div>
      <div class="signal-main-dur">⏱ ${duration}</div>
      ${exch ? `<div class="signal-main-exch">📡 ${exch}</div>` : ''}
    </div>`;

    html += `
      <div class="r-line"><span class="r-label">ВХОД</span><span class="r-val">${fmt(d.entry_price)}</span></div>
      <div class="r-line"><span class="r-label">СТОП-ЛОСС</span><span class="r-val red">${fmt(d.stop_loss)}</span></div>
      <div class="r-line"><span class="r-label">ТЕЙК-ПРОФИТ 1</span><span class="r-val green">${fmt(d.take_profit_1)}</span></div>
      ${d.take_profit_2 ? `<div class="r-line"><span class="r-label">ТЕЙК-ПРОФИТ 2</span><span class="r-val green">${fmt(d.take_profit_2)}</span></div>` : ''}
      <div class="signal-conf-row">
        <div class="signal-conf-block">
          <span class="signal-conf-label">УВЕРЕННОСТЬ</span>
          <span class="signal-conf-val ${conf >= 70 ? 'green' : conf >= 50 ? 'yellow' : 'red'}">${conf}%</span>
        </div>
        ${d.risk_reward ? `<div class="signal-conf-block">
          <span class="signal-conf-label">R/R</span>
          <span class="signal-conf-val">${d.risk_reward}</span>
        </div>` : ''}
        ${d.confluence_score != null ? `<div class="signal-conf-block">
          <span class="signal-conf-label">КОНФЛЮЭНС</span>
          <span class="signal-conf-val">${d.confluence_score}/8</span>
        </div>` : ''}
      </div>`;
  } else {
    html += `<div class="reasoning">${d.reasoning || 'Нет đủчного сигнала. Рынок неопределённый.'}</div>`;
  }

  // Конфлюэнс детали
  if (d.confluence_details && hasSignal) {
    html += '<div class="indicators-panel"><div class="ind-title">📊 КОНФЛЮЭНС</div>';
    for (const [k, v] of Object.entries(d.confluence_details)) {
      html += `<div class="ind-item"><span class="ind-name">${k}</span><span class="ind-val">${v}</span></div>`;
    }
    html += '</div>';
  }

  // Ключевые уровни
  if (d.key_levels && hasSignal) {
    html += '<div class="levels-panel"><div class="ind-title">🎯 УРОВНИ</div>';
    if (d.key_levels.support && d.key_levels.support.length) {
      html += `<div class="level-row"><span class="level-label">Поддержка:</span><span class="level-val green">${d.key_levels.support.map(v => fmt(v)).join(' / ')}</span></div>`;
    }
    if (d.key_levels.resistance && d.key_levels.resistance.length) {
      html += `<div class="level-row"><span class="level-label">Сопротивление:</span><span class="level-val red">${d.key_levels.resistance.map(v => fmt(v)).join(' / ')}</span></div>`;
    }
    html += '</div>';
  }

  // Индикаторы
  const ind = d.indicators;
  if (ind) {
    html += '<div class="indicators-panel"><div class="ind-title">📊 ИНДИКАТОРЫ</div>';
    if (ind.rsi != null) html += `<div class="ind-item"><span class="ind-name">RSI(14)</span><span class="ind-val ${ind.rsi > 70 ? 'red' : ind.rsi < 30 ? 'green' : ''}">${ind.rsi}</span></div>`;
    if (ind.stoch_k != null) html += `<div class="ind-item"><span class="ind-name">Stochastic K</span><span class="ind-val">${ind.stoch_k}</span></div>`;
    if (ind.adx != null) html += `<div class="ind-item"><span class="ind-name">ADX(14)</span><span class="ind-val">${ind.adx}</span></div>`;
    if (ind.bb_position != null) html += `<div class="ind-item"><span class="ind-name">BB Position</span><span class="ind-val">${ind.bb_position}%</span></div>`;
    if (ind.atr != null) html += `<div class="ind-item"><span class="ind-name">ATR(14)</span><span class="ind-val">${ind.atr}</span></div>`;
    if (ind.ema_trend) html += `<div class="ind-item"><span class="ind-name">EMA Trend</span><span class="ind-val">${ind.ema_trend}</span></div>`;
    if (ind.macd_hist != null) html += `<div class="ind-item"><span class="ind-name">MACD Hist</span><span class="ind-val ${ind.macd_hist > 0 ? 'green' : 'red'}">${ind.macd_hist > 0 ? '+' : ''}${ind.macd_hist}</span></div>`;
    if (ind.supertrend) html += `<div class="ind-item"><span class="ind-name">SuperTrend</span><span class="ind-val ${ind.supertrend === 'UP' ? 'green' : 'red'}">${ind.supertrend}</span></div>`;
    if (ind.confluence != null) html += `<div class="ind-item"><span class="ind-name">Confluence</span><span class="ind-val ${ind.confluence > 60 ? 'green' : ind.confluence < 40 ? 'red' : ''}">${ind.confluence}%</span></div>`;
    html += '</div>';
  }

  // Рассуждение
  if (d.reasoning) html += `<div class="reasoning">${d.reasoning}</div>`;

  // Отмена сигнала
  if (d.invalidation) html += `<div class="warnings"><div class="warn">🚫 Отмена: ${d.invalidation}</div></div>`;

  // Предупреждения
  (d.warnings || []).forEach(w => { html += `<div class="warnings"><div class="warn">⚠ ${w}</div></div>`; });

  html += '</div>';
  return html;
}

// ════════════ РЕКОМЕНДАЦИИ ════════════
function recommendTab() {
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> РЕКОМЕНДАЦИИ</div><div class="panel-body">
      <select id="catSelect">
        <option value="crypto">Криптовалюты</option>
        <option value="stocks">Акции</option>
        <option value="nft">NFT</option>
      </select>
      <input class="input" id="recQuery" placeholder="Монеты через запятую: ETH, SOL, AVAX или оставьте пустым для ТОП-3">
      <button class="btn" id="recBtn">▶ ПОЛУЧИТЬ РЕКОМЕНДАЦИЮ</button>
    </div></div>
    <div id="result"></div>`;
  $('recBtn').addEventListener('click', async () => {
    showLoadingIn('result');
    try {
      const d = await api('/api/recommend', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category: $('catSelect').value, query: $('recQuery').value })
      });
      $('result').innerHTML = renderRecommendations(d);
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${e.message}</div>`; }
  });
}

function renderRecommendations(d) {
  const recs = d.recommendations || [];
  if (!recs.length) {
    const single = renderSingleRecommend(d);
    if (single) return single;
    return '<div class="result"><div class="reasoning">Нет данных для рекомендаций</div></div>';
  }

  let html = '<div class="result">';
  html += `<div class="badge">💡 РЕКОМЕНДАЦИИ (${recs.length})</div>`;
  if (d.overall_rationale) html += `<div class="info">${d.overall_rationale}</div>`;

  recs.forEach((r, idx) => {
    const conf = r.probability || r.confidence || 0;
    const riskColors = { 'Низкий': 'var(--green)', 'Средний': 'var(--yellow)', 'Высокий': 'var(--red)' };
    const riskColor = riskColors[r.risk_level] || 'var(--dim)';

    html += `<div class="rec-card">
      <div class="rec-header">
        <span class="rec-num">#${idx + 1}</span>
        <span class="rec-asset">${r.asset || '—'}</span>
        <span class="rec-rank" style="color:${riskColor}">Risk: ${r.risk_level || '—'}</span>
      </div>`;

    if (r.current_price) html += `<div class="r-line"><span class="r-label">ЦЕНА</span><span class="r-val">${fmt(r.current_price)}</span></div>`;
    if (r.week_growth_percent != null) {
      html += `
        <div class="r-line"><span class="r-label">НЕДЕЛЯ</span><span class="r-val">+${r.week_growth_percent}% → ${fmt(r.week_target_price)}</span></div>
        <div class="r-line"><span class="r-label">МЕСЯЦ</span><span class="r-val">+${r.month_growth_percent}% → ${fmt(r.month_target_price)}</span></div>
        <div class="r-line"><span class="r-label">ГОД</span><span class="r-val">+${r.year_growth_percent}% → ${fmt(r.year_target_price)}</span></div>`;
    }
    html += `<div class="r-line"><span class="r-label">УВЕРЕННОСТЬ</span><span class="r-val">${conf}%</span></div>`;
    if (r.rationale) html += `<div class="reasoning">${r.rationale}</div>`;
    html += '</div>';
  });

  if ((d.sources || []).length) html += `<div class="sources">📰 ${d.sources.join('<br>📰 ')}</div>`;
  html += '</div>';
  return html;
}

function renderSingleRecommend(d) {
  if (!d.asset && d.confidence === 0) return null;
  const conf = d.probability || d.confidence || 0;
  let html = `<div class="result"><div class="badge">💡 РЕКОМЕНДАЦИЯ</div>`;
  html += `<div class="r-line"><span class="r-label">АКТИВ</span><span class="r-val">${d.asset || '—'}</span></div>`;
  if (d.current_price) html += `<div class="r-line"><span class="r-label">ЦЕНА</span><span class="r-val">${fmt(d.current_price)}</span></div>`;
  if (d.week_growth_percent != null) {
    html += `
      <div class="r-line"><span class="r-label">НЕДЕЛЯ</span><span class="r-val">+${d.week_growth_percent}% (${fmt(d.week_target_price)})</span></div>
      <div class="r-line"><span class="r-label">МЕСЯЦ</span><span class="r-val">+${d.month_growth_percent}% (${fmt(d.month_target_price)})</span></div>
      <div class="r-line"><span class="r-label">ГОД</span><span class="r-val">+${d.year_growth_percent}% (${fmt(d.year_target_price)})</span></div>`;
  }
  html += `<div class="r-line"><span class="r-label">ВЕРОЯТНОСТЬ</span><span class="r-val">${conf}%</span></div>`;
  html += `<div class="reasoning">${d.rationale || d.overall_rationale || '—'}</div>`;
  if ((d.sources || []).length) html += `<div class="sources">📰 ${d.sources.join('<br>📰 ')}</div>`;
  html += '</div>';
  return html;
}

// ════════════ КОНСУЛЬТАНТ ════════════
function consultTab() {
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ТОРГОВЫЙ КОНСУЛЬТАНТ</div><div class="panel-body">
      <textarea id="qInput" placeholder="Вопрос: Какой индикатор лучше для скальпинга на 5-минутках?"></textarea>
      <button class="btn" id="qBtn">▶ СПРОСИТЬ</button>
    </div></div>
    <div id="result"></div>`;
  $('qBtn').addEventListener('click', async () => {
    const q = $('qInput').value.trim();
    if (!q) return;
    showLoadingIn('result');
    try {
      const d = await api('/api/consult', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: q })
      });
      $('result').innerHTML = `<div class="result"><div class="reasoning">${d.answer || '—'}</div></div>`;
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${e.message}</div>`; }
  });
}

// ════════════ ЗНАНИЯ ════════════
function knowledgeTab() {
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ДОБАВИТЬ В БАЗУ</div><div class="panel-body">
      <input class="input" id="urlInput" placeholder="Ссылка на статью (URL)">
      <input class="input" id="titleInput" placeholder="Название (авто из заголовка страницы)">
      <button class="btn" id="urlBtn">📄 ДОБАВИТЬ URL</button>
      <input type="file" id="pdfInput" accept="application/pdf" hidden>
      <button class="btn" id="pdfBtn">📕 ЗАГРУЗИТЬ PDF</button>
      <button class="btn btn-danger" id="clearBtn">ОЧИСТИТЬ ВСЮ БАЗУ</button>
    </div></div>
    <div class="panel"><div class="panel-title" id="kbTitle">> МОЯ БАЗА ЗНАНИЙ</div><div class="panel-body" id="kbList" style="padding:0"></div></div>`;

  const load = async () => {
    try {
      const d = await api('/api/knowledge');
      const list = $('kbList');
      list.innerHTML = '';
      $('kbTitle').textContent = '> МОЯ БАЗА ЗНАНИЙ (' + d.items.length + ')';
      if (!d.items.length) { list.innerHTML = '<div class="kb-empty">База знаний пуста. Добавьте статью или PDF.</div>'; return; }
      d.items.forEach(it => {
        const row = el('div', 'kb-card');
        const title = it.title || it.source || 'Без названия';
        const isUrl = it.source && it.source.startsWith('http');
        const preview = it.preview ? `<div class="kb-preview">${it.preview}...</div>` : '';
        row.innerHTML = `
          <div class="kb-card-header">
            <div class="kb-card-title">${isUrl ? '📄' : '📕'} ${title}</div>
            <div class="kb-card-meta">${it.chunk_count || 1} фр. · ${(it.added_at || '').slice(0, 10)}</div>
          </div>
          ${preview}
          <div class="kb-card-actions">
            ${isUrl ? `<a href="${it.source}" target="_blank" class="kb-link">Открыть →</a>` : ''}
            <button class="kb-del-btn" data-id="${it.id}">✕ Удалить</button>
          </div>`;
        row.querySelector('.kb-del-btn').addEventListener('click', async (e) => {
          e.stopPropagation();
          if (!confirm('Удалить "' + title + '"?')) return;
          await api('/api/knowledge/' + it.id, { method: 'DELETE' });
          load();
        });
        list.appendChild(row);
      });
    } catch (e) { $('kbList').innerHTML = `<div class="error">${e.message}</div>`; }
  };
  load();

  $('urlBtn').addEventListener('click', async () => {
    const url = $('urlInput').value.trim();
    if (!url) return;
    const title = $('titleInput').value.trim();
    try {
      const res = await api('/api/knowledge/url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, title })
      });
      $('urlInput').value = '';
      $('titleInput').value = '';
      load();
    } catch (e) { alert(e.message); }
  });

  $('pdfBtn').addEventListener('click', () => $('pdfInput').click());
  $('pdfInput').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    try { await api('/api/knowledge/pdf', { method: 'POST', body: fd }); load(); }
    catch (err) { alert(err.message); }
  });

  $('clearBtn').addEventListener('click', async () => {
    if (!confirm('Очистить всю базу знаний?')) return;
    await api('/api/knowledge/clear', { method: 'POST' });
    knowledgeTab();
  });
}

// ════════════ ИСТОРИЯ ════════════
function historyTab() {
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ИСТОРИЯ</div>
      <div class="panel-body">
        <button class="btn btn-danger" id="clearHistBtn" style="margin-bottom:8px">ОЧИСТИТЬ ИСТОРИЮ</button>
      </div>
      <div class="panel-body" id="histList" style="padding:0"></div>
    </div>`;

  $('clearHistBtn').addEventListener('click', async () => {
    if (!confirm('Очистить всю историю?')) return;
    await api('/api/history/clear', { method: 'POST' });
    historyTab();
  });

  api('/api/history').then(d => {
    const list = $('histList');
    if (!d.items.length) { list.innerHTML = '<div class="kb-empty">История пуста</div>'; return; }
    d.items.forEach(it => {
      let summary = '✓';
      try {
        const j = JSON.parse(it.response);
        summary = j.decision || j.asset || '✓';
        if (j.confidence != null) summary += ' ' + j.confidence + '%';
      } catch (e) {}
      const row = el('div', 'hist-row', `<span class="hist-type">${it.type}</span><span style="flex:1;margin:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${it.query || ''}</span><span class="hist-result">${summary}</span>`);
      const detail = el('div', 'hist-detail', JSON.stringify(JSON.parse(it.response || '{}'), null, 2));
      row.addEventListener('click', () => {
        detail.classList.toggle('open');
        if (detail.classList.contains('open') && detail.parentNode !== list) list.appendChild(detail);
        else if (!detail.classList.contains('open') && detail.parentNode === list) list.removeChild(detail);
      });
      list.appendChild(row);
      list.appendChild(detail);
    });
  }).catch(e => $('histList').innerHTML = `<div class="error">${e.message}</div>`);
}

const renderers = { chart: chartTab, signals: signalsTab, recommend: recommendTab, consult: consultTab, knowledge: knowledgeTab, history: historyTab };

navBtns.forEach(b => b.addEventListener('click', () => switchTab(b.dataset.tab)));
switchTab('chart');
