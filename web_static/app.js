/* ═══════════════════════════════════════════════════════════
   TradeSphere Web — фронтенд
   ═══════════════════════════════════════════════════════════ */

const content = document.getElementById('content');
const navBtns = document.querySelectorAll('.nav-btn');
const nav = document.getElementById('nav');
const navToggle = document.getElementById('navToggle');
const navCurrent = document.getElementById('navCurrent');
const navOverlay = document.getElementById('navOverlay');
const navClose = document.getElementById('navClose');
const $ = (id) => document.getElementById(id);

const TAB_LABELS = {
  chart: 'АНАЛИЗ',
  compare: 'СРАВНЕНИЕ',
  signals: 'СИГНАЛЫ',
  subscription: 'ПОДПИСКА',
  recommend: 'ПРОГНОЗ',
  consult: 'КОНСУЛЬТАНТ',
  knowledge: 'ЗНАНИЯ',
  calculator: 'КАЛЬКУЛЯТОР',
  settings: 'БИРЖИ',
  help: 'ПОМОЩЬ',
};

let userPlan = 'free';
let hasSubscription = false;
let subscription = null;
let isAuthenticated = false;
let authRequired = true;
let account = null;
let currentTab = 'chart';
let keyModalShown = false;
let deferredInstallPrompt = null;

function updatePlanBadge() {
  const badge = $('planBadge');
  if (!badge) return;
  if (!hasSubscription) {
    badge.hidden = true;
    return;
  }
  badge.hidden = false;
  badge.textContent = (subscription && (subscription.plan_name || subscription.plan))
    ? String(subscription.plan_name || subscription.plan).toUpperCase()
    : 'PRO';
}

async function loadPlan() {
  try {
    const p = await api('/api/plan');
    userPlan = p.plan || 'free';
    isAuthenticated = Boolean(p.authenticated);
    authRequired = p.auth_required !== false;
    account = p.account || null;
    hasSubscription = Boolean(p.full_access);
    subscription = p.subscription || null;
  } catch (e) {
    userPlan = 'free';
    isAuthenticated = false;
    authRequired = true;
    account = null;
    hasSubscription = false;
    subscription = null;
  }
  updatePlanBadge();
}

function registerServiceWorker() {
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

function setupPwa() {
  registerServiceWorker();
  const isStandalone = window.matchMedia('(display-mode: standalone)').matches
    || window.navigator.standalone === true;
  document.querySelectorAll('[data-install-app]').forEach((btn) => {
    if (isStandalone) btn.hidden = true;
    btn.addEventListener('click', installApp);
  });
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
  });
  window.addEventListener('appinstalled', () => {
    deferredInstallPrompt = null;
    document.querySelectorAll('[data-install-app]').forEach((btn) => {
      btn.hidden = true;
    });
  });
}

async function installApp() {
  if (deferredInstallPrompt) {
    deferredInstallPrompt.prompt();
    try {
      await deferredInstallPrompt.userChoice;
    } catch (e) {}
    deferredInstallPrompt = null;
    return;
  }
  const isWindows = /windows|win32|win64/i.test(navigator.userAgent);
  if (isWindows) {
    window.location.href = '/download/windows';
    return;
  }
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const message = isIos
    ? 'В Safari нажмите «Поделиться» → «На экран “Домой”», чтобы установить TradeSphere.'
    : 'Откройте меню браузера и выберите «Установить приложение» или «Добавить на главный экран».';
  window.alert(message);
}

function proLock(title, text) {
  return `<div class="panel"><div class="panel-title">🔒 ${title}</div><div class="panel-body">
    <div class="settings-intro">${text}</div>
    <div class="settings-intro">Доступно в тарифах <b>PRO</b> и <b>PREMIUM</b>. <a href="/#pricing" style="color:var(--green)">Оформить подписку</a>.</div>
  </div></div>`;
}

function premiumLock(title, text) {
  return `<div class="panel"><div class="panel-title">🔒 ${title}</div><div class="panel-body">
    <div class="settings-intro">${text}</div>
    <div class="settings-intro">Доступно в тарифе <b>PREMIUM</b>. <a href="/#pricing" style="color:var(--green)">Оформить подписку</a>.</div>
  </div></div>`;
}

function renderAuthGate(message = '') {
  const nextUrl = encodeURIComponent(location.pathname + location.search);
  navBtns.forEach(b => b.classList.remove('active'));
  if (navCurrent) navCurrent.textContent = 'АККАУНТ';
  content.innerHTML = `
    <div class="panel sub-gate">
      <div class="panel-title">🔐 ВХОД В TRADESPHERE</div>
      <div class="panel-body">
        <div class="sub-lead">
          Войдите в аккаунт или зарегистрируйтесь. Аккаунт хранит подписку
          и открывает терминал на любом устройстве.
        </div>
        <div class="sub-error${message ? ' show' : ''}" id="subError">${esc(message)}</div>
        <a class="btn" href="/auth?next=${nextUrl}" style="text-decoration:none;display:block;text-align:center">ВОЙТИ</a>
        <a class="btn" href="/auth?mode=register&next=${nextUrl}" style="text-decoration:none;display:block;text-align:center">ЗАРЕГИСТРИРОВАТЬСЯ</a>
        <div class="sub-note">
          После регистрации активируйте ключ подписки. Сайт и описание доступны без входа.
        </div>
      </div>
    </div>`;
}

async function logoutAccount() {
  try {
    await api('/api/auth/logout', { method: 'POST' });
  } catch (e) {}
  hasSubscription = false;
  isAuthenticated = false;
  account = null;
  subscription = null;
  userPlan = 'free';
  updatePlanBadge();
  renderAuthGate('');
}

function renderSubscriptionGate(message = '') {
  const activePlan = hasSubscription && subscription ? subscription : null;
  const planLabel = activePlan
    ? String(activePlan.plan_name || activePlan.plan || '').toUpperCase()
    : '';
  const expiresLabel = activePlan && activePlan.expires_at_iso
    ? String(activePlan.expires_at_iso).slice(0, 10)
    : '';
  const usageLabel = activePlan && activePlan.limit != null
    ? `${activePlan.used || 0} / ${activePlan.limit} AI сегодня`
    : '';
  const paymentState = new URLSearchParams(location.search).get('payment');
  if (!message && paymentState === 'success') {
    message = 'Оплата получена. Подтверждаем платёж — это может занять несколько секунд.';
  } else if (!message && paymentState === 'cancel') {
    message = 'Оплата отменена. Можно попробовать другой способ.';
  }
  navBtns.forEach(b => b.classList.remove('active'));
  if (navCurrent) navCurrent.textContent = 'ПОДПИСКА';
  content.innerHTML = `
    <div class="panel sub-gate">
      <div class="panel-title">${activePlan ? '💳 ПОДПИСКА И ОПЛАТА' : '🔒 ДОСТУП ПО ПОДПИСКЕ'}</div>
      <div class="panel-body">
        <div class="sub-lead">
          ${activePlan
            ? `Тариф <b style="color:var(--green)">${esc(planLabel)}</b> активен до ${esc(expiresLabel)}. ${esc(usageLabel)}. Можно продлить подписку или сменить тариф.`
            : 'Терминал TradeSphere работает по подписке. Выберите тариф и способ оплаты или активируйте ключ доступа.'}
        </div>
        ${account ? `<div class="sub-account">
          Вы вошли как <b>${esc(account.email)}</b>
          <button class="sub-logout" id="subLogout" type="button">Выйти</button>
        </div>` : ''}
        <div class="sub-plans">
          <button class="sub-plan" type="button" data-pay-plan="pro">
            <b>PRO</b>
            <span>990 ₽ / мес</span>
            <small>30 AI-запросов в день</small>
          </button>
          <button class="sub-plan sub-plan-featured" type="button" data-pay-plan="premium">
            <b>PREMIUM</b>
            <span>2 490 ₽ / мес</span>
            <small>100 AI-запросов + все разделы</small>
          </button>
        </div>
        <div class="pay-box">
          <div class="pay-title" id="payTitle">ВЫБЕРИТЕ ТАРИФ — ПОКАЖЕМ СПОСОБЫ ОПЛАТЫ</div>
          <div class="pay-step" id="payStep" hidden>
            <div class="pay-providers" id="payProviders"></div>
            <div class="sub-note" id="payNote">Способы оплаты: карты, СБП, кошельки.</div>
          </div>
          <div class="sub-error" id="payError"></div>
        </div>

        <form id="subKeyForm" class="sub-form">
          <label class="tf-label" for="subKeyInput">ИЛИ АКТИВИРУЙТЕ КЛЮЧ</label>
          <input class="input" id="subKeyInput" placeholder="TS-XXXX-XXXX-XXXX-XXXX" autocomplete="off" spellcheck="false" required>
          <button class="btn" id="subKeySubmit" type="submit">АКТИВИРОВАТЬ КЛЮЧ</button>
        </form>
        <div class="sub-error${message ? ' show' : ''}" id="subError">${esc(message)}</div>
        <a class="btn" href="/#pricing" style="text-decoration:none;display:block;text-align:center">ОФОРМИТЬ ЗАЯВКУ</a>
        <div class="sub-note">Оплата подтверждается автоматически. Ключ доступа — альтернативный способ активации.</div>
      </div>
    </div>`;
  const logout = $('subLogout');
  if (logout) logout.addEventListener('click', logoutAccount);
  const form = $('subKeyForm');
  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const input = $('subKeyInput');
      const button = $('subKeySubmit');
      const errorBox = $('subError');
      const key = input ? input.value.trim() : '';
      if (!key) return;
      if (button) button.disabled = true;
      if (errorBox) {
        errorBox.textContent = '';
        errorBox.classList.remove('show');
      }
      try {
        const result = await api('/api/subscription/activate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ key }),
        });
        hasSubscription = true;
        subscription = result;
        userPlan = result.plan || 'pro';
        updatePlanBadge();
        await loadPlan();
        switchTab(currentTab || 'chart');
      } catch (e) {
        if (errorBox) {
          errorBox.textContent = e.message;
          errorBox.classList.add('show');
        }
        if (button) button.disabled = false;
      }
    });
  }
  setupPayments();
  if (paymentState === 'success') startPaymentPolling();
}

async function setupPayments() {
  const box = $('payProviders');
  const note = $('payNote');
  const errorBox = $('payError');
  const step = $('payStep');
  const title = $('payTitle');
  const planButtons = Array.from(document.querySelectorAll('[data-pay-plan]'));
  if (!box || !planButtons.length) return;

  const payIcons = { yookassa: 'Ю', sbp: 'СБП', robokassa: 'R', cloudpayments: 'CP', payeer: 'P', freekassa: 'FK' };
  let selectedPlan = new URLSearchParams(location.search).get('plan');
  if (!['pro', 'premium'].includes(selectedPlan)) selectedPlan = null;
  let providersCache = null;

  async function loadProviders() {
    if (providersCache) return providersCache;
    const data = await api('/api/payments/providers');
    providersCache = {
      available: data.providers || [],
      supported: data.supported || data.providers || [],
    };
    return providersCache;
  }

  async function choosePlan(plan) {
    selectedPlan = plan;
    planButtons.forEach((button) => {
      button.classList.toggle('active', button.dataset.payPlan === plan);
    });
    if (step) step.hidden = false;
    if (title) {
      title.textContent = 'ТАРИФ ' + plan.toUpperCase() + ' · ВЫБЕРИТЕ СПОСОБ ОПЛАТЫ';
    }
    if (errorBox) {
      errorBox.textContent = '';
      errorBox.classList.remove('show');
    }
    try {
      const providers = await loadProviders();
      const list = providers.supported.length
        ? providers.supported
        : providers.available;
      if (!list.length) {
        box.innerHTML = '';
        if (note) note.textContent = 'Онлайн-оплата пока не настроена. Оставьте заявку или активируйте ключ.';
        return;
      }
      if (note) {
        note.textContent = providers.available.length
          ? 'Способы оплаты: карты, СБП, кошельки.'
          : 'Платёжные системы добавлены, но ключи ещё не настроены в .env.';
      }
      box.innerHTML = list.map((provider) => `
        <button class="pay-btn pay-${esc(provider.id)}" type="button" ${provider.enabled ? `data-provider="${esc(provider.id)}"` : 'disabled'}>
          <span class="pay-icon">${esc(payIcons[provider.id] || provider.name.slice(0, 2))}</span>
          <span class="pay-text">
            <b>${esc(provider.name)}</b>
            <small>${provider.enabled ? esc(provider.methods) : 'не подключено'}</small>
          </span>
        </button>`).join('');
      box.querySelectorAll('[data-provider]').forEach((button) => {
        button.addEventListener('click', async () => {
          const provider = button.dataset.provider;
          if (errorBox) {
            errorBox.textContent = '';
            errorBox.classList.remove('show');
          }
          button.disabled = true;
          try {
            const result = await api('/api/payments/create', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ provider, plan: selectedPlan }),
            });
            if (!result.url) throw new Error('Платёжная система не вернула ссылку');
            window.location.href = result.url;
          } catch (e) {
            if (errorBox) {
              errorBox.textContent = e.message;
              errorBox.classList.add('show');
            }
            button.disabled = false;
          }
        });
      });
    } catch (e) {
      if (note) note.textContent = 'Не удалось загрузить способы оплаты.';
    }
  }

  planButtons.forEach((button) => {
    button.addEventListener('click', () => choosePlan(button.dataset.payPlan));
  });
  if (selectedPlan) choosePlan(selectedPlan);
}

async function maybeShowIssuedKey() {
  if (keyModalShown) return;
  try {
    const data = await api('/api/payments/key');
    if (!data || !data.key) return;
    keyModalShown = true;
    showIssuedKeyModal(data);
  } catch (e) {
    // 404 означает, что ключ уже показан или оплат не было.
  }
}

function showIssuedKeyModal(data) {
  const overlay = document.createElement('div');
  overlay.className = 'key-modal';
  overlay.innerHTML = `
    <div class="key-modal-card">
      <div class="key-modal-kicker">КЛЮЧ ДОСТУПА ВЫДАН</div>
      <h3>Подписка оформлена</h3>
      <p class="key-modal-lead">
        Сохраните ключ. Он показывается только один раз и привязан к вашему аккаунту.
      </p>
      <div class="key-value" id="issuedKeyValue">${esc(data.key)}</div>
      <div class="key-meta">Тариф: ${esc(String(data.plan || '').toUpperCase())} · оплата: ${esc(data.provider || '')}</div>
      <div class="key-actions">
        <button class="btn" type="button" id="copyIssuedKey">СКОПИРОВАТЬ</button>
        <button class="btn" type="button" id="downloadIssuedKey">СКАЧАТЬ</button>
        <button class="btn btn-danger" type="button" id="closeIssuedKey">Я СОХРАНИЛ</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  const copy = overlay.querySelector('#copyIssuedKey');
  const download = overlay.querySelector('#downloadIssuedKey');
  const closeBtn = overlay.querySelector('#closeIssuedKey');
  if (copy) {
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(data.key);
        copy.textContent = 'СКОПИРОВАНО';
      } catch (e) {
        window.prompt('Скопируйте ключ:', data.key);
      }
    });
  }
  if (download) {
    download.addEventListener('click', () => {
      const blob = new Blob(
        [`TradeSphere access key\n\n${data.key}\n\nТариф: ${data.plan}\n`],
        { type: 'text/plain;charset=utf-8' }
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'tradesphere-key.txt';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    });
  }
  if (closeBtn) closeBtn.addEventListener('click', close);
}

function startPaymentPolling() {
  if (window.__paymentPoll) return;
  let attempts = 0;
  window.__paymentPoll = setInterval(async () => {
    attempts += 1;
    await loadPlan();
    if (hasSubscription) {
      clearInterval(window.__paymentPoll);
      window.__paymentPoll = null;
      switchTab(currentTab || 'chart');
      maybeShowIssuedKey();
      return;
    }
    if (attempts >= 15) {
      clearInterval(window.__paymentPoll);
      window.__paymentPoll = null;
      const note = $('payNote');
      if (note) note.textContent = 'Платёж ещё обрабатывается. Обновите страницу через минуту.';
    }
  }, 4000);
}
const el = (tag, cls, html) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html) e.innerHTML = html;
  return e;
};

const fmt = (v) => v == null ? '—' : '$' + Number(v).toLocaleString('ru-RU', { maximumFractionDigits: Number(v) !== 0 && Math.abs(Number(v)) < 1 ? 8 : 2 });

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (ch) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[ch]));

// Блок сравнения цен на биржах (вызывается из renderAnalysis и renderSignal)
function priceRows(ep) {
  return Object.entries(ep.prices)
    .sort((a, b) => b[1] - a[1])
    .map(([name, p]) => {
      const sel = ep.selected && name === ep.selected;
      return `<div class="level-row">
        <span class="level-label">${sel ? '▶ ' : ''}${name}${sel ? ' (выбрана)' : ''}</span>
        <span class="level-val ${sel ? 'green' : ''}">${fmt(p)}</span>
      </div>`;
    }).join('');
}

function priceSummaryRows(ep) {
  const hot = Number(ep.diff_pct) > 0.05;
  return `
    <div class="level-row"><span class="level-label">Разница макс−мин</span><span class="level-val ${hot ? 'red' : 'green'}">${fmt(ep.diff_abs)} (${ep.diff_pct}%)</span></div>
    <div class="level-row"><span class="level-label">Средняя цена</span><span class="level-val">${fmt(ep.avg)}</span></div>
    ${ep.highest && ep.lowest ? `<div class="level-row"><span class="level-label">Дороже всего / дешевле</span><span class="level-val">${ep.highest} / ${ep.lowest}</span></div>` : ''}`;
}

function renderExchangePrices(ep, epPerp) {
  if (!ep && !epPerp) return '';
  let html = '';
  if (ep && ep.prices) {
    html += `<div class="levels-panel">
      <div class="ind-title">💱 СПОТ · ${ep.symbol || ''} (${ep.count} бирж)</div>
      ${priceRows(ep)}
      ${priceSummaryRows(ep)}
      <div class="level-row"><span class="level-label">Норма</span><span class="level-val">до 0.05%</span></div>
    </div>`;
  }
  if (epPerp && epPerp.prices) {
    html += `<div class="levels-panel">
      <div class="ind-title">📊 ПЕРПЕТУАЛ · ${epPerp.symbol || ''} (${epPerp.count} бирж) — как в терминале</div>
      ${priceRows(epPerp)}
      ${priceSummaryRows(epPerp)}
      <div class="level-row"><span class="level-label">Норма</span><span class="level-val">до 0.05%</span></div>
    </div>`;
  }
  // Basis выбранной биржи: перпетуал − спот (объясняет расхождение с терминалом)
  if (ep && epPerp && ep.selected
      && ep.prices[ep.selected] != null && epPerp.prices[ep.selected] != null) {
    const spotP = ep.prices[ep.selected];
    const perpP = epPerp.prices[ep.selected];
    const delta = perpP - spotP;
    const basis = (delta / spotP) * 100;
    html += `<div class="levels-panel">
      <div class="ind-title">Δ BASIS · ${ep.selected} (перпетуал − спот)</div>
      <div class="level-row"><span class="level-label">Расхождение</span><span class="level-val ${basis >= 0 ? 'green' : 'red'}">${fmt(delta)} (${basis.toFixed(4)}%)</span></div>
      <div class="level-row"><span class="level-label">Спот</span><span class="level-val">${fmt(spotP)}</span></div>
      <div class="level-row"><span class="level-label">Перпетуал</span><span class="level-val">${fmt(perpP)}</span></div>
      <div class="level-row"><span class="level-label">Пояснение</span><span class="level-val">контракт всегда чуть выше/ниже спота — это норма</span></div>
    </div>`;
  }
  return html;
}

async function api(path, opts = {}) {
  const headers = new Headers(opts.headers || {});
  const res = await fetch(path, { ...opts, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    if (res.status === 401) {
      isAuthenticated = false;
      account = null;
      hasSubscription = false;
      subscription = null;
      userPlan = 'free';
      updatePlanBadge();
      renderAuthGate(err.detail || 'Войдите или зарегистрируйтесь');
      const e = new Error(err.detail || 'Войдите или зарегистрируйтесь');
      e.authRequired = true;
      throw e;
    }
    if (res.status === 402) {
      hasSubscription = false;
      subscription = null;
      userPlan = 'free';
      updatePlanBadge();
      renderSubscriptionGate(err.detail || 'Требуется активная подписка');
      const e = new Error(err.detail || 'Требуется активная подписка');
      e.subscriptionRequired = true;
      throw e;
    }
    throw new Error(err.detail || 'Ошибка сервера');
  }
  return res.json();
}

async function initAccess() {
  setupPwa();
  await loadPlan();
  if (authRequired && !isAuthenticated) {
    renderAuthGate();
    return false;
  }
  if (!hasSubscription) {
    renderSubscriptionGate();
    return false;
  }
  return true;
}

const loadingHtml = '<div class="loading"><div class="spinner"></div>DeepSeek анализирует...<div class="loading-hint">обычно 5–20 секунд · <span class="loading-timer">0 с</span></div></div>';

function showLoadingIn(resultId) {
  const r = $(resultId);
  if (!r) return;
  r.innerHTML = loadingHtml;
  clearInterval(window.__loadingTimer);
  const started = Date.now();
  window.__loadingTimer = setInterval(() => {
    if (!r.querySelector('.loading')) {
      clearInterval(window.__loadingTimer);
      return;
    }
    const timer = r.querySelector('.loading-timer');
    if (timer) timer.textContent = Math.floor((Date.now() - started) / 1000) + ' с';
  }, 1000);
}

function openNav() {
  if (!nav) return;
  nav.classList.add('open');
  if (navOverlay) navOverlay.classList.add('open');
  if (navToggle) {
    navToggle.setAttribute('aria-expanded', 'true');
    navToggle.setAttribute('aria-label', 'Закрыть меню');
  }
  document.body.classList.add('nav-open');
}

function closeNav() {
  if (!nav) return;
  nav.classList.remove('open');
  if (navOverlay) navOverlay.classList.remove('open');
  if (navToggle) {
    navToggle.setAttribute('aria-expanded', 'false');
    navToggle.setAttribute('aria-label', 'Открыть меню');
  }
  document.body.classList.remove('nav-open');
}

function switchTab(tab) {
  if (authRequired && !isAuthenticated) {
    renderAuthGate();
    closeNav();
    return;
  }
  if (!hasSubscription) {
    renderSubscriptionGate();
    closeNav();
    return;
  }
  if (!renderers[tab]) tab = 'chart';
  currentTab = tab;
  navBtns.forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  if (navCurrent) navCurrent.textContent = TAB_LABELS[tab] || tab.toUpperCase();
  closeNav();
  renderers[tab]();
}

if (navToggle && nav) {
  navToggle.addEventListener('click', () => {
    if (nav.classList.contains('open')) closeNav();
    else openNav();
  });
}

if (navOverlay) navOverlay.addEventListener('click', closeNav);
if (navClose) navClose.addEventListener('click', closeNav);

document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') closeNav();
});

// ════════════ АНАЛИЗ ════════════
const EXCHANGES = [
  { v: 'auto',        t: 'Авто' },
  { v: 'binance',     t: 'Binance' },
  { v: 'bybit',       t: 'Bybit' },
  { v: 'okx',         t: 'OKX' },
  { v: 'bitget',      t: 'Bitget' },
  { v: 'kucoin',      t: 'KuCoin' },
  { v: 'gate',        t: 'Gate.io' },
  { v: 'htx',         t: 'HTX' },
  { v: 'bitmex',      t: 'BitMEX' },
  { v: 'mt5',         t: 'MetaTrader 5' },
  { v: 'mt4',         t: 'MetaTrader 4' },
  { v: 'tradingview', t: 'TradingView' },
  { v: 'deriv',       t: 'Deriv' },
  { v: 'pocket',      t: 'Pocket Option' },
  { v: 'quotex',      t: 'Quotex' },
  { v: 'olymp',       t: 'Olymp Trade' },
  { v: 'binomo',      t: 'Binomo' },
  { v: 'other',       t: 'Другое' },
];

function chartTab() {
  const savedEx = localStorage.getItem('ts_exchange') || 'auto';
  const exOpts = EXCHANGES.map(e =>
    `<option value="${e.v}"${e.v === savedEx ? ' selected' : ''}>${e.t}</option>`).join('');

  content.innerHTML = `
    <div class="panel"><div class="panel-title">> АНАЛИЗ ГРАФИКА</div><div class="panel-body">
      <div class="upload-zone" id="dropZone">
        <div id="dropText"><span class="up-icon">📷</span><br>Нажмите, чтобы выбрать скриншот</div>
      </div>
      <input type="file" id="fileInput" accept="image/*" hidden>
      <div class="signal-form">
        <div class="signal-field" style="flex:1">
          <label class="tf-label">БИРЖА / ПЛАТФОРМА:</label>
          <select id="exchangeSelect">${exOpts}</select>
        </div>
        <div class="signal-field" style="flex:1">
          <label class="tf-label">ТАЙМФРЕЙМ:</label>
          <select id="tfSelect">
            <option value="Авто">Авто</option>
            <option value="S5">S5</option>
            <option value="S10">S10</option>
            <option value="S15">S15</option>
            <option value="S30">S30</option>
            <option value="M1">M1</option>
            <option value="M5">M5</option>
            <option value="M15">M15</option>
            <option value="M30">M30</option>
            <option value="H1">H1</option>
            <option value="H4">H4</option>
            <option value="D1">D1</option>
          </select>
        </div>
      </div>
      <input class="input" id="prefsInput" placeholder="Пожелания: актив (BTC, EURUSD...), скальпинг, трендовые индикаторы...">
      <label class="check"><input type="checkbox" id="useKb" checked> Использовать знания</label>
      <button class="btn" id="analyzeBtn">▶ ЗАПУСТИТЬ АНАЛИЗ</button>
    </div></div>
    <div id="result"></div>`;

  let selectedFile = null;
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

  $('exchangeSelect').addEventListener('change', (e) => {
    localStorage.setItem('ts_exchange', e.target.value);
  });

  $('analyzeBtn').addEventListener('click', async () => {
    if (!selectedFile) {
      $('result').innerHTML = '<div class="error">⚠ Выберите скриншот</div>';
      return;
    }
    showLoadingIn('result');
    const fd = new FormData();
    fd.append('image', selectedFile);
    fd.append('timeframe', $('tfSelect').value);
    fd.append('exchange', $('exchangeSelect').value);
    fd.append('use_knowledge', $('useKb').checked);
    fd.append('preferences', $('prefsInput').value);
    try {
      const d = await api('/api/analyze-chart', { method: 'POST', body: fd });
      $('result').innerHTML = renderAnalysis(d);
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${esc(e.message)}</div>`; }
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
  if (d.exchange) info.push(`🖥 Биржа: ${esc(d.exchange)}`);
  if (inds.length) info.push('📊 Индикаторы: ' + inds.map(i => `${esc(i.name)} ${esc(i.parameters || '')}`).join(', '));
  if (d.timeframe) info.push(`⏱ Таймфрейм: ${esc(d.timeframe)}`);
  if (d.position_size_percent) info.push(`💰 Размер позиции: ${esc(d.position_size_percent)}% депозита`);
  if (dur) info.push(`🕐 Сделка: ~${esc(dur)} мин`);
  if (kUsed) info.push('📚 Использованы ваши знания');

  let html = `<div class="result"><div class="badge ${cls}">${label}</div>`;
  if (info.length) html += `<div class="info">${info.join('\n')}</div>`;

  if (dec !== 'WAIT') {
    html += `
      <div class="r-line"><span class="r-label">АКТИВ</span><span class="r-val">${esc(d.asset || '—')}</span></div>
      <div class="r-line"><span class="r-label">ВХОД</span><span class="r-val">${fmt(d.entry_price)}</span></div>
      <div class="r-line"><span class="r-label">СТОП</span><span class="r-val red">${fmt(d.stop_loss)}</span></div>
      <div class="r-line"><span class="r-label">ТЕЙКИ</span><span class="r-val">${(d.take_profits || []).map(fmt).join(' / ') || '—'}</span></div>
      <div class="r-line"><span class="r-label">ВЕРОЯТНОСТЬ</span><span class="r-val">${esc(conf)}%</span></div>
      ${d.risk_reward ? `<div class="r-line"><span class="r-label">R/R</span><span class="r-val">${esc(d.risk_reward)}</span></div>` : ''}
      ${d.strategy_used ? `<div class="r-line"><span class="r-label">СТРАТЕГИЯ</span><span class="r-val">${esc(d.strategy_used)}</span></div>` : ''}
      ${d.invalidation ? `<div class="r-line"><span class="r-label">ОТМЕНА</span><span class="r-val red">${esc(d.invalidation)}</span></div>` : ''}`;
  }

  // Бинарные опционы: экспайр / выплата
  if (d.binary_setup) {
    const b = d.binary_setup;
    html += `<div class="info">🎯 БИНАРНЫЕ ОПЦИОНЫ\n` +
      [b.expiry_minutes ? `Экспайр: ${esc(b.expiry_minutes)} мин` : null,
       b.payout_percent ? `Выплата: ${esc(b.payout_percent)}%` : null,
       b.otc != null ? `OTC: ${b.otc ? 'да' : 'нет'}` : null,
       b.note ? esc(b.note) : null].filter(Boolean).join('\n') + `</div>`;
  }

  // Сравнение цен между биржами: спот + перпетуал
  html += renderExchangePrices(d.exchange_prices, d.exchange_prices_perp);

  if (inds.length) {
    html += '<div style="margin-top:12px">';
    inds.forEach(i => {
      html += `<div class="indicator"><b>${i.name}</b> <span class="params">(${i.parameters || '—'})</span><span class="reason">${i.reason || ''}</span></div>`;
    });
    html += '</div>';
  }

  // Чтение скриншота — что AI реально увидел
  const sr = d.screenshot_reading;
  if (sr) {
    html += '<div class="indicators-panel"><div class="ind-title">👁 ЧТЕНИЕ СКРИНШОТА</div>';
    if (sr.platform) html += `<div class="ind-item"><span class="ind-name">Платформа</span><span class="ind-val">${esc(sr.platform)}</span></div>`;
    if (sr.ticker) html += `<div class="ind-item"><span class="ind-name">Тикер</span><span class="ind-val">${esc(sr.ticker)}</span></div>`;
    if (sr.current_price != null) html += `<div class="ind-item"><span class="ind-name">Цена</span><span class="ind-val">${esc(sr.current_price)}</span></div>`;
    if (sr.price_change) html += `<div class="ind-item"><span class="ind-name">Изменение</span><span class="ind-val">${esc(sr.price_change)}</span></div>`;
    if (sr.price_axis && sr.price_axis.length) html += `<div class="ind-item"><span class="ind-name">Шкала цен</span><span class="ind-val">${sr.price_axis.map(esc).join(' · ')}</span></div>`;
    if (sr.time_axis && sr.time_axis.length) html += `<div class="ind-item"><span class="ind-name">Шкала времени</span><span class="ind-val">${sr.time_axis.map(esc).join(' · ')}</span></div>`;
    (sr.indicators || []).forEach(i => {
      html += `<div class="ind-item"><span class="ind-name">${esc(i.name)}</span><span class="ind-val">${i.value != null ? esc(i.value) : '—'}${i.note ? ` <span style="color:var(--dim)">${esc(i.note)}</span>` : ''}</span></div>`;
    });
    (sr.oscillators || []).forEach(i => {
      html += `<div class="ind-item"><span class="ind-name">${esc(i.name)}</span><span class="ind-val">${i.value != null ? esc(i.value) : '—'}${i.zone ? ` <span style="color:var(--dim)">${esc(i.zone)}</span>` : ''}</span></div>`;
    });
    if (sr.supports && sr.supports.length) html += `<div class="ind-item"><span class="ind-name">Поддержки</span><span class="ind-val green">${sr.supports.map(esc).join(' / ')}</span></div>`;
    if (sr.resistances && sr.resistances.length) html += `<div class="ind-item"><span class="ind-name">Сопротивления</span><span class="ind-val red">${sr.resistances.map(esc).join(' / ')}</span></div>`;
    if (sr.last_candles) html += `<div class="ind-item"><span class="ind-name">Свечи</span><span class="ind-val" style="text-align:right;max-width:60%">${esc(sr.last_candles)}</span></div>`;
    if (sr.volume_note) html += `<div class="ind-item"><span class="ind-name">Объём</span><span class="ind-val" style="text-align:right;max-width:60%">${esc(sr.volume_note)}</span></div>`;
    (sr.patterns || []).forEach(p => { html += `<div class="indicator"><b>Паттерн</b><span class="reason">${esc(p)}</span></div>`; });
    html += '</div>';
  }

  // Детальный анализ по пунктам
  const da = d.detailed_analysis;
  if (da) {
    const blocks = [
      ['market_structure', '📐 СТРУКТУРА РЫНКА'],
      ['trend', '📈 ТРЕНД'],
      ['momentum', '⚡ МОМЕНТУМ'],
      ['volume', '📊 ОБЪЁМ'],
      ['levels', '🎯 УРОВНИ'],
      ['patterns', '🕯 ПАТТЕРНЫ'],
      ['multi_timeframe', '🗂 МУЛЬТИ-ТФ'],
      ['exchange_context', '🖥 КОНТЕКСТ БИРЖИ'],
      ['entry_logic', '🚪 ЛОГИКА ВХОДА'],
    ];
    const present = blocks.filter(([k]) => da[k]);
    if (present.length) {
      html += '<div class="indicators-panel"><div class="ind-title">🔍 ДЕТАЛЬНЫЙ АНАЛИЗ</div>';
      present.forEach(([k, title]) => {
        html += `<div class="da-block"><div class="da-title">${title}</div><div class="da-text">${esc(da[k])}</div></div>`;
      });
      if (da.risks && da.risks.length) {
        html += `<div class="da-block"><div class="da-title">⚠ РИСКИ</div><div class="da-text">${da.risks.map(r => `• ${esc(r)}`).join('<br>')}</div></div>`;
      }
      html += '</div>';
    }
  }

  // Сценарии развития
  if (d.scenarios) {
    html += '<div class="indicators-panel"><div class="ind-title">🗺 СЦЕНАРИИ</div>';
    if (d.scenarios.bull_case) html += `<div class="da-block"><div class="da-title" style="color:var(--green)">▲ БЫЧИЙ СЦЕНАРИЙ</div><div class="da-text">${esc(d.scenarios.bull_case)}</div></div>`;
    if (d.scenarios.bear_case) html += `<div class="da-block"><div class="da-title" style="color:var(--red)">▼ МЕДВЕЖИЙ СЦЕНАРИЙ</div><div class="da-text">${esc(d.scenarios.bear_case)}</div></div>`;
    html += '</div>';
  }

  html += `<div class="reasoning">${esc(d.reasoning || '—')}</div>`;
  (d.warnings || []).forEach(w => { html += `<div class="warnings"><div class="warn">⚠ ${esc(w)}</div></div>`; });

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
    if (ci.ema_trend) items.push(`<div class="ind-item"><span class="ind-name">EMA Trend</span><span class="ind-val">${esc(ci.ema_trend)}</span></div>`);
    if (ci.macd && ci.macd.histogram != null) items.push(`<div class="ind-item"><span class="ind-name">MACD Hist</span><span class="ind-val ${ci.macd.histogram > 0 ? 'green' : 'red'}">${ci.macd.histogram > 0 ? '+' : ''}${ci.macd.histogram}</span></div>`);
    if (ci.supertrend) items.push(`<div class="ind-item"><span class="ind-name">SuperTrend</span><span class="ind-val ${ci.supertrend === 'UP' ? 'green' : 'red'}">${esc(ci.supertrend)}</span></div>`);
    if (ci.williams_r != null) items.push(`<div class="ind-item"><span class="ind-name">Williams %R</span><span class="ind-val ${ci.williams_r > -20 ? 'red' : ci.williams_r < -80 ? 'green' : ''}">${ci.williams_r}</span></div>`);
    if (ci.mfi != null) items.push(`<div class="ind-item"><span class="ind-name">MFI</span><span class="ind-val ${ci.mfi > 80 ? 'red' : ci.mfi < 20 ? 'green' : ''}">${ci.mfi}</span></div>`);
    if (ci.cmf != null) items.push(`<div class="ind-item"><span class="ind-name">CMF</span><span class="ind-val ${ci.cmf > 0 ? 'green' : 'red'}">${ci.cmf}</span></div>`);
    if (ci.psar) items.push(`<div class="ind-item"><span class="ind-name">PSAR</span><span class="ind-val ${ci.psar === 'buy' ? 'green' : 'red'}">${esc(ci.psar)}</span></div>`);
    if (ci.ichimoku) items.push(`<div class="ind-item"><span class="ind-name">Ichimoku</span><span class="ind-val">${esc(ci.ichimoku)}</span></div>`);
    if (ci.market_structure) items.push(`<div class="ind-item"><span class="ind-name">Structure</span><span class="ind-val">${esc(ci.market_structure)}</span></div>`);
    if (ci.vwap != null) items.push(`<div class="ind-item"><span class="ind-name">VWAP</span><span class="ind-val">${fmt(ci.vwap)}</span></div>`);
    if (ci.cci != null) items.push(`<div class="ind-item"><span class="ind-name">CCI(20)</span><span class="ind-val ${ci.cci > 100 ? 'red' : ci.cci < -100 ? 'green' : ''}">${ci.cci}</span></div>`);
    if (ci.confluence != null) items.push(`<div class="ind-item"><span class="ind-name">Confluence</span><span class="ind-val ${ci.confluence > 60 ? 'green' : ci.confluence < 40 ? 'red' : ''}">${ci.confluence}%</span></div>`);
    if (ci.divergences && ci.divergences.length) ci.divergences.forEach(d => items.push(`<div class="ind-item" style="border-color:var(--yellow)"><span class="ind-name" style="color:var(--yellow)">${esc(d)}</span></div>`));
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
  const savedEx = localStorage.getItem('ts_exchange') || 'auto';
  const exOpts = EXCHANGES.map(e =>
    `<option value="${e.v}"${e.v === savedEx ? ' selected' : ''}>${e.t}</option>`).join('');

  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ТОРГОВЫЕ СИГНАЛЫ</div><div class="panel-body">
      <div class="signal-desc">AI-агент анализирует индикаторы в реальном времени и выдаёт сигнал: <b>КУПИТЬ</b> или <b>ПРОДАТЬ</b> с указанием времени сделки</div>

      <div class="settings-intro">
        🛡 <b>Стоп-лосс</b> — цена, на которой сделка закрывается с убытком, чтобы защитить депозит.
        🎯 <b>Тейк-профит</b> — цена, на которой фиксируется прибыль.
      </div>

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
      <div class="signal-form">
        <div class="signal-field" style="flex:1">
          <label class="tf-label">БИРЖА / ПЛАТФОРМА</label>
          <select id="signalExchange">${exOpts}</select>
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

  $('signalExchange').addEventListener('change', (e) => {
    localStorage.setItem('ts_exchange', e.target.value);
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
        body: JSON.stringify({
          symbol,
          category: signalCategory,
          timeframe,
          exchange: $('signalExchange').value,
        })
      });
      $('result').innerHTML = renderSignal(d);
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${esc(e.message)}</div>`; }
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
        if (el) el.innerHTML = `<div class="error">⚠ ${esc(e.message)}</div>`;
      });
    return;
  }

  catsEl.innerHTML = Object.entries(signalAssets).map(([k, v]) =>
    `<button class="sig-cat${k===signalCategory?' active':''}" data-cat="${esc(k)}">${CATEGORY_ICONS[k] || ''} ${esc(v.label)}</button>`
  ).join('');
}

function renderSignalPairs() {
  const sel = $('signalPair');
  if (!sel || !signalAssets) return;
  const cat = signalAssets[signalCategory];
  sel.innerHTML = (cat && cat.pairs ? cat.pairs : []).map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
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
    const srcList = (d.exchanges && d.exchanges.length) ? d.exchanges.slice() : [];
    if (d.exchange && !srcList.includes(d.exchange)) srcList.push(d.exchange);
    const exch = srcList.map(esc).join(' + ');
    html += `<div class="signal-main">
      <div class="signal-main-pair">${esc(d.pair || '—')}</div>
      <div class="signal-main-dur">⏱ ${esc(duration)}</div>
      ${exch ? `<div class="signal-main-exch">📡 ${exch}</div>` : ''}
    </div>`;

    html += `
      <div class="r-line"><span class="r-label">ВХОД</span><span class="r-val">${fmt(d.entry_price)}</span></div>
      <div class="r-line"><span class="r-label">СТОП-ЛОСС</span><span class="r-val red">${fmt(d.stop_loss)}</span></div>
      <div class="r-line"><span class="r-label">ТЕЙК-ПРОФИТ 1</span><span class="r-val green">${fmt(d.take_profit_1)}</span></div>
      ${d.take_profit_2 ? `<div class="r-line"><span class="r-label">ТЕЙК-ПРОФИТ 2</span><span class="r-val green">${fmt(d.take_profit_2)}</span></div>` : ''}
      <div class="settings-intro">🛡 Стоп-лосс ограничивает убыток. 🎯 Тейк-профит фиксирует прибыль. Не переносите стоп против сделки.</div>
      <div class="signal-conf-row">
        <div class="signal-conf-block">
          <span class="signal-conf-label">УВЕРЕННОСТЬ</span>
          <span class="signal-conf-val ${conf >= 70 ? 'green' : conf >= 50 ? 'yellow' : 'red'}">${esc(conf)}%</span>
        </div>
        ${d.risk_reward ? `<div class="signal-conf-block">
          <span class="signal-conf-label">R/R</span>
          <span class="signal-conf-val">${esc(d.risk_reward)}</span>
        </div>` : ''}
        ${d.confluence_score != null ? `<div class="signal-conf-block">
          <span class="signal-conf-label">КОНФЛЮЭНС</span>
          <span class="signal-conf-val">${esc(d.confluence_score)}/8</span>
        </div>` : ''}
      </div>`;
  } else {
    html += `<div class="reasoning">${esc(d.reasoning || 'Недостаточно данных для сигнала. Рынок неопределённый.')}</div>`;
  }

  // Сравнение цен между биржах: спот + перпетуал
  html += renderExchangePrices(d.exchange_prices, d.exchange_prices_perp);

  // Конфлюэнс детали
  if (d.confluence_details && hasSignal) {
    html += '<div class="indicators-panel"><div class="ind-title">📊 КОНФЛЮЭНС</div>';
    for (const [k, v] of Object.entries(d.confluence_details)) {
      html += `<div class="ind-item"><span class="ind-name">${esc(k)}</span><span class="ind-val">${esc(v)}</span></div>`;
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
    if (ind.ema_trend) html += `<div class="ind-item"><span class="ind-name">EMA Trend</span><span class="ind-val">${esc(ind.ema_trend)}</span></div>`;
    if (ind.macd_hist != null) html += `<div class="ind-item"><span class="ind-name">MACD Hist</span><span class="ind-val ${ind.macd_hist > 0 ? 'green' : 'red'}">${ind.macd_hist > 0 ? '+' : ''}${ind.macd_hist}</span></div>`;
    if (ind.supertrend) html += `<div class="ind-item"><span class="ind-name">SuperTrend</span><span class="ind-val ${ind.supertrend === 'UP' ? 'green' : 'red'}">${esc(ind.supertrend)}</span></div>`;
    if (ind.confluence != null) html += `<div class="ind-item"><span class="ind-name">Confluence</span><span class="ind-val ${ind.confluence > 60 ? 'green' : ind.confluence < 40 ? 'red' : ''}">${ind.confluence}%</span></div>`;
    html += '</div>';
  }

  // Рассуждение (для сигнала; при отказе уже показано выше)
  if (hasSignal && d.reasoning) html += `<div class="reasoning">${esc(d.reasoning)}</div>`;

  // Отмена сигнала
  if (d.invalidation) html += `<div class="warnings"><div class="warn">🚫 Отмена: ${esc(d.invalidation)}</div></div>`;

  // Предупреждения
  (d.warnings || []).forEach(w => { html += `<div class="warnings"><div class="warn">⚠ ${esc(w)}</div></div>`; });

  html += '</div>';
  return html;
}

// ════════════ РЕКОМЕНДАЦИИ ════════════
function recommendTab() {
  if (userPlan !== 'premium') {
    content.innerHTML = premiumLock(
      'ПРОГНОЗ АКТИВОВ',
      'Прогноз по крипте, акциям и NFT с горизонтом неделя/месяц/год и объяснением логики.'
    );
    return;
  }
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ПРОГНОЗ АКТИВОВ</div><div class="panel-body">
      <div class="settings-intro">Выберите категорию и задайте вопрос или перечислите активы. Пример: <b>«Какие 3 недорогие монеты вырастут через год?»</b> или <b>ETH, SOL, AVAX</b>. Пустой запрос — ТОП-3.</div>
      <select id="catSelect">
        <option value="crypto">Криптовалюты</option>
        <option value="stocks">Акции</option>
        <option value="nft">NFT</option>
      </select>
      <textarea class="input rec-query" id="recQuery" rows="4" placeholder="Например: какие 3 недорогие монеты вырастут через год и почему"></textarea>
      <div class="signal-cats">
        <button class="sig-cat" data-rec-example="Какие 3 недорогие монеты вырастут через год?">Пример: 3 монеты на год</button>
        <button class="sig-cat" data-rec-example="ETH, SOL, AVAX">Пример: список монет</button>
      </div>
      <button class="btn" id="recBtn">▶ ПОЛУЧИТЬ ПРОГНОЗ</button>
    </div></div>
    <div id="result" class="rec-result"></div>`;
  document.querySelectorAll('[data-rec-example]').forEach(btn => {
    btn.addEventListener('click', () => {
      $('recQuery').value = btn.dataset.recExample;
      $('recQuery').focus();
    });
  });
  $('recBtn').addEventListener('click', async () => {
    showLoadingIn('result');
    try {
      const d = await api('/api/recommend', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category: $('catSelect').value, query: $('recQuery').value })
      });
      $('result').innerHTML = renderRecommendations(d);
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${esc(e.message)}</div>`; }
  });
}

function renderRecommendations(d) {
  const recs = d.recommendations || [];
  if (!recs.length) {
    const single = renderSingleRecommend(d);
    if (single) return single;
    return '<div class="result"><div class="reasoning">Нет данных для прогноза</div></div>';
  }

  let html = '<div class="result">';
  html += `<div class="badge">💡 ПРОГНОЗ (${recs.length})</div>`;
  if (d.overall_rationale) html += `<div class="info">${esc(d.overall_rationale)}</div>`;

  recs.forEach((r, idx) => {
    const conf = r.probability || r.confidence || 0;
    const riskColors = { 'Низкий': 'var(--green)', 'Средний': 'var(--yellow)', 'Высокий': 'var(--red)' };
    const riskColor = riskColors[r.risk_level] || 'var(--dim)';

    html += `<div class="rec-card">
      <div class="rec-header">
        <span class="rec-num">#${idx + 1}</span>
        <span class="rec-asset">${esc(r.asset || '—')}</span>
        <span class="rec-rank" style="color:${riskColor}">Risk: ${esc(r.risk_level || '—')}</span>
      </div>`;

    if (r.current_price) html += `<div class="r-line"><span class="r-label">ЦЕНА</span><span class="r-val">${fmt(r.current_price)}</span></div>`;
    if (r.week_growth_percent != null) {
      html += `
        <div class="r-line"><span class="r-label">НЕДЕЛЯ</span><span class="r-val">+${esc(r.week_growth_percent)}% → ${fmt(r.week_target_price)}</span></div>
        <div class="r-line"><span class="r-label">МЕСЯЦ</span><span class="r-val">+${esc(r.month_growth_percent)}% → ${fmt(r.month_target_price)}</span></div>
        <div class="r-line"><span class="r-label">ГОД</span><span class="r-val">+${esc(r.year_growth_percent)}% → ${fmt(r.year_target_price)}</span></div>`;
    }
    html += `<div class="r-line"><span class="r-label">УВЕРЕННОСТЬ</span><span class="r-val">${esc(conf)}%</span></div>`;
    if (r.rationale) html += `<div class="reasoning">${esc(r.rationale)}</div>`;
    html += '</div>';
  });

  if ((d.sources || []).length) html += `<div class="sources">📰 ${d.sources.map(esc).join('<br>📰 ')}</div>`;
  html += '</div>';
  return html;
}

function renderSingleRecommend(d) {
  if (!d.asset && d.confidence === 0) return null;
  const conf = d.probability || d.confidence || 0;
  let html = `<div class="result"><div class="badge">💡 ПРОГНОЗ</div>`;
  html += `<div class="r-line"><span class="r-label">АКТИВ</span><span class="r-val">${esc(d.asset || '—')}</span></div>`;
  if (d.current_price) html += `<div class="r-line"><span class="r-label">ЦЕНА</span><span class="r-val">${fmt(d.current_price)}</span></div>`;
  if (d.week_growth_percent != null) {
    html += `
      <div class="r-line"><span class="r-label">НЕДЕЛЯ</span><span class="r-val">+${esc(d.week_growth_percent)}% (${fmt(d.week_target_price)})</span></div>
      <div class="r-line"><span class="r-label">МЕСЯЦ</span><span class="r-val">+${esc(d.month_growth_percent)}% (${fmt(d.month_target_price)})</span></div>
      <div class="r-line"><span class="r-label">ГОД</span><span class="r-val">+${esc(d.year_growth_percent)}% (${fmt(d.year_target_price)})</span></div>`;
  }
  html += `<div class="r-line"><span class="r-label">ВЕРОЯТНОСТЬ</span><span class="r-val">${esc(conf)}%</span></div>`;
  html += `<div class="reasoning">${esc(d.rationale || d.overall_rationale || '—')}</div>`;
  if ((d.sources || []).length) html += `<div class="sources">📰 ${d.sources.map(esc).join('<br>📰 ')}</div>`;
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
      $('result').innerHTML = `<div class="result"><div class="reasoning">${esc(d.answer || '—')}</div></div>`;
    } catch (e) { $('result').innerHTML = `<div class="error">⚠ ${esc(e.message)}</div>`; }
  });
}

// ════════════ ЗНАНИЯ ════════════
async function knowledgeTab() {
  await loadPlan();
  if (userPlan !== 'premium') {
    content.innerHTML = premiumLock(
      'ЗНАНИЯ',
      'База знаний, статьи и PDF автоматически подставляются в анализ и ответы консультанта.'
    );
    return;
  }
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
        const preview = it.preview ? `<div class="kb-preview">${esc(it.preview)}...</div>` : '';
        row.innerHTML = `
          <div class="kb-card-header">
            <div class="kb-card-title">${isUrl ? '📄' : '📕'} ${esc(title)}</div>
            <div class="kb-card-meta">${esc(it.chunk_count || 1)} фр. · ${esc((it.added_at || '').slice(0, 10))}</div>
          </div>
          ${preview}
          <div class="kb-card-actions">
            ${isUrl ? `<a href="${esc(it.source)}" target="_blank" rel="noopener noreferrer" class="kb-link">Открыть →</a>` : ''}
            <button class="kb-del-btn" data-id="${esc(it.id)}">✕ Удалить</button>
          </div>`;
        row.querySelector('.kb-del-btn').addEventListener('click', async (e) => {
          e.stopPropagation();
          if (!confirm('Удалить "' + title + '"?')) return;
          await api('/api/knowledge/' + it.id, { method: 'DELETE' });
          load();
        });
        list.appendChild(row);
      });
    } catch (e) { $('kbList').innerHTML = `<div class="error">${esc(e.message)}</div>`; }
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

// ════════════ СРАВНЕНИЕ ЦЕН ════════════
const COMPARE_COINS = [
  // Топ по капитализации
  'BTC', 'ETH', 'BNB', 'SOL', 'XRP', 'DOGE', 'ADA', 'TON', 'TRX', 'SUI',
  'SHIB', 'PEPE', 'LINK', 'AVAX', 'DOT', 'LTC', 'BCH', 'XLM',
  // Ликвидные альткоины
  'UNI', 'NEAR', 'APT', 'ARB', 'OP', 'ATOM', 'FIL', 'ETC', 'ALGO', 'ICP',
  'VET', 'AAVE', 'MKR', 'INJ', 'SEI', 'TIA', 'STX', 'HBAR', 'POL', 'CRV',
  'LDO', 'GRT', 'FET', 'WLD', 'RUNE', 'ZEC', 'DASH', 'EGLD', 'SAND', 'MANA',
  // Мемкоины
  'BONK', 'WIF', 'FLOKI', 'BOME',
];

function compareTab() {
  const coinOpts = COMPARE_COINS
    .map(c => `<option value="${c}">${c}</option>`)
    .join('');

  content.innerHTML = `
    <div class="panel"><div class="panel-title">> СРАВНЕНИЕ ЦЕН НА БИРЖАХ</div><div class="panel-body">
      <div class="signal-desc">Цена выбранной монеты сразу на <b>всех биржах</b> — двумя рынками: <b>СПОТ</b> и <b>ПЕРПЕТУАЛ</b> (контракты, как в вашем терминале). Для каждого: разница в $ и %, средняя, где дороже и где дешевле. Норма расхождения — до <b>0.05%</b>.</div>
      <div class="signal-field">
        <label class="tf-label">МОНЕТА ДЛЯ СРАВНЕНИЯ</label>
        <select id="compareSelect">${coinOpts}</select>
      </div>
      <button class="btn" id="compareBtn">▶ СРАВНИТЬ ЦЕНЫ</button>
    </div></div>
    <div id="compareResult"></div>`;

  $('compareBtn').addEventListener('click', () => loadCompare($('compareSelect').value));
  $('compareSelect').addEventListener('change', (e) => loadCompare(e.target.value));

  loadCompare('BTC'); // первый экран — сразу сравнение BTC
}

async function loadCompare(sym) {
  showLoadingIn('compareResult');
  try {
    const d = await api('/api/exchange-prices?symbol=' + encodeURIComponent(sym));
    $('compareResult').innerHTML = renderCompare(d);
  } catch (e) {
    $('compareResult').innerHTML = `<div class="error">⚠ ${esc(e.message)}</div>`;
  }
}

function compareRows(m) {
  // Строки бирж: сортируем по убыванию цены — сверху самая дорогая
  return Object.entries(m.prices)
    .sort((a, b) => b[1] - a[1])
    .map(([name, p]) => {
      const tag = name === m.highest ? ' <span style="color:var(--red)">▲ макс</span>'
                : name === m.lowest ? ' <span style="color:var(--green)">▼ мин</span>' : '';
      const cls = name === m.highest ? 'red' : name === m.lowest ? 'green' : '';
      const avgDelta = m.avg ? ((p - m.avg) / m.avg * 100) : 0;
      return `<div class="r-line">
        <span class="r-label">${esc(name)}${tag}</span>
        <span class="r-val ${cls}">${fmt(p)} <span style="color:var(--dim);font-weight:400">(${avgDelta >= 0 ? '+' : ''}${avgDelta.toFixed(3)}% к ср.)</span></span>
      </div>`;
    }).join('');
}

function compareSection(m, title) {
  const hot = Number(m.diff_pct) > 0.05;
  const verdict = hot
    ? `Расхождение <b>${m.diff_pct}%</b> — <span style="color:var(--red)">выше нормы 0.05%</span>. Проверьте ликвидность, сеть вывода и токен перед переводом средств: возможно микро-арбитраж или разные сети.`
    : `Расхождение <b>${m.diff_pct}%</b> — в пределах нормы (≤0.05%). Цены бирж синхронизированы, разница — обычный спред и комиссии.`;
  return `<div class="indicators-panel">
    <div class="ind-title">💱 ${title} · ${esc(m.symbol || '')} (${esc(m.count)} бирж)</div>
    ${compareRows(m)}
    <div class="r-line"><span class="r-label">РАЗНИЦА МАКС−МИН</span><span class="r-val ${hot ? 'red' : 'green'}">${fmt(m.diff_abs)} (${esc(m.diff_pct)}%)</span></div>
    <div class="r-line"><span class="r-label">СРЕДНЯЯ ЦЕНА</span><span class="r-val">${fmt(m.avg)}</span></div>
    <div class="r-line"><span class="r-label">ДОРОЖЕ ВСЕГО</span><span class="r-val red">${esc(m.highest)}</span></div>
    <div class="r-line"><span class="r-label">ДЕШЕВЛЕ ВСЕГО</span><span class="r-val green">${esc(m.lowest)}</span></div>
    <div class="reasoning">${verdict}</div>
  </div>`;
}

function renderCompare(d) {
  const perp = d.perp && d.perp.prices ? d.perp : null;
  const spot = d.prices ? d : null;

  // Basis: средний перпетуал − средний спот (объясняет расхождение с терминалом)
  let basisBlock = '';
  if (spot && perp && spot.avg && perp.avg) {
    const delta = perp.avg - spot.avg;
    const pct = (delta / spot.avg) * 100;
    basisBlock = `<div class="levels-panel">
      <div class="ind-title">Δ BASIS (средний: перпетуал − спот)</div>
      <div class="level-row"><span class="level-label">Расхождение</span><span class="level-val ${pct >= 0 ? 'green' : 'red'}">${fmt(delta)} (${pct.toFixed(4)}%)</span></div>
      <div class="level-row"><span class="level-label">Пояснение</span><span class="level-val">если вы торгуете контракты — сверяйтесь с блоком ПЕРПЕТУАЛ, он как в терминале</span></div>
    </div>`;
  }

  return `<div class="result">
    <div class="badge">💱 ${esc(d.symbol || '')} · СПОТ + ПЕРПЕТУАЛ</div>
    <div class="info">Обновлено ${new Date().toLocaleTimeString('ru-RU')} · норма ≤0.05%</div>
    ${spot ? compareSection(spot, 'СПОТ') : ''}
    ${perp ? compareSection(perp, 'ПЕРПЕТУАЛ · как в терминале') : ''}
    ${basisBlock}
    <div class="warnings"><div class="warn">⚠ Разница — не учтены комиссии бирж и вывода: фактический арбитраж почти всегда меньше видимого спреда.</div></div>
  </div>`;
}

// ════════════ БИРЖИ ════════════
async function settingsTab() {
  content.innerHTML = '<div class="loading"><div class="spinner"></div>Загрузка бирж...</div>';
  let state;
  try {
    state = await api('/api/settings');
  } catch (e) {
    content.innerHTML = `<div class="error">${esc(e.message)}</div>`;
    return;
  }

  const rows = (state.exchanges || []).map(ex => `
    <label class="exchange-row">
      <input type="checkbox" class="exchange-check" value="${esc(ex.id)}" ${ex.enabled ? 'checked' : ''}>
      <span class="exchange-name">${esc(ex.label)}</span>
      <span class="exchange-id">${esc(ex.id)}</span>
    </label>`).join('');

  content.innerHTML = `
    <div class="panel"><div class="panel-title">🏦 БИРЖИ</div><div class="panel-body">
      <div class="settings-intro">
        Выберите биржи для сравнения цен и фонового сканера. Ключи не нужны — используются публичные API.
        <br><br>
        <b>Основной мозг анализа — DeepSeek.</b> Скриншоты разбирает vision-модель из <b>.env</b>, потому что DeepSeek не читает изображения.
        API-ключи и модели задаются только в <b>.env</b>.
      </div>
      <div class="exchange-list">${rows}</div>
      <div class="settings-actions">
        <button class="btn" id="saveExchangesBtn">СОХРАНИТЬ БИРЖИ</button>
        <button class="btn" id="selectAllExchangesBtn">ВЫБРАТЬ ВСЕ</button>
      </div>
      <div class="test-result" id="exchangesResult"></div>
    </div></div>`;

  $('selectAllExchangesBtn').addEventListener('click', () => {
    document.querySelectorAll('.exchange-check').forEach(cb => { cb.checked = true; });
  });

  $('saveExchangesBtn').addEventListener('click', async () => {
    const selected = [...document.querySelectorAll('.exchange-check:checked')].map(cb => cb.value);
    const box = $('exchangesResult');
    box.className = 'test-result';
    box.textContent = 'Сохраняю...';
    try {
      const result = await api('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ exchanges: selected }),
      });
      box.className = 'test-result ok';
      box.textContent = `Сохранено. Активных бирж: ${result.enabled.length}.`;
    } catch (e) {
      box.className = 'test-result err';
      box.textContent = e.message;
    }
  });
}

// ════════════ ПОМОЩЬ ════════════
async function subscriptionTab() {
  await loadPlan();
  if (!isAuthenticated) {
    renderAuthGate();
    return;
  }
  renderSubscriptionGate();
}

function helpTab() {
  content.innerHTML = `
    <div class="panel"><div class="panel-title">> ПОМОЩЬ · КАК ПОЛЬЗОВАТЬСЯ</div><div class="panel-body">
      <div class="info">TradeSphere — AI-терминал трейдера: анализ графиков по скриншотам, торговые сигналы, рекомендации, консультант и личная база знаний. Все ответы строятся на реальных рыночных данных и вашей базе.</div>
    </div></div>

    <div class="panel"><div class="panel-title">📈 АНАЛИЗ СКРИНШОТА (главная функция)</div><div class="panel-body">
      <div class="help-steps">
        <div class="help-step"><b>1. Скриншот</b> — нажмите зону загрузки и выберите картинку графика (JPG/PNG, до 10 МБ). Снимайте чётко: видны тикер, цена, индикаторы, шкалы.</div>
        <div class="help-step"><b>2. Биржа / платформа</b> — выберите, где вы торгуете: Binance, Bybit, OKX, MetaTrader 5, TradingView, Pocket Option, Quotex и др. Выбор запоминается. От биржи зависит контекст: у крипты — funding и ордербук, у MT5 — спред и сессии, у бинарных — экспайр и % выплат.</div>
        <div class="help-step"><b>3. Таймфрейм</b> — укажите TF графика (M5, H1...) или «Авто» — AI определит его сам по скриншоту.</div>
        <div class="help-step"><b>4. Пожелания</b> (необязательно) — напишите актив («BTC», «EUR/USD») и стиль («скальпинг», «только трендовые»). С активом программа подтянет реальные свечи с биржи для сверки со скриншотом.</div>
        <div class="help-step"><b>5. Знания</b> — галочка «Использовать знания» подставляет в анализ фрагменты вашей базы (статьи/PDF из вкладки ЗНАНИЯ).</div>
        <div class="help-step"><b>6. ▶ ЗАПУСТИТЬ АНАЛИЗ</b> — дождитесь результата (15-40 сек).</div>
      </div>
      <div class="help-h">ЧТО ВЫ ПОЛУЧИТЕ:</div>
      <div class="help-li">• <b>Решение</b> — ПОКУПКА / ПРОДАЖА / ОЖИДАНИЕ + уверенность в %</div>
      <div class="help-li">• <b>Сделка</b> — цена входа, стоп-лосс, 2 тейк-профита, R/R, размер позиции в % депозита</div>
      <div class="help-li">• <b>👁 Чтение скриншота</b> — что AI реально увидел: цену, шкалы, индикаторы, осцилляторы, уровни, объём, паттерны (сверяйте с картинкой)</div>
      <div class="help-li">• <b>🔍 Детальный анализ</b> — 10 блоков: структура рынка, тренд, моментум, объём, уровни, паттерны, мульти-ТФ, контекст биржи, логика входа, риски</div>
      <div class="help-li">• <b>🗺 Сценарии</b> — бычий и медвежий план с ценовыми ориентирами</div>
      <div class="help-li">• <b>🚫 Отмена</b> — конкретная цена/событие, при котором сигнал аннулируется</div>
      <div class="help-li">• <b>📊 Рассчитанные индикаторы</b> — реальные RSI/MACD/EMA/уровни, посчитанные на свечах с биржи (не с картинки)</div>
      <div class="help-li">• Для бинарных платформ — блок <b>🎯 Экспайр / % выплаты / OTC</b></div>
    </div></div>

    <div class="panel"><div class="panel-title">⚡ СИГНАЛЫ</div><div class="panel-body">
      <div class="help-li">1. Выберите категорию: крипта, валюты, сырьё, акции.</div>
      <div class="help-li">2. Укажите актив, таймфрейм и <b>биржу/платформу</b> (Binance, Bybit, OKX, MT5...) → <b>⚡ ПОЛУЧИТЬ СИГНАЛ</b>. Выбор биржи запоминается и применяется во всех вкладках.</div>
      <div class="help-li">3. Для крипты свечи берутся с ВЫБРАННОЙ биржи (при недоступности — со всех трёх: Binance + Bybit + OKX), добавляется аналитика Investing.com и считаются 20+ индикаторов (RSI, MACD, EMA, SuperTrend, Ichimoku, конфлюэнс...).</div>
      <div class="help-li">4. AI-агент выдаёт сигнал: направление, вход, стоп, 2 тейка, уверенность, R/R, стратегию. Если подтверждений <3 — честно «НЕ ТОРГОВАТЬ».</div>
      <div class="help-li">📡 Фоновый сканер работает каждые 5 минут: просматривает 24 монеты × 3 ТФ и сохраняет лучшие сигналы с высоким конфлюэнсом.</div>
    </div></div>

    <div class="panel"><div class="panel-title">💱 СРАВНЕНИЕ ЦЕН</div><div class="panel-body">
      <div class="help-li">Отдельная вкладка показывает цену монеты сразу <b>на всех биржах</b> (Binance, Bybit, OKX, Bitget, KuCoin, Gate.io, HTX) <b>двумя рынками</b>: СПОТ и ПЕРПЕТУАЛ (USDT-контракты — как в вашем терминале). Это важно: спот и контракт всегда отличаются на basis, и цифры «как на бирже» берутся из блока ПЕРПЕТУАЛ.</div>
      <div class="help-li">Строки по биржам отсортированы по убыванию цены, у каждой — отклонение от средней. Внизу — разница макс−мин в $ и %, средняя, где дороже и где дешевле, а также Δ basis (перпетуал − спот).</div>
      <div class="help-li">Норма расхождения — <b>до 0.05%</b>: это обычный спред. Выше — проверяйте ликвидность, сеть вывода и токен (возможен микро-арбитраж).</div>
      <div class="help-li">Выбор монеты — выпадающий список (52 позиции), сравнение обновляется при выборе и по кнопке. Данные живые.</div>
    </div></div>

    <div class="panel"><div class="panel-title">💡 ПРОГНОЗ · 🎓 КОНСУЛЬТАНТ · 📚 ЗНАНИЯ</div><div class="panel-body">
      <div class="help-li"><b>💡 ПРОГНОЗ</b> — прогноз по монетам/акциям: цены CoinGecko, тренды, новости, Fear&Greed. Запрос вида «ETH, SOL» или пусто = ТОП-3.</div>
      <div class="help-li"><b>🎓 КОНСУЛЬТАНТ</b> — вопросы по теханализу/стратегиям/рискам. Ответы опираются на встроенную энциклопедию трейдинга + вашу базу знаний, с формулами и настройками.</div>
      <div class="help-li"><b>📚 ЗНАНИЯ</b> — добавьте URL статьи или PDF: текст нарезается на фрагменты и автоматически подставляется в анализ скриншота, сигналы и ответы консультанта. Удаление — ✕ на карточке.</div>
    </div></div>

    <div class="panel"><div class="panel-title">📱 УСТАНОВКА КАК ПРИЛОЖЕНИЕ</div><div class="panel-body">
      <div class="help-li"><b>Что это:</b> TradeSphere работает в браузере и устанавливается как веб-приложение (PWA) — ярлык на рабочем столе или домашнем экране, запуск в отдельном окне без адресной строки.</div>
      <div class="help-li"><b>Windows:</b> <a href="/download/windows" download style="color:var(--green)">скачать ZIP с ярлыком</a> — терминал откроется в отдельном окне Chrome/Edge.</div>
      <div class="help-li"><b>Компьютер:</b> нажмите <b>⤓ УСТАНОВИТЬ</b> в шапке или кнопку установки в адресной строке браузера.</div>
      <div class="help-li"><b>Android:</b> меню браузера → <b>«Установить приложение»</b> или <b>«Добавить на главный экран»</b>.</div>
      <div class="help-li"><b>iPhone / iPad:</b> Safari → <b>«Поделиться»</b> → <b>«На экран “Домой”»</b>.</div>
      <div class="help-li"><b>Сайт:</b> <a href="/" style="color:var(--green)">главная страница TradeSphere</a> — описание возможностей и установка.</div>
    </div></div>

    <div class="panel"><div class="panel-title">👤 АККАУНТ</div><div class="panel-body">
      <div class="help-li"><b>Email:</b> ${account ? esc(account.email) : '—'}</div>
      <div class="help-li"><b>Тариф:</b> ${subscription ? esc(subscription.plan_name || subscription.plan) : 'нет активной подписки'}${subscription && subscription.expires_at_iso ? ` · до ${esc(String(subscription.expires_at_iso).slice(0, 10))}` : ''}</div>
      <div class="help-li"><b>AI сегодня:</b> ${subscription ? `${esc(subscription.used || 0)} / ${esc(subscription.limit || 0)}` : '—'}</div>
      <button class="btn btn-danger" id="helpLogout" type="button">ВЫЙТИ ИЗ АККАУНТА</button>
    </div></div>

    <div class="panel"><div class="panel-title">💳 ПОДПИСКА</div><div class="panel-body">
      <div class="help-li"><b>PRO</b> — 990 ₽/мес: анализ, сигналы, сравнение цен, консультант, калькулятор и 30 AI-запросов в день.</div>
      <div class="help-li"><b>PREMIUM</b> — 2 490 ₽/мес: всё из PRO, база знаний, рыночный дайджест, прогноз активов и 100 AI-запросов в день.</div>
      <div class="help-li">Ключ доступа активируется на <a href="/#pricing" style="color:var(--green)">главной странице</a> или на экране подписки. Срок действия — до даты, указанной при выдаче.</div>
    </div></div>

    <div class="panel"><div class="panel-title">⚙ КАК ЭТО РАБОТАЕТ · ВНУТРИ</div><div class="panel-body">
      <div class="help-li">1. <b>Скриншот</b> → повышается контраст/резкость и отправляется в vision-модель, которая читает его по 10 обязательным пунктам (тикер → биржа → TF → цена → шкалы → индикаторы → осцилляторы → свечи → уровни → объём). Текст, сигналы, прогнозы и консультант работают на <b>DeepSeek</b>.</div>
      <div class="help-li">2. <b>Параллельно</b> грузятся реальные свечи с выбранной биржи (Binance/Bybit/OKX; для MT5/форекса — yfinance: EURUSD, золото, акции) и считаются индикаторы локально на CPU.</div>
      <div class="help-li">3. <b>База знаний</b> ищет релевантные ваши материалы по запросу и добавляет их в контекст.</div>
      <div class="help-li">4. <b>AI</b> сверяет скриншот с биржевыми данными, применяет правила: нужно 2+ совпадения факторов, R/R минимум 1:2, SL за экстремумом ≈1.5×ATR, конфлюэнс-скоринг 0-100%.</div>
      <div class="help-li">5. Результат — строгий JSON: решение, уровни, чтение скриншота, детальный анализ, сценарии, риски.</div>
    </div></div>

    <div class="panel"><div class="panel-title">⚠ ОГРАНИЧЕНИЯ И СОВЕТЫ</div><div class="panel-body">
      <div class="help-li">• Лимит: 60 запросов в минуту; AI-лимит зависит от тарифа (PRO — 30/день, PREMIUM — 100/день); картинки до 10 МБ, PDF до 20 МБ.</div>
      <div class="help-li">• Скриншот: чем чётче видны цифры и подписи, тем точнее анализ. Лучший кадр — тикер + цена + панель индикаторов + шкала.</div>
      <div class="help-li">• Указывайте актив в пожеланиях («BTC», «XAUUSD») — тогда к анализу добавятся реальные биржевые свечи для сверки.</div>
      <div class="help-li">• Выбирайте свою биржу — AI учитывает её особенности (спред, экспайр, funding, OTC).</div>
      <div class="help-li">• Сигнал — не гарантия прибыли. Торгуйте только размером позиции, который готовы потерять (рекомендуем 1-2% депозита).</div>
    </div></div>`;
  const helpLogout = $('helpLogout');
  if (helpLogout) helpLogout.addEventListener('click', logoutAccount);
}

// ════════════ КАЛЬКУЛЯТОР ════════════
async function calculatorTab() {
  await loadPlan();
  if (!['pro', 'premium'].includes(userPlan)) {
    content.innerHTML = proLock(
      'КАЛЬКУЛЯТОР ПОЗИЦИИ',
      'Расчёт размера позиции, риска, стоп-лосса, тейк-профита и плеча.'
    );
    return;
  }
  content.innerHTML = `
    <div class="panel"><div class="panel-title">🧮 КАЛЬКУЛЯТОР ПОЗИЦИИ</div><div class="panel-body">
      <div class="settings-intro">
        Рассчитайте объём сделки от депозита и риска.
        <b>Стоп-лосс</b> — цена, при которой убыток фиксируется, чтобы защитить депозит.
        <b>Тейк-профит</b> — цена, при которой фиксируется прибыль.
      </div>
      <div class="settings-grid">
        <div class="settings-field"><span class="settings-label">Депозит, $</span>
          <input class="input" id="calcDeposit" type="number" min="1" step="any" value="1000"></div>
        <div class="settings-field"><span class="settings-label">Риск на сделку, %</span>
          <input class="input" id="calcRisk" type="number" min="0.1" step="any" value="1"></div>
        <div class="settings-field"><span class="settings-label">Направление</span>
          <select id="calcSide"><option value="long">LONG — покупка</option><option value="short">SHORT — продажа</option></select></div>
        <div class="settings-field"><span class="settings-label">Плечо</span>
          <input class="input" id="calcLeverage" type="number" min="1" step="any" value="1"></div>
        <div class="settings-field"><span class="settings-label">Цена входа</span>
          <input class="input" id="calcEntry" type="number" min="0" step="any" value="65000"></div>
        <div class="settings-field"><span class="settings-label">Стоп-лосс</span>
          <input class="input" id="calcStop" type="number" min="0" step="any" value="64000"></div>
        <div class="settings-field"><span class="settings-label">Тейк-профит</span>
          <input class="input" id="calcTake" type="number" min="0" step="any" value="67000"></div>
      </div>
      <div class="settings-actions">
        <button class="btn" id="calcBtn">РАССЧИТАТЬ</button>
      </div>
      <div class="test-result" id="calcResult">Введите данные и нажмите «Рассчитать».</div>
    </div></div>`;

  $('calcBtn').addEventListener('click', () => {
    const box = $('calcResult');
    const deposit = parseFloat($('calcDeposit').value);
    const riskPct = parseFloat($('calcRisk').value);
    const leverage = parseFloat($('calcLeverage').value);
    const entry = parseFloat($('calcEntry').value);
    const stop = parseFloat($('calcStop').value);
    const take = parseFloat($('calcTake').value);
    const side = $('calcSide').value;
    const bad = (v) => !Number.isFinite(v) || v <= 0;

    box.className = 'test-result err';
    if (bad(deposit) || bad(riskPct) || bad(leverage) || bad(entry) || bad(stop) || bad(take)) {
      box.textContent = 'Заполните все поля положительными числами.';
      return;
    }
    if (side === 'long' && !(stop < entry && take > entry)) {
      box.textContent = 'Для LONG: стоп-лосс ниже входа, тейк-профит выше входа.';
      return;
    }
    if (side === 'short' && !(stop > entry && take < entry)) {
      box.textContent = 'Для SHORT: стоп-лосс выше входа, тейк-профит ниже входа.';
      return;
    }

    const riskAmount = deposit * riskPct / 100;
    const riskPerUnit = Math.abs(entry - stop);
    const rewardPerUnit = Math.abs(take - entry);
    if (riskPerUnit <= 0) {
      box.textContent = 'Стоп-лосс не может совпадать с ценой входа.';
      return;
    }
    const units = riskAmount / riskPerUnit;
    const position = units * entry;
    const margin = position / leverage;
    const requiredLeverage = position / deposit;
    const profit = units * rewardPerUnit;
    const rr = rewardPerUnit / riskPerUnit;

    box.className = 'test-result ok';
    box.innerHTML = [
      `<div class="r-line"><span class="r-label">РИСК НА СДЕЛКУ</span><span class="r-val red">${fmt(riskAmount)} (${riskPct}%)</span></div>`,
      `<div class="r-line"><span class="r-label">РАЗМЕР ПОЗИЦИИ</span><span class="r-val">${fmt(position)}</span></div>`,
      `<div class="r-line"><span class="r-label">КОЛИЧЕСТВО</span><span class="r-val">${units.toLocaleString('ru-RU', { maximumFractionDigits: 6 })} ед.</span></div>`,
      `<div class="r-line"><span class="r-label">МАРЖА ПРИ ПЛЕЧЕ ${leverage}×</span><span class="r-val">${fmt(margin)}</span></div>`,
      `<div class="r-line"><span class="r-label">НУЖНОЕ ПЛЕЧО</span><span class="r-val ${requiredLeverage > leverage ? 'red' : ''}">${requiredLeverage.toFixed(2)}×</span></div>`,
      `<div class="r-line"><span class="r-label">ПОТЕНЦИАЛЬНАЯ ПРИБЫЛЬ</span><span class="r-val green">${fmt(profit)}</span></div>`,
      `<div class="r-line"><span class="r-label">R/R</span><span class="r-val">1:${rr.toFixed(2)}</span></div>`,
    ].join('');
  });
}

const renderers = { chart: chartTab, compare: compareTab, signals: signalsTab, subscription: subscriptionTab, recommend: recommendTab, consult: consultTab, knowledge: knowledgeTab, calculator: calculatorTab, settings: settingsTab, help: helpTab };

// ── Тосты (уведомления) ──
let toastContainer = null;
function ensureToastContainer() {
  if (toastContainer) return toastContainer;
  toastContainer = document.createElement('div');
  toastContainer.style.cssText = 'position:fixed;top:20px;right:20px;z-index:10000;display:flex;flex-direction:column;gap:10px;pointer-events:none;';
  document.body.appendChild(toastContainer);
  return toastContainer;
}
function toast(message, type = 'info', duration = 4000) {
  const container = ensureToastContainer();
  const el = document.createElement('div');
  const colors = {
    info: 'var(--green-dim)',
    success: 'var(--green)',
    error: 'var(--red)',
    warn: 'var(--yellow)',
  };
  el.style.cssText = `
    background: var(--panel-2);
    border: 1px solid ${colors[type] || colors.info};
    color: var(--text);
    padding: 12px 16px;
    border-radius: 10px;
    box-shadow: 0 10px 40px rgba(0,0,0,.5);
    min-width: 260px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    line-height: 1.5;
    animation: toastIn .3s ease;
    pointer-events: auto;
  `;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.animation = 'toastOut .3s ease';
    setTimeout(() => el.remove(), 300);
  }, duration);
}
const style = document.createElement('style');
style.textContent = `
  @keyframes toastIn { from { opacity:0; transform: translateX(20px); } to { opacity:1; transform: translateX(0); } }
  @keyframes toastOut { from { opacity:1; transform: translateX(0); } to { opacity:0; transform: translateX(20px); } }
`;
document.head.appendChild(style);

navBtns.forEach(b => b.addEventListener('click', () => switchTab(b.dataset.tab)));
const urlParams = new URLSearchParams(location.search);
const hashParams = new URLSearchParams(location.hash.startsWith('#') ? location.hash.slice(1) : '');
const initialTab = urlParams.get('tab') || hashParams.get('tab') || 'chart';
currentTab = initialTab;
initAccess().then((ok) => {
  if (ok) {
    switchTab(initialTab);
    maybeShowIssuedKey();
  }
});
