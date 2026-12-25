/* Книга жалоб и идей.
 *
 * <div data-feedback></div>                 — волонтёр и куратор: написать президенту, увидеть ответы и публичные обращения
 * <div data-feedback="manage"></div>        — президент: все обращения, статус, ответ, удаление
 * <span data-feedback-count hidden></span>  — сколько новых обращений ждёт президента
 *
 * loadFeedback() обновляет список при открытии вкладки. data-feedback="en" включает английские подписи,
 * после смены языка вызовите renderFeedback(). Стили mt-* берутся из meetings.js. Нужен auth.js.
 * Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/feedback/';
    const TEXTS = {
        ru: {
            write: 'Написать президенту', goes: 'Все обращения идут президенту. Жалобу увидит только он и администраторы сайта.',
            kinds: { idea: 'Идея', complaint: 'Жалоба' }, title: 'Коротко, о чём', text: 'Подробности (не обязательно)',
            public: 'Публично: увидит весь клуб и сможет поддержать',
            anonymous: 'Анонимно: имя не увидит никто, даже президент',
            send: 'Отправить', sent: 'Отправлено президенту. Когда придёт ответ, Вы получите уведомление.',
            statuses: { new: 'Новое', review: 'Рассматриваем', accepted: 'Берём в работу', done: 'Сделано', declined: 'Не сейчас' },
            tabs: { mine: 'Мои', public: 'Публичные' }, isPublic: 'Публично', you: 'Вы', vote: 'Поддержать', nobody: 'Анонимно', reply: 'Ответ президента', remove: 'Удалить', sure: 'Точно удалить?',
            empty: { mine: 'Вы ещё ничего не писали.', public: 'Публичных обращений пока нет.' }, loading: 'Загружаем…',
            offline: 'Нет связи. Проверьте интернет и попробуйте ещё раз.',
        },
        en: {
            write: 'Write to the president', goes: 'Every message goes to the president. Only the president and the site administrators see complaints.',
            kinds: { idea: 'Idea', complaint: 'Complaint' }, title: 'In a few words', text: 'Details (optional)',
            public: 'Public: the whole club will see it and can support it',
            anonymous: 'Anonymous: nobody sees your name, not even the president',
            send: 'Send', sent: 'Sent to the president. You will be notified about the reply.',
            statuses: { new: 'New', review: 'Under review', accepted: 'We are on it', done: 'Done', declined: 'Not now' },
            tabs: { mine: 'Mine', public: 'Public' }, isPublic: 'Public', you: 'You', vote: 'Support', nobody: 'Anonymous', reply: 'The president’s reply', remove: 'Delete', sure: 'Delete for sure?',
            empty: { mine: 'You have not written anything yet.', public: 'No public messages yet.' }, loading: 'Loading…',
            offline: 'No connection. Check the internet and try again.',
        },
    };
    const FILTERS = {
        new: ['Новые', (item) => item.status === 'new'], complaint: ['Жалобы', (item) => item.kind === 'complaint'],
        idea: ['Идеи', (item) => item.kind === 'idea'], all: ['Все', () => true],
    };
    const box = document.querySelector('[data-feedback]');
    if (!box) return;
    const manage = box.dataset.feedback === 'manage';
    const lang = () => (box.dataset.feedback === 'en' ? 'en' : 'ru');
    let items = null;
    let problem = '';
    let filter = manage ? 'new' : 'mine';

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }

    function button(label, kind, action) {
        const node = el('button', `mt-btn mt-${kind}`, label);
        node.type = 'button';
        node.addEventListener('click', action);
        return node;
    }

    async function request(path, method = 'GET', body) {
        let res;
        try {
            res = await authFetch(API + path, {
                method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body),
            });
        } catch (err) {
            throw new Error(TEXTS[lang()].offline);
        }
        const data = res.status === 204 ? null : await res.json().catch(() => ({}));
        if (!res.ok) throw new Error([Object.values(data)[0]].flat()[0] || `Ошибка ${res.status}`);
        return data;
    }

    // Действие кнопки: пока идёт запрос, она выключена, ошибка видна рядом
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

    const live = (className, role) => {
        const node = el('p', className);
        node.setAttribute('role', role);
        return node;
    };
    const statusBadge = (status) => el('span', `fb-badge fb-${status}`, TEXTS[lang()].statuses[status]);

    // Переключатель из нескольких кнопок, выбрана одна
    function choice(options, value, onPick) {
        const nodes = Object.entries(options).map(([key, label]) => {
            const node = el('button', '', label);
            node.type = 'button';
            node.setAttribute('aria-pressed', String(key === value));
            node.addEventListener('click', () => {
                nodes.forEach((other) => other.setAttribute('aria-pressed', String(other === node)));
                onPick(key);
            });
            return node;
        });
        return el('div', 'fb-tabs', ...nodes);
    }

    // ---------- карточка ----------

    function voteButton(item, error) {
        const node = el('button', 'fb-vote');
        const draw = (fresh) => {
            node.replaceChildren(`▲ ${TEXTS[lang()].vote} `, el('b', '', String(fresh.votes)));
            node.setAttribute('aria-pressed', String(fresh.voted));
        };
        node.type = 'button';
        draw(item);
        // Порядок карточек не меняем, чтобы список не прыгал под пальцем
        node.addEventListener('click', () => run(node, error, async () => {
            const current = items.find((other) => other.id === item.id);
            const fresh = await request(`${item.id}/vote/`, 'POST', { voted: !current.voted });
            items = items.map((other) => (other.id === fresh.id ? fresh : other));
            draw(fresh);
        }));
        return node;
    }

    function removeButton(item, error) {
        const t = TEXTS[lang()];
        let sure = false;
        const node = button(t.remove, 'no', () => {
            if (!sure) { sure = true; node.textContent = t.sure; return; }
            run(node, error, async () => {
                await request(`${item.id}/`, 'DELETE');
                items = items.filter((other) => other.id !== item.id);
                renderList();
            });
        });
        return node;
    }

    function replyForm(item, badge, error) {
        const status = el('select', 'mt-input', ...Object.entries(TEXTS.ru.statuses).map(([key, label]) => new Option(label, key)));
        status.value = item.status;
        const reply = Object.assign(el('textarea', 'mt-input'), { rows: 2, maxLength: 1000, value: item.reply });
        const open = Object.assign(el('input'), { type: 'checkbox', checked: item.is_public });
        const done = live('mt-state mt-ok', 'status');
        const save = button('Сохранить и уведомить автора', 'yes', () => run(save, error, async () => {
            done.textContent = '';
            const fresh = await request(`${item.id}/reply/`, 'POST', {
                status: status.value, reply: reply.value.trim(), is_public: open.checked,
            });
            items = items.map((other) => (other.id === fresh.id ? fresh : other));
            badge.replaceWith(badge = statusBadge(fresh.status));
            done.textContent = 'Сохранено';
            showCount();
        }));
        return el('div', '',
            el('label', 'mt-field', el('span', '', 'Статус'), status),
            el('label', 'mt-field', el('span', '', 'Ответ автору (не обязательно)'), reply),
            item.is_public ? el('label', 'fb-check', open, el('span', '', 'Видно всему клубу. Снимите, чтобы скрыть')) : null,
            done, el('div', 'mt-actions', save, removeButton(item, error)));
    }

    function card(item) {
        const t = TEXTS[lang()];
        const error = live('mt-error', 'alert');
        const badge = statusBadge(item.status);
        const date = new Intl.DateTimeFormat(lang() === 'en' ? 'en-GB' : 'ru-RU', {
            timeZone: 'Asia/Bishkek', day: 'numeric', month: 'long',
        }).format(new Date(item.created_at));
        return el('article', 'mt-card fb-card',
            el('div', 'fb-badges', el('span', `fb-badge fb-${item.kind}`, t.kinds[item.kind]), badge,
                item.is_public ? el('span', 'fb-badge', t.isPublic) : null),
            el('h3', 'mt-title', item.title),
            item.text ? el('p', 'mt-text', item.text) : null,
            el('p', 'mt-muted', `${item.author || t.nobody}${item.mine ? ` (${t.you})` : ''} · ${date}${manage && item.is_public ? ` · ▲ ${item.votes}` : ''}`),
            manage ? replyForm(item, badge, error) : null,
            !manage && item.reply ? el('div', 'fb-reply', el('b', '', t.reply), el('p', 'mt-text', item.reply)) : null,
            manage ? null : el('div', 'mt-actions fb-own', item.is_public ? voteButton(item, error) : null,
                item.mine && item.status === 'new' ? removeButton(item, error) : null),
            error);
    }

    // ---------- написать ----------

    function writeForm() {
        const t = TEXTS[lang()];
        let kind = 'idea';
        const title = Object.assign(el('input', 'mt-input'), { type: 'text', required: true, maxLength: 100 });
        const text = Object.assign(el('textarea', 'mt-input'), { rows: 4, maxLength: 2000 });
        const open = Object.assign(el('input'), { type: 'checkbox' });
        const anonymous = Object.assign(el('input'), { type: 'checkbox' });
        const publicLabel = el('label', 'fb-check', open, el('span', '', t.public));
        const error = live('mt-error', 'alert');
        const done = live('mt-state mt-ok', 'status');
        const submit = el('button', 'mt-btn mt-yes', t.send);
        submit.type = 'submit';
        const form = el('form', 'mt-card mt-form',
            el('h3', 'mt-title', t.write),
            el('p', 'mt-muted', t.goes),
            choice(t.kinds, kind, (key) => {
                kind = key;
                publicLabel.hidden = kind === 'complaint'; // публичными бывают только идеи
            }),
            el('label', 'mt-field', el('span', '', t.title), title),
            el('label', 'mt-field', el('span', '', t.text), text),
            publicLabel,
            el('label', 'fb-check', anonymous, el('span', '', t.anonymous)), error, done, submit);
        form.addEventListener('input', () => { done.textContent = ''; });
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(submit, error, async () => {
                const item = await request('', 'POST', {
                    kind, title: title.value, text: text.value, is_anonymous: anonymous.checked, is_public: kind === 'idea' && open.checked,
                });
                form.reset();
                done.textContent = t.sent;
                items = [item, ...(items || [])];
                filter = 'mine';
                renderList();
            });
        });
        return form;
    }

    // ---------- список ----------

    const list = el('div', '');

    function showCount() {
        const count = manage && items ? items.filter(FILTERS.new[1]).length : 0;
        document.querySelectorAll('[data-feedback-count]').forEach((node) => {
            node.textContent = count;
            node.hidden = !count;
        });
    }

    function renderList() {
        const t = TEXTS[lang()];
        showCount();
        if (!items) {
            list.replaceChildren(el('p', problem ? 'mt-error' : 'mt-muted', problem || t.loading));
            return;
        }
        const labels = manage ? Object.fromEntries(Object.entries(FILTERS).map(([key, [label]]) => [key, label])) : t.tabs;
        const shown = items.filter(manage ? FILTERS[filter][1] : (item) => (filter === 'mine' ? item.mine : item.is_public));
        if (!manage && filter === 'public') shown.sort((a, b) => b.votes - a.votes);
        list.replaceChildren(
            choice(labels, filter, (key) => { filter = key; renderList(); }),
            ...(shown.length ? shown.map(card)
                : [el('p', 'mt-muted', !manage ? t.empty[filter] : filter === 'new' ? 'Новых обращений нет.' : 'Здесь пока пусто.')]));
    }

    function render() {
        // Форму пересоздаём только вместе с языком, иначе пропал бы набранный текст
        if (!manage && box.dataset.shown !== lang()) {
            box.dataset.shown = lang();
            box.replaceChildren(writeForm(), list);
        }
        renderList();
    }

    async function load() {
        try {
            items = await request('');
            problem = '';
        } catch (err) {
            problem = err.message;
        }
        render();
    }

    document.head.append(el('style', '', `
        [data-feedback-count] { display: inline-block; box-sizing: border-box; min-width: 22px; padding: 0 6px; border-radius: 11px; background: #dc2626; color: #fff; font: 700 12px/22px system-ui,-apple-system,sans-serif; text-align: center; }
        [data-feedback-count][hidden] { display: none; }
        .fb-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0; }
        .fb-tabs button { min-height: 44px; padding: 0 18px; border: 1px solid rgba(128,140,160,.5); border-radius: 14px; background: transparent; color: inherit; font: inherit; font-size: 15px; font-weight: 700; cursor: pointer; }
        .fb-tabs [aria-pressed=true] { border-color: #2563EB; background: #2563EB; color: #fff; }
        .fb-card { max-width: 720px; }
        .fb-badges { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
        .fb-badge { padding: 3px 10px; border-radius: 9px; background: #475569; color: #fff; font-size: 12px; font-weight: 700; }
        .fb-review { background: #92400e; } .fb-accepted { background: #1d4ed8; } .fb-done { background: #15803d; } .fb-complaint { background: #b91c1c; } .fb-idea { background: #6d28d9; }
        .fb-reply { margin-top: 12px; padding: 12px 14px; border-left: 3px solid #2563EB; border-radius: 0 12px 12px 0; background: rgba(37,99,235,.12); }
        .fb-check { display: flex; align-items: center; gap: 12px; min-height: 44px; margin-top: 8px; cursor: pointer; } .fb-check[hidden] { display: none; } .fb-check input { flex: none; width: 22px; height: 22px; accent-color: #2563EB; }
        .fb-own:empty { display: none; } .fb-own .mt-btn { flex: 0 1 auto; }
        .fb-vote { min-height: 44px; padding: 0 16px; border: 1px solid rgba(128,140,160,.5); border-radius: 14px; background: transparent; color: inherit; font: inherit; font-weight: 700; cursor: pointer; } .fb-vote[aria-pressed=true] { border-color: #2563EB; background: #2563EB; color: #fff; }
    `));

    window.loadFeedback = load;
    window.renderFeedback = render;
    if (manage) box.append(list);
    if (manage && localStorage.getItem('access')) load();
})();
