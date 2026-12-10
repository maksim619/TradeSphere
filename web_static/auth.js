/* TradeSphere — вход и регистрация */
(function () {
  'use strict';

  const params = new URLSearchParams(window.location.search);
  const key = (params.get('key') || '').trim();
  const next = safeNext(params.get('next'));
  const oauthError = params.get('oauth_error') || '';
  const path = window.location.pathname.toLowerCase();
  let mode = path === '/register' || params.get('mode') === 'register'
    ? 'register'
    : 'login';

  const form = document.getElementById('authForm');
  const nameRow = document.getElementById('nameRow');
  const confirmRow = document.getElementById('confirmRow');
  const nameInput = document.getElementById('nameInput');
  const emailInput = document.getElementById('emailInput');
  const passwordInput = document.getElementById('passwordInput');
  const confirmInput = document.getElementById('confirmInput');
  const passwordToggle = document.getElementById('passwordToggle');
  const errorBox = document.getElementById('authError');
  const submit = document.getElementById('authSubmit');
  const title = document.getElementById('authTitle');
  const subtitle = document.getElementById('authSubtitle');
  const switchBox = document.getElementById('authSwitch');
  const keyNote = document.getElementById('keyNote');

  function safeNext(value) {
    if (!value || value.charAt(0) !== '/' || value.charAt(1) === '/') {
      return '/app';
    }
    if (value.indexOf('/auth') === 0) return '/app';
    return value;
  }

  function showError(message) {
    if (!errorBox) return;
    errorBox.textContent = message || '';
    errorBox.classList.toggle('show', Boolean(message));
  }

  function formatDetail(detail) {
    if (!detail) return 'Ошибка запроса';
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.map((item) => item.msg || String(item)).join('. ');
    }
    return 'Ошибка запроса';
  }

  async function request(url, options) {
    const response = await fetch(url, {
      method: options && options.method ? options.method : 'GET',
      headers: options && options.body
        ? { 'Content-Type': 'application/json' }
        : {},
      body: options && options.body ? JSON.stringify(options.body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(formatDetail(data.detail));
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function setMode(nextMode) {
    mode = nextMode === 'register' ? 'register' : 'login';
    document.querySelectorAll('[data-mode]').forEach((button) => {
      const active = button.dataset.mode === mode;
      if (button.classList.contains('auth-tab')) {
        button.classList.toggle('active', active);
        button.setAttribute('aria-selected', String(active));
      }
    });
    if (nameRow) nameRow.hidden = mode !== 'register';
    if (confirmRow) confirmRow.hidden = mode !== 'register';
    if (nameInput) nameInput.required = false;
    if (confirmInput) confirmInput.required = mode === 'register';
    if (passwordInput) {
      passwordInput.autocomplete = mode === 'register' ? 'new-password' : 'current-password';
    }
    if (title) title.textContent = mode === 'register' ? 'Создать аккаунт' : 'С возвращением';
    if (subtitle) {
      subtitle.textContent = mode === 'register'
        ? 'Зарегистрируйтесь, чтобы открыть терминал и привязать подписку.'
        : 'Войдите в аккаунт TradeSphere, чтобы продолжить.';
    }
    if (submit) submit.textContent = mode === 'register' ? 'ЗАРЕГИСТРИРОВАТЬСЯ' : 'ВОЙТИ';
    if (switchBox) {
      switchBox.innerHTML = mode === 'register'
        ? 'Уже есть аккаунт? <button type="button" data-mode="login">Войти</button>'
        : 'Нет аккаунта? <button type="button" data-mode="register">Зарегистрироваться</button>';
    }
    showError('');
  }

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-mode]');
    if (button) setMode(button.dataset.mode);
  });

  if (passwordToggle && passwordInput) {
    passwordToggle.addEventListener('click', () => {
      const show = passwordInput.type === 'password';
      passwordInput.type = show ? 'text' : 'password';
      passwordToggle.textContent = show ? 'СКРЫТЬ' : 'ПОКАЗАТЬ';
      passwordToggle.setAttribute('aria-label', show ? 'Скрыть пароль' : 'Показать пароль');
      passwordInput.focus();
    });
  }

  if (key && keyNote) keyNote.hidden = false;
  setMode(mode);

  if (oauthError) {
    showError(oauthError);
  }

  async function loadSocialProviders() {
    const socialBox = document.getElementById('authSocial');
    const buttons = document.getElementById('socialButtons');
    const note = document.getElementById('socialNote');
    if (!socialBox || !buttons) return;
    try {
      const response = await fetch('/api/auth/config');
      const config = await response.json();
      const enabled = config.oauth_providers || [];
      const supported = config.oauth_supported || enabled.map((item) => ({ ...item, enabled: true }));
      if (!supported.length) {
        if (note) note.hidden = false;
        return;
      }
      socialBox.hidden = false;
      const labels = { google: 'Продолжить с Google', yandex: 'Продолжить с Яндексом', vk: 'Продолжить с ВКонтакте', facebook: 'Продолжить с Facebook' };
      const icons = { google: 'G', yandex: 'Я', vk: 'VK', facebook: 'f' };
      buttons.innerHTML = '';
      supported.forEach((provider) => {
        const isEnabled = provider.enabled !== false;
        const element = document.createElement(isEnabled ? 'a' : 'button');
        element.className = 'social-btn social-' + provider.id + (isEnabled ? '' : ' disabled');
        if (isEnabled) {
          element.href = '/api/auth/oauth/' + encodeURIComponent(provider.id)
            + '/start?next=' + encodeURIComponent(next)
            + (key ? '&key=' + encodeURIComponent(key) : '');
        } else {
          element.type = 'button';
          element.disabled = true;
          element.title = 'Требуются ключи ' + provider.name + ' в .env';
        }
        const icon = document.createElement('span');
        icon.className = 'social-icon';
        icon.textContent = icons[provider.id] || '↗';
        const text = document.createElement('span');
        text.textContent = labels[provider.id] || ('Продолжить с ' + provider.name);
        element.appendChild(icon);
        element.appendChild(text);
        if (!isEnabled) {
          const status = document.createElement('small');
          status.className = 'social-status';
          status.textContent = 'не настроено';
          element.appendChild(status);
        }
        buttons.appendChild(element);
      });
      if (note) {
        if (!enabled.length) {
          note.textContent = 'Для входа через соцсети добавьте ключи провайдеров в .env.';
          note.hidden = false;
        } else if (enabled.length < supported.length) {
          note.textContent = 'Часть соцсетей ещё не настроена.';
          note.hidden = false;
        }
      }
    } catch (error) {
      // Соцсети не критичны для входа по email.
    }
  }
  loadSocialProviders();

  async function activateKey() {
    if (!key) return;
    const data = await request('/api/subscription/activate', {
      method: 'POST',
      body: { key },
    });
    return data;
  }

  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      showError('');
      const email = emailInput ? emailInput.value.trim() : '';
      const password = passwordInput ? passwordInput.value : '';
      const confirmation = confirmInput ? confirmInput.value : '';
      const name = nameInput ? nameInput.value.trim() : '';
      if (!email) {
        showError('Укажите email.');
        return;
      }
      if (!password) {
        showError('Укажите пароль.');
        return;
      }
      if (mode === 'register') {
        if (password.length < 8) {
          showError('Пароль должен быть не короче 8 символов.');
          return;
        }
        if (password !== confirmation) {
          showError('Пароли не совпадают.');
          return;
        }
      }
      if (submit) submit.disabled = true;
      try {
        const endpoint = mode === 'register' ? '/api/auth/register' : '/api/auth/login';
        const body = mode === 'register'
          ? { email, password, name }
          : { email, password };
        await request(endpoint, { method: 'POST', body });
        if (key) {
          try {
            await activateKey();
          } catch (error) {
            showError('Аккаунт создан, но ключ не активирован: ' + error.message);
            if (submit) submit.disabled = false;
            if (switchBox) {
              switchBox.innerHTML = 'Аккаунт готов. <a href="/app" style="color:var(--green-dim)">Открыть терминал</a>';
            }
            return;
          }
        }
        window.location.href = next || '/app';
      } catch (error) {
        showError(error.message);
        if (submit) submit.disabled = false;
      }
    });
  }

  function showLoggedInSession(data) {
    const session = document.getElementById('authSession');
    const email = document.getElementById('authSessionEmail');
    const logout = document.getElementById('authSessionLogout');
    if (!session) {
      window.location.href = next || '/app';
      return;
    }
    session.hidden = false;
    if (email) email.textContent = (data.account && data.account.email) || '';
    if (form) form.hidden = true;
    if (switchBox) switchBox.hidden = true;
    if (title) title.hidden = true;
    if (subtitle) subtitle.hidden = true;
    const tabs = document.querySelector('.auth-tabs');
    if (tabs) tabs.hidden = true;
    const social = document.getElementById('authSocial');
    if (social) social.hidden = true;
    const socialNote = document.getElementById('socialNote');
    if (socialNote) socialNote.hidden = true;
    if (keyNote) keyNote.hidden = true;
    if (logout) {
      logout.addEventListener('click', async () => {
        try {
          await request('/api/auth/logout', { method: 'POST' });
        } catch (error) {
          // всё равно перезагружаем страницу
        }
        window.location.reload();
      });
    }
  }

  // Если пользователь уже вошёл — даём сменить аккаунт, а не редиректим молча.
  request('/api/auth/me')
    .then(async (data) => {
      if (!data || !data.authenticated) return;
      if (key) {
        try {
          await activateKey();
        } catch (error) {
          showError('Ключ не активирован: ' + error.message);
          return;
        }
        window.location.href = next || '/app';
        return;
      }
      showLoggedInSession(data);
    })
    .catch(() => {});
})();
