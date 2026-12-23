/* Вкладка «Уведомления» в кабинете волонтёра и панели куратора.
 *
 * <div data-notifications></div>                 — список
 * <span data-notifications-count hidden></span>  — число новых, виден только если они есть
 * <div data-notifications-send></div>            — форма «написать волонтёрам» (президент, стили из meetings.js)
 *
 * При открытии вкладки вызовите openNotifications(): список обновится, новые отметятся прочитанными.
 * data-notifications="en" включает английские подписи; после смены языка вызовите renderNotifications().
 * Нужен auth.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/notifications/';
    const TEXTS = {
        ru: {
            empty: 'Уведомлений пока нет. Здесь появятся собрания, новые проекты и начисленные баллы.',
            failed: 'Не удалось загрузить уведомления. Откройте вкладку ещё раз.', fresh: 'Новое', open: 'Открыть',
        },
        en: {
            empty: 'No notifications yet. Meetings, new projects and points will appear here.',
            failed: 'Could not load notifications. Open the tab again.', fresh: 'New', open: 'Open',
        },
    };
    const box = document.querySelector('[data-notifications]');
    let items = null;
    let failed = false;

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children);
        return node;
    }

    function render() {
        const lang = box.dataset.notifications === 'en' ? 'en' : 'ru';
        const t = TEXTS[lang];
        if (failed || !items) {
            box.replaceChildren(...(failed ? [el('p', 'nt-muted', t.failed)] : []));
            return;
        }
        const when = new Intl.DateTimeFormat(lang === 'en' ? 'en-GB' : 'ru-RU', {
            timeZone: 'Asia/Bishkek', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit',
        });
        box.replaceChildren(...items.map((item) => {
            const card = el('article', item.is_read ? 'nt-card' : 'nt-card nt-new',
                el('p', 'nt-muted', when.format(new Date(item.created_at)), item.is_read ? '' : el('b', '', t.fresh)),
                el('h3', 'nt-title', item.title));
            if (item.text) card.append(el('p', 'nt-text', item.text));
            if (item.url && item.url !== location.pathname) {
                const link = el('a', 'nt-link', t.open);
                link.href = item.url;
                link.setAttribute('aria-label', `${t.open}: ${item.title}`);
                card.append(link);
            }
            return card;
        }));
        if (!items.length) box.append(el('p', 'nt-muted', t.empty));
    }

    function showCount(count) {
        document.querySelectorAll('[data-notifications-count]').forEach((node) => {
            node.textContent = count > 99 ? '99+' : count;
            node.hidden = !count;
        });
    }

    async function load() {
        try {
            const res = await authFetch(API);
            if (!res.ok) throw new Error(`Ошибка ${res.status}`);
            const data = await res.json();
            items = data.items;
            failed = false;
            showCount(data.unread);
        } catch (err) {
            console.warn('Уведомления:', err);
            failed = !items;
        }
        render();
    }

    async function open() {
        await load();
        if (failed || !items.some((item) => !item.is_read)) return;
        const res = await authFetch(API, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ up_to: items[0].id }),
        }).catch(() => null);
        if (res?.ok) showCount(0);
    }

    // ---------- президент пишет волонтёрам ----------

    function sendForm() {
        const field = (label, name, input) => {
            input.name = name;
            input.className = 'mt-input';
            return el('label', 'mt-field', el('span', '', label), input);
        };
        const direction = el('select', '', new Option('Весь клуб', ''));
        authFetch('/api/volunteer-directions/').then((res) => res.json()).then((data) => {
            (data.results || data).forEach((item) => direction.append(new Option(item.name, item.id)));
        }).catch(() => {});

        const status = el('p', '');
        status.setAttribute('role', 'status');
        const say = (text, ok) => { status.className = ok ? 'mt-state mt-ok' : 'mt-error'; status.textContent = text; };
        const submit = el('button', 'mt-btn mt-yes', 'Отправить');
        submit.type = 'submit';
        const form = el('form', 'mt-card mt-form',
            el('h3', 'mt-title', 'Написать волонтёрам'),
            field('Заголовок', 'title', Object.assign(el('input'), { type: 'text', required: true, maxLength: 100 })),
            field('Текст (не обязательно)', 'text', Object.assign(el('textarea'), { rows: 4, maxLength: 500 })),
            field('Кому', 'direction', direction),
            status, submit,
            el('p', 'mt-muted', 'Сообщение появится у волонтёров во вкладке «Уведомления» и придёт на телефон тем, кто включил уведомления. Отменить отправку нельзя.'));

        let sure = false;
        const reset = () => { sure = false; submit.textContent = 'Отправить'; };
        form.addEventListener('input', () => { reset(); status.textContent = ''; });
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (!sure) {
                sure = true;
                submit.textContent = `Точно отправить? Кому: ${direction.selectedOptions[0].text}`;
                return;
            }
            submit.disabled = true;
            const body = Object.fromEntries(new FormData(form));
            body.direction = body.direction || null;
            try {
                const res = await authFetch(`${API}send/`, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
                });
                const data = await res.json().catch(() => ({}));
                if (!res.ok) throw new Error([Object.values(data)[0]].flat()[0] || `Ошибка ${res.status}`);
                form.reset();
                say(`Отправлено. Получателей: ${data.sent}`, true);
            } catch (err) {
                say(err instanceof TypeError ? 'Нет связи. Проверьте интернет и попробуйте ещё раз.' : err.message, false);
            }
            submit.disabled = false;
            reset();
        });
        return form;
    }

    document.head.append(el('style', '', `
        [data-notifications-count] { display: inline-block; box-sizing: border-box; min-width: 22px; padding: 0 6px; border-radius: 11px; background: #dc2626; color: #fff; font: 700 12px/22px system-ui,-apple-system,sans-serif; text-align: center; }
        [data-notifications-count][hidden] { display: none; }
        .nt-dot { position: absolute; top: -6px; right: -6px; }
        .nt-card { max-width: 720px; margin-bottom: 12px; padding: 16px 20px; border: 1px solid rgba(128,140,160,.3); border-radius: 18px; background: rgba(128,140,160,.1); color: inherit; font-size: 15px; line-height: 1.45; overflow-wrap: anywhere; }
        .nt-new { border-color: #2563EB; }
        .nt-muted { margin: 0; font-size: 13px; opacity: .8; } .nt-muted b { margin-left: 10px; }
        .nt-title { margin: 4px 0 0; font-size: 17px; font-weight: 800; line-height: 1.3; }
        .nt-text { margin: 4px 0 0; white-space: pre-line; }
        .nt-link { display: inline-block; padding: 10px 0 2px; font-weight: 700; text-decoration: underline; }
    `));

    window.renderNotifications = render;
    window.openNotifications = open;

    if (!localStorage.getItem('access')) return;
    document.querySelector('[data-notifications-send]')?.append(sendForm());
    if (!box) return;
    load();
    // Приложение на телефоне остаётся открытым: вернулись в него — обновляем число новых
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') load();
    });
})();
