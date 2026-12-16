/* TradeSphere — лендинг: меню, анимации, установка PWA, вирусные эффекты */
(function () {
  'use strict';

  const header = document.getElementById('siteHeader');
  const nav = document.getElementById('siteNav');
  const menuBtn = document.getElementById('menuBtn');
  const year = document.getElementById('year');
  const installNote = document.getElementById('installNote');
  let deferredInstallPrompt = null;

  if (year) year.textContent = new Date().getFullYear();

  // Header скролл эффект
  function onScroll() {
    if (header) header.classList.toggle('scrolled', window.scrollY > 20);
  }
  onScroll();
  window.addEventListener('scroll', onScroll, { passive: true });

  // Мобильное меню
  function closeMenu() {
    if (!nav || !menuBtn) return;
    nav.classList.remove('open');
    menuBtn.setAttribute('aria-expanded', 'false');
    menuBtn.setAttribute('aria-label', 'Открыть меню');
  }

  if (menuBtn && nav) {
    menuBtn.addEventListener('click', () => {
      const open = nav.classList.toggle('open');
      menuBtn.setAttribute('aria-expanded', String(open));
      menuBtn.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
    });
    nav.querySelectorAll('a').forEach((link) => link.addEventListener('click', closeMenu));
    document.addEventListener('click', (event) => {
      if (!nav.contains(event.target) && !menuBtn.contains(event.target)) closeMenu();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeMenu();
    });
  }

  // Индикатор прокрутки
  const progressBar = document.getElementById('scrollProgress');
  function updateProgress() {
    if (!progressBar) return;
    const max = document.documentElement.scrollHeight - window.innerHeight;
    const value = max > 0 ? (window.scrollY / max) * 100 : 0;
    progressBar.style.width = Math.max(0, Math.min(100, value)) + '%';
  }
  updateProgress();
  window.addEventListener('scroll', updateProgress, { passive: true });
  window.addEventListener('resize', updateProgress);

  // Анимированные цифры
  const counters = Array.from(document.querySelectorAll('[data-count]'));
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function animateCounter(element) {
    if (element.dataset.done === '1') return;
    element.dataset.done = '1';
    const target = Number(element.dataset.count || 0);
    const suffix = element.dataset.suffix || '';
    if (reduceMotion || !target) {
      element.textContent = target + suffix;
      return;
    }
    const started = performance.now();
    const duration = 1400;
    function frame(now) {
      const progress = Math.min(1, (now - started) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      element.textContent = Math.round(target * eased) + suffix;
      if (progress < 1) requestAnimationFrame(frame);
      else element.textContent = target + suffix;
    }
    requestAnimationFrame(frame);
  }
  if ('IntersectionObserver' in window) {
    const counterObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          animateCounter(entry.target);
          counterObserver.unobserve(entry.target);
        }
      });
    }, { threshold: 0.55 });
    counters.forEach((element) => counterObserver.observe(element));
  } else {
    counters.forEach(animateCounter);
  }

  // Появление секций при прокрутке
  const revealItems = Array.from(document.querySelectorAll('.reveal'));
  if ('IntersectionObserver' in window) {
    document.documentElement.classList.add('js');
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.1, rootMargin: '0px 0px -50px' });
    revealItems.forEach((item) => observer.observe(item));
  } else {
    revealItems.forEach((item) => item.classList.add('visible'));
  }

  // Аккордеон FAQ: открыт только один пункт
  const faqItems = Array.from(document.querySelectorAll('.faq-item'));
  faqItems.forEach((item) => {
    item.addEventListener('toggle', () => {
      if (!item.open) return;
      faqItems.forEach((other) => {
        if (other !== item) other.open = false;
      });
    });
  });

  // Подписка — модалка
  const modal = document.getElementById('subscriptionModal');
  const subscribeForm = document.getElementById('subscribeForm');
  const keyForm = document.getElementById('keyForm');
  const planInput = document.getElementById('subPlan');
  const modalTitle = document.getElementById('modalTitle');
  const modalLead = document.getElementById('modalLead');
  const subscribeResult = document.getElementById('subscribeResult');
  const keyResult = document.getElementById('keyResult');
  const pricingStatus = document.getElementById('pricingStatus');

  function setModalPlan(plan) {
    const isPremium = plan === 'premium';
    if (planInput) planInput.value = isPremium ? 'premium' : 'pro';
    if (modalTitle) modalTitle.textContent = isPremium ? 'Оформление PREMIUM' : 'Оформление PRO';
    if (modalLead) {
      modalLead.textContent = isPremium
        ? 'PREMIUM: все разделы, база знаний, прогнозы и 100 AI-запросов в день. Оставьте email — после подтверждения оплаты вы получите ключ.'
        : 'PRO: анализ графиков, сигналы, сравнение цен и 30 AI-запросов в день. Оставьте email — после подтверждения оплаты вы получите ключ.';
    }
  }

  function openModal(plan) {
    if (!modal) return;
    if (plan) {
      setModalPlan(plan);
    } else {
      if (modalTitle) modalTitle.textContent = 'Активация ключа';
      if (modalLead) modalLead.textContent = 'Введите ключ доступа, полученный после оплаты. Доступ откроется сразу.';
    }
    modal.classList.add('open');
    modal.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    const target = plan ? document.getElementById('subEmail') : document.getElementById('keyInput');
    if (target) setTimeout(() => target.focus(), 50);
  }

  function closeModal() {
    if (!modal) return;
    modal.classList.remove('open');
    modal.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
  }

  async function postJson(url, body) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.detail || 'Не удалось выполнить запрос');
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  document.querySelectorAll('[data-subscribe]').forEach((button) => {
    button.addEventListener('click', () => openModal(button.dataset.subscribe));
  });
  document.querySelectorAll('[data-open-key]').forEach((button) => {
    button.addEventListener('click', () => openModal(''));
  });
  document.querySelectorAll('[data-close-modal]').forEach((element) => {
    element.addEventListener('click', closeModal);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && modal && modal.classList.contains('open')) closeModal();
  });

  if (subscribeForm) {
    subscribeForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const submit = document.getElementById('subscribeSubmit');
      const email = document.getElementById('subEmail');
      const note = document.getElementById('subNote');
      if (subscribeResult) {
        subscribeResult.textContent = '';
        subscribeResult.classList.remove('error');
      }
      if (submit) submit.disabled = true;
      try {
        const data = await postJson('/api/subscription/request', {
          email: email ? email.value.trim() : '',
          plan: planInput ? planInput.value : 'pro',
          note: note ? note.value.trim() : '',
        });
        if (subscribeResult) subscribeResult.textContent = data.message || 'Заявка принята. Мы свяжемся с вами.';
        const chosenPlan = planInput ? planInput.value : 'pro';
        subscribeForm.reset();
        setModalPlan(chosenPlan);
      } catch (error) {
        if (subscribeResult) {
          subscribeResult.textContent = error.message;
          subscribeResult.classList.add('error');
        }
      } finally {
        if (submit) submit.disabled = false;
      }
    });
  }

  if (keyForm) {
    keyForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const submit = document.getElementById('keySubmit');
      const input = document.getElementById('keyInput');
      if (keyResult) {
        keyResult.textContent = '';
        keyResult.classList.remove('error');
      }
      if (submit) submit.disabled = true;
      try {
        await postJson('/api/subscription/activate', {
          key: input ? input.value.trim() : '',
        });
        if (keyResult) keyResult.textContent = 'Ключ активирован. Открываем терминал…';
        setTimeout(() => { window.location.href = '/app'; }, 600);
      } catch (error) {
        if (error.status === 401 && error.data && error.data.auth_url) {
          window.location.href = error.data.auth_url;
          return;
        }
        if (keyResult) {
          keyResult.textContent = error.message;
          keyResult.classList.add('error');
        }
      } finally {
        if (submit) submit.disabled = false;
      }
    });
  }

  if (pricingStatus) {
    fetch('/api/subscription', { headers: { Accept: 'application/json' } })
      .then((response) => response.json())
      .then((data) => {
        if (data && data.active) {
          pricingStatus.textContent = `Подписка ${data.plan_name || data.plan} активна до ${String(data.expires_at_iso || '').slice(0, 10)}.`;
        } else if (data && data.full_access) {
          pricingStatus.textContent = 'Доступ к терминалу открыт.';
        }
      })
      .catch(() => {});
  }

  // PWA
  function registerServiceWorker() {
    if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  function isStandalone() {
    return window.matchMedia('(display-mode: standalone)').matches
      || window.navigator.standalone === true;
  }

  function hideInstallButtons() {
    document.querySelectorAll('[data-install-app]').forEach((button) => {
      button.hidden = true;
    });
    if (installNote) installNote.textContent = 'Приложение уже установлено — запускайте его с рабочего стола.';
  }

  async function installApp() {
    if (deferredInstallPrompt) {
      deferredInstallPrompt.prompt();
      try {
        await deferredInstallPrompt.userChoice;
      } catch (error) {
        // Пользователь мог закрыть диалог.
      }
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

  document.querySelectorAll('[data-install-app]').forEach((button) => {
    button.addEventListener('click', installApp);
  });

  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
    if (installNote) installNote.textContent = 'Приложение готово к установке. Нажмите «Установить PWA».';
  });

  window.addEventListener('appinstalled', () => {
    deferredInstallPrompt = null;
    hideInstallButtons();
  });

  if (isStandalone()) hideInstallButtons();
  registerServiceWorker();

  // Вирусный эффект: пульсирующая кнопка главного действия
  const primaryBtns = document.querySelectorAll('.btn-primary');
  primaryBtns.forEach(btn => {
    btn.addEventListener('mouseenter', () => {
      btn.style.boxShadow = '0 0 0 1px rgba(0,255,102,.4), 0 15px 55px rgba(0,255,102,.45)';
    });
    btn.addEventListener('mouseleave', () => {
      btn.style.boxShadow = '';
    });
  });
})();