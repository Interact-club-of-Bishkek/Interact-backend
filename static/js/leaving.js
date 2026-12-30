/* Анкета ухода из клуба.
 *
 * <div data-leaving></div>                 — волонтёр: кнопка «Уйти из клуба» и окно с анкетой, её можно забрать
 * <div data-leaving="manage"></div>        — президент: кто уходит, почему, решение «ушёл» или «остаётся»
 * <span data-leaving-count hidden></span>  — сколько анкет ждёт решения
 *
 * loadLeaving() обновляет данные при открытии вкладки или настроек. data-leaving="en" включает английские
 * подписи, после смены языка вызовите renderLeaving(). Стили mt-* берутся из meetings.js. Нужен auth.js.
 * Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/leaving/';
    const TEXTS = {
        ru: {
            open: 'Уйти из клуба', waiting: 'Анкета ухода отправлена', title: 'Почему Вы уходите?',
            intro: 'Ответ увидят только президент и администраторы сайта. Вход отключится, когда президент подтвердит уход, баллы и история сохранятся.',
            reason: 'Главная причина', pick: 'Выберите причину', text: 'Расскажите коротко своими словами',
            send: 'Отправить анкету', close: 'Закрыть', sent: 'Анкета у президента. Пока решения нет, Вы можете передумать.',
            withdraw: 'Я остаюсь, забрать анкету', offline: 'Нет связи. Проверьте интернет и попробуйте ещё раз.',
            reasons: { time: 'Не хватает времени, учёба', work: 'Работа', moving: 'Переезд', interest: 'Стало неинтересно', people: 'Отношения в команде', other: 'Другое' },
        },
        en: {
            open: 'Leave the club', waiting: 'Leaving form sent', title: 'Why are you leaving?',
            intro: 'Only the president and the site administrators will see your answer. Your account is switched off once the president confirms, your points and history are kept.',
            reason: 'Main reason', pick: 'Choose a reason', text: 'Tell us briefly in your own words',
            send: 'Send the form', close: 'Close', sent: 'The president has your form. You can change your mind until they reply.',
            withdraw: 'I am staying, take the form back', offline: 'No connection. Check the internet and try again.',
            reasons: { time: 'Not enough time, studies', work: 'Work', moving: 'Moving away', interest: 'Lost interest', people: 'Relations in the team', other: 'Other' },
        },
    };
    const FILTERS = { new: 'Ждут решения', left: 'Ушли', stayed: 'Остались' };
    const EMPTY = { new: 'Сейчас никто не уходит.', left: 'Здесь пока пусто.', stayed: 'Здесь пока пусто.' };
    const box = document.querySelector('[data-leaving]');
    if (!box) return;
    const manage = box.dataset.leaving === 'manage';
    const texts = () => TEXTS[box.dataset.leaving === 'en' ? 'en' : 'ru'];

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }

    function button(label, kind, action) {
        const node = el('button', `mt-btn mt-${kind}`, label);
        node.type = 'button';
        if (action) node.addEventListener('click', action);
        return node;
    }

    const alertLine = () => {
        const node = el('p', 'mt-error');
        node.setAttribute('role', 'alert');
        return node;
    };

    async function request(path = '', method = 'GET', body) {
        let res;
        try {
            res = await authFetch(API + path, {
                method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body),
            });
        } catch (err) {
            throw new Error(texts().offline);
        }
        const data = res.status === 204 ? null : await res.json().catch(() => ({}));
        if (!res.ok) throw Object.assign(new Error([Object.values(data)[0]].flat()[0] || `Ошибка ${res.status}`), { status: res.status });
        return data;
    }

    // Пока идёт запрос, кнопка выключена, ошибка видна рядом
    async function run(node, error, action) {
        node.disabled = true;
        error.textContent = '';
        try {
            await action();
        } catch (err) {
            error.textContent = err.message;
        }
        node.disabled = false;
    }

    // ---------- волонтёр ----------

    let mine = null;
    let allowed = false; // анкета только для участников клуба, остальным кнопку не показываем
    const dialog = el('dialog', 'lv-dialog');
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });

    function writeForm() {
        const t = texts();
        const reason = Object.assign(el('select', 'mt-input', new Option(t.pick, ''),
            ...Object.entries(t.reasons).map(([key, label]) => new Option(label, key))), { required: true });
        const text = Object.assign(el('textarea', 'mt-input'), { rows: 4, maxLength: 1000, required: true });
        const error = alertLine();
        const submit = button(t.send, 'yes');
        submit.type = 'submit';
        const form = el('form', '',
            el('h3', 'mt-title', t.title), el('p', 'mt-muted', t.intro),
            el('label', 'mt-field', el('span', '', t.reason), reason),
            el('label', 'mt-field', el('span', '', t.text), text),
            error, el('div', 'mt-actions', submit, button(t.close, 'plain', () => dialog.close())));
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(submit, error, async () => {
                mine = (await request('', 'POST', { reason: reason.value, text: text.value })).form;
                renderMine();
            });
        });
        return form;
    }

    function sentForm() {
        const t = texts();
        const error = alertLine();
        const withdraw = button(t.withdraw, 'yes', () => run(withdraw, error, async () => {
            await request('', 'DELETE');
            mine = null;
            dialog.close();
            renderMine();
        }));
        return el('div', '',
            el('h3', 'mt-title', t.waiting), el('p', 'mt-muted', t.sent),
            el('p', 'mt-state', t.reasons[mine.reason]), el('p', 'mt-text', mine.text),
            error, el('div', 'mt-actions', withdraw, button(t.close, 'plain', () => dialog.close())));
    }

    function renderMine() {
        const t = texts();
        box.hidden = !allowed;
        const open = el('button', 'lv-open', mine ? t.waiting : t.open);
        open.type = 'button';
        open.addEventListener('click', () => {
            dialog.replaceChildren(mine ? sentForm() : writeForm());
            dialog.showModal();
        });
        box.replaceChildren(open);
        if (dialog.open) dialog.replaceChildren(mine ? sentForm() : writeForm());
    }

    async function loadMine() {
        try {
            mine = (await request()).form;
            allowed = true;
        } catch (err) {
            if (err.status) allowed = false;
        }
        // Открытое окно не трогаем, иначе пропал бы набранный текст
        if (!dialog.open) renderMine();
    }

    // ---------- президент ----------

    let data = null;
    let problem = '';
    let filter = 'new';

    const day = (value) => new Intl.DateTimeFormat('ru-RU', {
        timeZone: 'Asia/Bishkek', day: 'numeric', month: 'long', year: 'numeric',
    }).format(new Date(value));

    function decisions(item, error) {
        const decide = (node, status) => run(node, error, async () => {
            await request(`${item.id}/decision/`, 'POST', { status });
            await loadAll();
        });
        let sure = false;
        const left = button('Подтвердить уход', 'no', () => {
            if (!sure) { sure = true; left.textContent = 'Точно? Вход отключится'; return; }
            decide(left, 'left');
        });
        const stays = button('Остаётся в клубе', 'yes', () => decide(stays, 'stayed'));
        return el('div', 'mt-actions', stays, left);
    }

    function card(item) {
        const error = alertLine();
        const phone = item.phone ? Object.assign(el('a', 'lv-phone', item.phone), { href: `tel:${item.phone.replace(/[^+\d]/g, '')}` }) : null;
        return el('article', 'mt-card lv-card',
            el('h3', 'mt-title', item.name),
            el('p', 'mt-muted', [item.directions.join(', ') || 'Без направления', day(item.created_at)].join(' · ')),
            phone,
            el('p', 'mt-state', TEXTS.ru.reasons[item.reason]),
            el('p', 'mt-text', item.text),
            item.closed_at ? el('p', 'mt-muted', `${item.status === 'left' ? 'Уход подтверждён' : 'Остаётся в клубе'}: ${day(item.closed_at)}`) : null,
            item.status === 'new' ? decisions(item, error) : null, error);
    }

    function renderAll() {
        const waiting = data ? data.items.filter((item) => item.status === 'new').length : 0;
        document.querySelectorAll('[data-leaving-count]').forEach((node) => {
            node.textContent = waiting;
            node.hidden = !waiting;
        });
        if (!data) {
            box.replaceChildren(el('p', problem ? 'mt-error' : 'mt-muted', problem || 'Загружаем…'));
            return;
        }
        const reasons = data.reasons.filter((reason) => reason.count);
        const shown = data.items.filter((item) => item.status === filter);
        const tabs = Object.entries(FILTERS).map(([key, label]) => {
            const node = el('button', '', `${label} ${data.items.filter((item) => item.status === key).length}`);
            node.type = 'button';
            node.setAttribute('aria-pressed', String(key === filter));
            node.addEventListener('click', () => { filter = key; renderAll(); });
            return node;
        });
        box.replaceChildren(...[
            problem ? el('p', 'mt-error', problem) : null,
            reasons.length ? el('section', 'mt-card lv-card',
                el('h3', 'mt-title', 'Почему уходят'),
                el('ul', 'lv-reasons', ...reasons.map((reason) => el('li', '', el('span', '', TEXTS.ru.reasons[reason.key]), el('b', '', String(reason.count))))),
                el('p', 'mt-muted', 'Считаются все, кто ушёл или ждёт решения. Кто остался, не считается.')) : null,
            el('div', 'lv-tabs', ...tabs),
            ...(shown.length ? shown.map(card) : [el('p', 'mt-muted', EMPTY[filter])]),
        ].filter(Boolean));
    }

    async function loadAll() {
        try {
            data = await request('all/');
            problem = '';
        } catch (err) {
            problem = err.message;
        }
        renderAll();
    }

    document.head.append(el('style', '', `
        [data-leaving-count] { display: inline-block; box-sizing: border-box; min-width: 22px; padding: 0 6px; border-radius: 11px; background: #dc2626; color: #fff; font: 700 12px/22px system-ui,-apple-system,sans-serif; text-align: center; }
        [data-leaving-count][hidden] { display: none; }
        .lv-open { display: block; width: 100%; min-height: 44px; border: 0; background: transparent; color: var(--text-muted, inherit); font: inherit; font-size: 14px; font-weight: 600; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
        .lv-dialog { box-sizing: border-box; width: min(480px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); margin: auto; padding: 24px; overflow-y: auto; border: 1px solid rgba(128,140,160,.35); border-radius: 24px; background: var(--bg-surface, #121824); color: var(--text-main, #fff); font-size: 15px; line-height: 1.45; overflow-wrap: anywhere; }
        .lv-dialog::backdrop { background: rgba(0,0,0,.65); }
        .lv-card { max-width: 720px; }
        .lv-phone { display: inline-flex; align-items: center; min-height: 44px; color: #60a5fa; font-weight: 700; }
        .lv-reasons { margin: 8px 0 0; padding: 0; list-style: none; }
        .lv-reasons li { display: flex; justify-content: space-between; gap: 16px; padding: 10px 0; border-top: 1px solid rgba(128,140,160,.25); } .lv-reasons li:first-child { border-top: 0; }
        .lv-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0; }
        .lv-tabs button { min-height: 44px; padding: 0 18px; border: 1px solid rgba(128,140,160,.5); border-radius: 14px; background: transparent; color: inherit; font: inherit; font-size: 15px; font-weight: 700; cursor: pointer; }
        .lv-tabs [aria-pressed=true] { border-color: #2563EB; background: #2563EB; color: #fff; }
    `));

    window.loadLeaving = manage ? loadAll : loadMine;
    window.renderLeaving = manage ? renderAll : () => { if (!dialog.open) renderMine(); };
    if (manage) {
        if (localStorage.getItem('access')) loadAll(); // счётчик в меню виден сразу
    } else {
        box.hidden = true;
        document.body.append(dialog);
    }
})();
