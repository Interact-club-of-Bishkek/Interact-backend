/* Установка сайта как приложения.
 *
 * Кнопка в шаблоне:  <div data-pwa-only hidden><button data-pwa-install>…</button></div>
 * data-pwa-only показывается, только пока сайт открыт в браузере, а не как приложение.
 * data-pwa-install="en" показывает инструкцию на английском.
 * Подключается только в кабинете волонтёра и панели кураторов (templates/pwa/_head.html):
 * посторонним посетителям сайта установку не предлагаем.
 * Ссылка с #install (/cabinet/#install) сразу открывает инструкцию тем, кто уже вошёл.
 */
(() => {
    'use strict';

    if ('serviceWorker' in navigator) {
        window.addEventListener('load', () => {
            navigator.serviceWorker.register('/sw.js').catch((err) => console.warn('Service worker:', err));
        });
    }

    const TEXTS = {
        ru: {
            title: 'Приложение Interact',
            lead: 'Иконка клуба появится на экране телефона, а сайт будет открываться на весь экран.',
            install: 'Установить',
            close: 'Закрыть',
            copy: 'Скопировать ссылку',
            copied: 'Ссылка скопирована',
            ios: [
                'Нажмите «Поделиться»: квадрат со стрелкой вверх. Если его не видно, сначала нажмите «•••».',
                'Прокрутите список и выберите «На экран „Домой“».',
                'Нажмите «Добавить».',
            ],
            iosNote: 'При первом запуске войдите в кабинет ещё раз: приложение хранит вход отдельно от браузера.',
            android: [
                'Откройте меню браузера: «⋮» или «☰».',
                'Выберите «Установить приложение» или «Добавить на главный экран».',
                'Подтвердите установку.',
            ],
            inapp: [
                'Сейчас сайт открыт внутри другого приложения, отсюда установить не получится.',
                'Скопируйте ссылку и откройте её в {browser}.',
                'Войдите в кабинет и снова нажмите «Установить приложение».',
            ],
            desktop: ['Откройте на телефоне {url}', 'Следуйте подсказке на экране.'],
        },
        en: {
            title: 'Interact app',
            lead: 'The club icon will appear on your phone screen and the site will open full screen.',
            install: 'Install',
            close: 'Close',
            copy: 'Copy link',
            copied: 'Link copied',
            ios: [
                'Tap Share: the square with an arrow pointing up. If you don’t see it, tap “•••” first.',
                'Scroll the list and choose “Add to Home Screen”.',
                'Tap “Add”.',
            ],
            iosNote: 'Sign in again the first time you open the app: it keeps its own login, separate from the browser.',
            android: [
                'Open the browser menu: “⋮” or “☰”.',
                'Choose “Install app” or “Add to Home screen”.',
                'Confirm the installation.',
            ],
            inapp: [
                'The site is open inside another app, so it can’t be installed from here.',
                'Copy the link and open it in {browser}.',
                'Sign in and tap “Install the app” again.',
            ],
            desktop: ['Open {url} on your phone', 'Follow the hint on the screen.'],
        },
    };

    const ua = navigator.userAgent;
    // iPad представляется как Mac, отличаем по сенсорному экрану
    const isIOS = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
    const isAndroid = /Android/.test(ua);
    const isInApp = /Instagram|FBAN|FBAV|BytedanceWebview|musical_ly|Telegram|; wv\)/.test(ua)
        || (isIOS && !/Safari\//.test(ua));
    const isStandalone = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
    const installUrl = `${location.origin}${location.pathname}#install`;

    let installPrompt = null;
    let closeModal = null;

    const toggleButtons = (visible) => {
        document.querySelectorAll('[data-pwa-only]').forEach((el) => { el.hidden = !visible; });
    };

    async function install(lang) {
        if (!installPrompt) return openModal(lang);
        const prompt = installPrompt;
        installPrompt = null; // браузер разрешает показать каждое предложение один раз
        prompt.prompt();
        await prompt.userChoice;
    }

    function openModal(lang) {
        if (closeModal) closeModal();
        const t = TEXTS[lang] || TEXTS.ru;
        const mode = installPrompt ? 'prompt'
            : isInApp ? 'inapp' : isIOS ? 'ios' : isAndroid ? 'android' : 'desktop';

        const make = (tag, className, text) => {
            const el = document.createElement(tag);
            el.className = className;
            if (text) el.textContent = text;
            return el;
        };

        const overlay = make('div', 'pwa-overlay');
        const card = make('div', 'pwa-card');
        card.setAttribute('role', 'dialog');
        card.setAttribute('aria-modal', 'true');
        card.setAttribute('aria-label', t.title);

        const close = make('button', 'pwa-close', '×');
        close.type = 'button';
        close.setAttribute('aria-label', t.close);

        const icon = make('img', 'pwa-icon');
        icon.src = '/static/img/pwa/icon-192.png';
        icon.alt = '';

        card.append(close, icon, make('h2', 'pwa-title', t.title), make('p', 'pwa-lead', t.lead));

        if (mode !== 'prompt') {
            const list = make('ol', 'pwa-steps');
            t[mode].forEach((step) => {
                const text = step
                    .replace('{browser}', isIOS ? 'Safari' : 'Chrome')
                    .replace('{url}', installUrl.replace(/^https?:\/\//, ''));
                list.append(make('li', '', text));
            });
            card.append(list);
        }
        if (mode === 'ios') card.append(make('p', 'pwa-note', t.iosNote));

        if (mode === 'prompt' || mode === 'inapp') {
            const action = make('button', 'pwa-action', mode === 'prompt' ? t.install : t.copy);
            action.type = 'button';
            action.addEventListener('click', async () => {
                if (mode === 'prompt') {
                    closeModal();
                    install(lang);
                } else if (await copyText(installUrl)) {
                    action.textContent = t.copied;
                }
            });
            card.append(action);
        }

        const opener = document.activeElement;
        const onKey = (event) => { if (event.key === 'Escape') closeModal(); };
        closeModal = () => {
            overlay.remove();
            document.removeEventListener('keydown', onKey);
            closeModal = null;
            if (opener && opener.focus) opener.focus();
        };
        close.addEventListener('click', () => closeModal());
        overlay.addEventListener('click', (event) => { if (event.target === overlay) closeModal(); });
        document.addEventListener('keydown', onKey);

        addStyles();
        overlay.append(card);
        document.body.append(overlay);
        close.focus();
    }

    async function copyText(text) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (err) {
            // Встроенные браузеры часто запрещают clipboard API
            const input = document.createElement('textarea');
            input.value = text;
            input.style.cssText = 'position:fixed;opacity:0';
            document.body.append(input);
            input.select();
            const ok = document.execCommand('copy');
            input.remove();
            return ok;
        }
    }

    function addStyles() {
        if (document.getElementById('pwa-styles')) return;
        const style = document.createElement('style');
        style.id = 'pwa-styles';
        style.textContent = `
            .pwa-overlay { position: fixed; inset: 0; z-index: 10000; display: flex; align-items: flex-end; justify-content: center; padding: 16px; background: rgba(0,0,0,.7); font-family: system-ui, -apple-system, sans-serif; }
            .pwa-card { position: relative; box-sizing: border-box; width: 100%; max-width: 400px; max-height: 100%; overflow-y: auto; padding: 28px 24px 24px; border: 1px solid rgba(255,255,255,.12); border-radius: 24px; background: #121212; color: #fff; text-align: center; }
            .pwa-close { position: absolute; top: 10px; right: 10px; width: 44px; height: 44px; border: 0; background: none; color: #9ca3af; font-size: 28px; line-height: 1; cursor: pointer; }
            .pwa-icon { display: block; width: 72px; height: 72px; margin: 0 auto 14px; }
            .pwa-title { margin: 0 0 6px; font-size: 20px; font-weight: 700; }
            .pwa-lead, .pwa-note { margin: 0; color: #9ca3af; font-size: 14px; line-height: 1.5; }
            .pwa-steps { margin: 20px 0 0; padding: 0; list-style: none; counter-reset: pwa; text-align: left; }
            .pwa-steps li { position: relative; min-height: 28px; margin-bottom: 14px; padding: 3px 0 0 42px; font-size: 15px; line-height: 1.45; overflow-wrap: anywhere; counter-increment: pwa; }
            .pwa-steps li::before { content: counter(pwa); position: absolute; left: 0; top: 0; width: 28px; height: 28px; border-radius: 50%; background: #2563EB; font-size: 14px; font-weight: 700; line-height: 28px; text-align: center; }
            .pwa-note { padding-top: 14px; border-top: 1px solid rgba(255,255,255,.1); text-align: left; }
            .pwa-action { width: 100%; margin-top: 20px; padding: 14px; border: 0; border-radius: 14px; background: #2563EB; color: #fff; font: inherit; font-size: 16px; font-weight: 600; cursor: pointer; }
            @media (min-width: 640px) { .pwa-overlay { align-items: center; } }
        `;
        document.head.append(style);
    }

    if (isStandalone) return;

    window.addEventListener('beforeinstallprompt', (event) => {
        event.preventDefault();
        installPrompt = event;
    });
    window.addEventListener('appinstalled', () => {
        installPrompt = null;
        if (closeModal) closeModal();
        toggleButtons(false);
    });

    document.addEventListener('click', (event) => {
        const button = event.target.closest('[data-pwa-install]');
        if (button) install(button.dataset.pwaInstall);
    });

    const openFromHash = () => {
        if (location.hash === '#install' && localStorage.getItem('access')) openModal(localStorage.getItem('lang'));
    };
    window.addEventListener('hashchange', openFromHash);
    toggleButtons(true);
    openFromHash();
})();
