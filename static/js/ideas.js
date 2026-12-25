/* Ящик идей.
 *
 * <div data-ideas></div>                 — волонтёр и куратор: предложить, посмотреть, проголосовать
 * <div data-ideas="manage"></div>        — президент: статус, ответ, удаление
 * <span data-ideas-count hidden></span>  — сколько новых идей ждёт президента
 *
 * loadIdeas() обновляет список при открытии вкладки. data-ideas="en" включает английские подписи,
 * после смены языка вызовите renderIdeas(). Стили mt-* берутся из meetings.js. Нужен auth.js.
 * Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/ideas/';
    const TEXTS = {
        ru: {
            suggest: 'Предложить идею', title: 'Идея в двух словах', text: 'Подробности (не обязательно)',
            anonymous: 'Анонимно: имя не увидит никто, даже президент', private: 'Показать только президенту',
            send: 'Отправить', sent: 'Идея отправлена. Когда президент ответит, придёт уведомление.',
            tabs: { popular: 'Популярные', fresh: 'Новые', mine: 'Мои' },
            statuses: { new: 'Новая', review: 'Рассматриваем', accepted: 'Берём в работу', done: 'Сделано', declined: 'Не сейчас' },
            nobody: 'Анонимно', onlyPresident: 'только президенту', you: 'Вы', reply: 'Ответ президента',
            vote: 'Поддержать', remove: 'Удалить', sure: 'Точно удалить?',
            empty: 'Идей пока нет. Предложите первую!', emptyMine: 'Вы ещё ничего не предлагали.',
            offline: 'Нет связи. Проверьте интернет и попробуйте ещё раз.', loading: 'Загружаем идеи…',
        },
        en: {
            suggest: 'Suggest an idea', title: 'Your idea in a few words', text: 'Details (optional)',
            anonymous: 'Anonymous: nobody sees your name, not even the president', private: 'Show to the president only',
            send: 'Send', sent: 'Idea sent. You will be notified when the president replies.',
            tabs: { popular: 'Popular', fresh: 'New', mine: 'Mine' },
            statuses: { new: 'New', review: 'Under review', accepted: 'We are doing it', done: 'Done', declined: 'Not now' },
            nobody: 'Anonymous', onlyPresident: 'president only', you: 'You', reply: 'The president’s reply',
            vote: 'Support', remove: 'Delete', sure: 'Delete for sure?',
            empty: 'No ideas yet. Suggest the first one!', emptyMine: 'You have not suggested anything yet.',
            offline: 'No connection. Check the internet and try again.', loading: 'Loading ideas…',
        },
    };
    const box = document.querySelector('[data-ideas]');
    if (!box) return;
    const manage = box.dataset.ideas === 'manage';
    const lang = () => (box.dataset.ideas === 'en' ? 'en' : 'ru');
    let ideas = null;
    let problem = '';
    let tab = manage ? 'fresh' : 'popular';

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

    // Действие кнопки: пока идёт запрос, она выключена, ошибка видна в карточке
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

    const errorLine = () => {
        const node = el('p', 'mt-error');
        node.setAttribute('role', 'alert');
        return node;
    };
    const replace = (idea) => { ideas = ideas.map((item) => (item.id === idea.id ? idea : item)); };

    // ---------- карточка ----------

    function voteButton(idea, error) {
        const node = el('button', 'id-vote');
        const draw = (item) => {
            node.replaceChildren('▲', el('b', '', String(item.votes)));
            node.setAttribute('aria-pressed', String(item.voted));
            node.setAttribute('aria-label', `${TEXTS[lang()].vote}: ${item.title}. ${item.votes}`);
        };
        node.type = 'button';
        draw(idea);
        // Порядок карточек не меняем, чтобы список не прыгал под пальцем
        node.addEventListener('click', () => run(node, error, async () => {
            const current = ideas.find((item) => item.id === idea.id);
            const fresh = await request(`${idea.id}/vote/`, 'POST', { voted: !current.voted });
            replace(fresh);
            draw(fresh);
        }));
        return node;
    }

    function removeButton(idea, error) {
        const t = TEXTS[lang()];
        let sure = false;
        const node = button(t.remove, 'no', () => {
            if (!sure) { sure = true; node.textContent = t.sure; return; }
            run(node, error, async () => {
                await request(`${idea.id}/`, 'DELETE');
                ideas = ideas.filter((item) => item.id !== idea.id);
                renderList();
            });
        });
        return node;
    }

    const statusBadge = (status) => el('span', `id-status id-${status}`, TEXTS[lang()].statuses[status]);

    function replyForm(idea, badge, error) {
        const t = TEXTS.ru;
        const status = el('select', 'mt-input', ...Object.entries(t.statuses).map(([key, label]) => new Option(label, key)));
        status.value = idea.status;
        const reply = Object.assign(el('textarea', 'mt-input'), { rows: 2, maxLength: 1000, value: idea.reply });
        const done = el('p', 'mt-state mt-ok');
        done.setAttribute('role', 'status');
        const save = button('Сохранить и уведомить автора', 'yes', () => run(save, error, async () => {
            done.textContent = '';
            replace(await request(`${idea.id}/reply/`, 'POST', { status: status.value, reply: reply.value.trim() }));
            badge.replaceWith(badge = statusBadge(status.value));
            done.textContent = 'Сохранено';
            showCount();
        }));
        return el('div', '',
            el('label', 'mt-field', el('span', '', 'Статус'), status),
            el('label', 'mt-field', el('span', '', 'Ответ автору (не обязательно)'), reply),
            done, el('div', 'mt-actions', save, removeButton(idea, error)));
    }

    function card(idea) {
        const t = TEXTS[lang()];
        const error = errorLine();
        const badge = statusBadge(idea.status);
        const date = new Intl.DateTimeFormat(lang() === 'en' ? 'en-GB' : 'ru-RU', {
            timeZone: 'Asia/Bishkek', day: 'numeric', month: 'long',
        }).format(new Date(idea.created_at));
        const who = [idea.author || t.nobody, idea.mine ? `(${t.you})` : ''].filter(Boolean).join(' ');
        const meta = [who, date, idea.is_private ? t.onlyPresident : ''].filter(Boolean).join(' · ');
        const votes = manage
            ? el('span', 'id-vote', '▲', el('b', '', String(idea.votes)))
            : voteButton(idea, error);
        return el('article', 'mt-card id-card',
            idea.is_private ? null : votes,
            el('div', 'id-body',
                badge,
                el('h3', 'mt-title', idea.title),
                idea.text ? el('p', 'mt-text', idea.text) : null,
                el('p', 'mt-muted', meta),
                !manage && idea.reply ? el('div', 'id-reply', el('b', '', t.reply), el('p', 'mt-text', idea.reply)) : null,
                manage ? replyForm(idea, badge, error) : null,
                !manage && idea.mine && idea.status === 'new' ? el('div', 'mt-actions id-own', removeButton(idea, error)) : null,
                error));
    }

    // ---------- предложить ----------

    function suggestForm() {
        const t = TEXTS[lang()];
        const title = Object.assign(el('input', 'mt-input'), { type: 'text', required: true, maxLength: 100 });
        const text = Object.assign(el('textarea', 'mt-input'), { rows: 3, maxLength: 2000 });
        const check = (label) => {
            const input = Object.assign(el('input'), { type: 'checkbox' });
            return [input, el('label', 'id-check', input, el('span', '', label))];
        };
        const [anonymous, anonymousLabel] = check(t.anonymous);
        const [onlyPresident, privateLabel] = check(t.private);
        const error = errorLine();
        const done = el('p', 'mt-state mt-ok');
        done.setAttribute('role', 'status');
        const submit = el('button', 'mt-btn mt-yes', t.send);
        submit.type = 'submit';
        const form = el('form', 'mt-card mt-form',
            el('h3', 'mt-title', t.suggest),
            el('label', 'mt-field', el('span', '', t.title), title),
            el('label', 'mt-field', el('span', '', t.text), text),
            anonymousLabel, privateLabel, error, done, submit);
        form.addEventListener('input', () => { done.textContent = ''; });
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(submit, error, async () => {
                const idea = await request('', 'POST', {
                    title: title.value, text: text.value, is_anonymous: anonymous.checked, is_private: onlyPresident.checked,
                });
                form.reset();
                done.textContent = t.sent;
                ideas = [idea, ...(ideas || [])];
                tab = 'mine';
                renderList();
            });
        });
        return form;
    }

    // ---------- список ----------

    const list = el('div', '');

    function showCount() {
        const count = manage && ideas ? ideas.filter((idea) => idea.status === 'new').length : 0;
        document.querySelectorAll('[data-ideas-count]').forEach((node) => {
            node.textContent = count;
            node.hidden = !count;
        });
    }

    function renderList() {
        const t = TEXTS[lang()];
        showCount();
        if (!ideas) {
            list.replaceChildren(el('p', problem ? 'mt-error' : 'mt-muted', problem || t.loading));
            return;
        }
        const tabs = el('div', 'id-tabs', ...Object.entries(t.tabs).filter(([key]) => !manage || key !== 'mine').map(([key, label]) => {
            const node = el('button', '', label);
            node.type = 'button';
            node.setAttribute('aria-pressed', String(tab === key));
            node.addEventListener('click', () => { tab = key; renderList(); });
            return node;
        }));
        // С сервера идеи приходят от новых к старым
        let shown = [...ideas];
        if (tab === 'mine') shown = shown.filter((idea) => idea.mine);
        if (tab === 'popular') shown.sort((a, b) => b.votes - a.votes);
        if (tab === 'fresh' && manage) shown.sort((a, b) => (b.status === 'new') - (a.status === 'new'));
        const empty = tab === 'mine' ? t.emptyMine : manage ? 'Идей пока нет. Волонтёры предлагают их в кабинете.' : t.empty;
        list.replaceChildren(tabs, ...(shown.length ? shown.map(card) : [el('p', 'mt-muted', empty)]));
    }

    function render() {
        // Форму пересоздаём только вместе с языком, иначе пропал бы набранный текст
        if (!manage && box.dataset.shown !== lang()) {
            box.dataset.shown = lang();
            box.replaceChildren(suggestForm(), list);
        }
        renderList();
    }

    async function load() {
        try {
            ideas = await request('');
            problem = '';
        } catch (err) {
            problem = err.message;
        }
        render();
    }

    document.head.append(el('style', '', `
        [data-ideas-count] { display: inline-block; box-sizing: border-box; min-width: 22px; padding: 0 6px; border-radius: 11px; background: #dc2626; color: #fff; font: 700 12px/22px system-ui,-apple-system,sans-serif; text-align: center; }
        [data-ideas-count][hidden] { display: none; }
        .id-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 24px 0 16px; }
        .id-tabs button { min-height: 44px; padding: 0 18px; border: 1px solid rgba(128,140,160,.5); border-radius: 14px; background: transparent; color: inherit; font: inherit; font-size: 15px; font-weight: 700; cursor: pointer; }
        .id-tabs [aria-pressed=true] { border-color: #2563EB; background: #2563EB; color: #fff; }
        .id-card { display: flex; align-items: flex-start; gap: 16px; max-width: 720px; }
        .id-body { flex: 1; min-width: 0; }
        .id-vote { flex: none; display: grid; place-items: center; align-content: center; gap: 2px; box-sizing: border-box; width: 56px; min-height: 60px; border: 1px solid rgba(128,140,160,.5); border-radius: 16px; background: transparent; color: inherit; font: inherit; font-size: 14px; line-height: 1.2; } .id-vote b { font-size: 18px; }
        button.id-vote { cursor: pointer; } button.id-vote:active { transform: scale(.94); } .id-vote[aria-pressed=true] { border-color: #2563EB; background: #2563EB; color: #fff; }
        .id-status { display: inline-block; margin-bottom: 8px; padding: 3px 10px; border-radius: 9px; background: #475569; color: #fff; font-size: 12px; font-weight: 700; }
        .id-review { background: #92400e; } .id-accepted { background: #1d4ed8; } .id-done { background: #15803d; }
        .id-reply { margin-top: 12px; padding: 12px 14px; border-left: 3px solid #2563EB; border-radius: 0 12px 12px 0; background: rgba(37,99,235,.12); }
        .id-check { display: flex; align-items: center; gap: 12px; min-height: 44px; margin-top: 8px; cursor: pointer; } .id-check input { flex: none; width: 22px; height: 22px; accent-color: #2563EB; }
        .id-own .mt-btn { flex: 0 1 auto; }
    `));

    window.loadIdeas = load;
    window.renderIdeas = render;
    if (manage) box.append(list);
    if (manage && localStorage.getItem('access')) load();
})();
