/* Уведомления в приложении (Web Push).
 *
 * Кнопка в шаблоне: <div data-push-only hidden><button data-push-toggle><span data-push-label></span></button></div>
 * Блок показывается, только если телефон умеет уведомления и на сервере задан ключ.
 * На iPhone они работают лишь в установленном приложении (iOS 16.4 и новее).
 * data-push-toggle="en" включает английские подписи; после смены языка вызовите renderPush().
 */
(() => {
    'use strict';

    const key = document.querySelector('meta[name="push-key"]')?.content;
    const supported = key && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
    window.renderPush = () => {};
    window.disconnectPush = async () => {};
    if (!supported) return;

    const TEXTS = {
        ru: {
            on: 'Уведомления включены', off: 'Включить уведомления', busy: 'Подождите…',
            denied: 'Уведомления запрещены в настройках телефона', failed: 'Не получилось. Попробовать ещё раз',
            ask: 'Присылать уведомления о собраниях, проектах и баллах?', yes: 'Включить', no: 'Не сейчас',
        },
        en: {
            on: 'Notifications are on', off: 'Turn on notifications', busy: 'Please wait…',
            denied: 'Notifications are blocked in phone settings', failed: 'Something went wrong. Try again',
            ask: 'Get notifications about meetings, projects and points?', yes: 'Turn on', no: 'Not now',
        },
    };
    const OFF_KEY = 'pushOff';       // человек сам выключил уведомления на этом телефоне
    const ASKED_KEY = 'pushAsked';   // предложение при первом запуске уже показывали

    let state = 'off';

    const texts = () => TEXTS[document.querySelector('[data-push-toggle]')?.dataset.pushToggle] || TEXTS.ru;

    function render() {
        document.querySelectorAll('[data-push-only]').forEach((el) => { el.hidden = false; });
        document.querySelectorAll('[data-push-label]').forEach((el) => { el.textContent = texts()[state]; });
        document.querySelectorAll('[data-push-toggle]').forEach((el) => {
            el.disabled = state === 'busy' || state === 'denied';
            el.setAttribute('aria-pressed', String(state === 'on'));
        });
    }
    const setState = (value) => { state = value; render(); };

    function keyBytes() {
        const base64 = key.replace(/-/g, '+').replace(/_/g, '/');
        return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    }

    async function subscribe() {
        const { pushManager } = await navigator.serviceWorker.ready;
        const options = { userVisibleOnly: true, applicationServerKey: keyBytes() };
        let subscription;
        try {
            subscription = await pushManager.subscribe(options);
        } catch (err) {
            // Подписка осталась от старого ключа сервера
            const old = await pushManager.getSubscription();
            if (!old) throw err;
            await old.unsubscribe();
            subscription = await pushManager.subscribe(options);
        }
        const res = await authFetch('/api/push/subscription/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(subscription),
        });
        if (!res.ok) throw new Error(`Подписка не сохранена: ${res.status}`);
    }

    async function unsubscribe() {
        const registration = await navigator.serviceWorker.getRegistration();
        const subscription = await registration?.pushManager.getSubscription();
        if (!subscription) return;
        await Promise.allSettled([
            subscription.unsubscribe(),
            authFetch('/api/push/subscription/', {
                method: 'DELETE',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ endpoint: subscription.endpoint }),
            }),
        ]);
    }

    async function enable() {
        setState('busy');
        try {
            const permission = await Notification.requestPermission();
            if (permission !== 'granted') return setState(permission === 'denied' ? 'denied' : 'off');
            await subscribe();
            localStorage.removeItem(OFF_KEY);
            setState('on');
        } catch (err) {
            console.warn('Push:', err);
            setState('failed');
        }
    }

    async function disable() {
        setState('busy');
        localStorage.setItem(OFF_KEY, '1');
        await unsubscribe().catch((err) => console.warn('Push:', err));
        setState('off');
    }

    // Один раз предлагаем включить уведомления в установленном приложении:
    // системный запрос телефон показывает только после нажатия.
    function offer() {
        const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
        if (!installed || Notification.permission !== 'default' || localStorage.getItem(ASKED_KEY)) return;

        const t = texts();
        const box = document.createElement('div');
        box.setAttribute('role', 'dialog');
        box.setAttribute('aria-label', t.ask);
        box.style.cssText = 'position:fixed;left:16px;right:16px;bottom:16px;z-index:1500;max-width:400px;margin:0 auto;padding:20px;border:1px solid rgba(255,255,255,.12);border-radius:20px;background:#121212;color:#fff;font:15px/1.45 system-ui,-apple-system,sans-serif;box-shadow:0 20px 40px rgba(0,0,0,.6)';
        const text = document.createElement('p');
        text.textContent = t.ask;
        text.style.cssText = 'margin:0 0 16px';
        const row = document.createElement('div');
        row.style.cssText = 'display:flex;gap:10px';
        const button = (label, background, onClick) => {
            const el = document.createElement('button');
            el.type = 'button';
            el.textContent = label;
            el.style.cssText = `flex:1;padding:12px;border:0;border-radius:12px;background:${background};color:#fff;font:600 15px system-ui,-apple-system,sans-serif;cursor:pointer`;
            el.addEventListener('click', () => {
                localStorage.setItem(ASKED_KEY, '1');
                box.remove();
                onClick();
            });
            return el;
        };
        row.append(button(t.no, 'rgba(255,255,255,.1)', () => {}), button(t.yes, '#2563EB', enable));
        box.append(text, row);
        document.body.append(box);
    }

    document.addEventListener('click', (event) => {
        if (!event.target.closest('[data-push-toggle]')) return;
        if (state === 'on') disable(); else enable();
    });

    window.renderPush = render;
    window.disconnectPush = () => Promise.race([
        unsubscribe().catch(() => {}),
        new Promise((resolve) => { setTimeout(resolve, 2000); }), // без сети выход не должен зависнуть
    ]);

    if (Notification.permission === 'denied') return setState('denied');
    render();
    if (!localStorage.getItem('access')) return;
    if (Notification.permission === 'granted' && !localStorage.getItem(OFF_KEY)) {
        // Подтверждаем подписку при каждом открытии: браузер мог её сменить, а войти мог другой человек
        subscribe().then(() => setState('on'), (err) => { console.warn('Push:', err); setState('off'); });
    } else {
        offer();
    }
})();
