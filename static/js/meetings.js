/* Собрания в кабинетах.
 *
 * <div data-meetings-answer></div>          — карточки «буду / не буду» (кабинет волонтёра, панель куратора)
 * <div data-meetings-manage></div>          — списки ответов (куратор направления)
 * <div data-meetings-manage="create"></div> — то же и форма объявления с отменой (президент)
 *
 * С атрибутом data-pending-only показываются только собрания, на которые человек ещё не ответил.
 * data-meetings-answer="en" включает английские подписи; после смены языка вызовите renderMeetings().
 * Нужен auth.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/meetings/';
    const TEXTS = {
        ru: {
            meeting: 'Собрание', cancelled: 'Отменено', going: 'Буду', notGoing: 'Не буду', until: 'Ответьте до',
            closed: 'Срок ответа прошёл', youGo: 'Вы ответили: буду', youDont: 'Вы ответили: не буду',
            silent: 'Вы не ответили', change: 'Изменить ответ', reason: 'Почему не сможете прийти?',
            send: 'Отправить', back: 'Назад', failed: 'Не получилось отправить. Попробуйте ещё раз.',
        },
        en: {
            meeting: 'Meeting', cancelled: 'Cancelled', going: 'I’ll be there', notGoing: 'I can’t come',
            until: 'Answer by', closed: 'Answers are closed', youGo: 'Your answer: I’ll be there',
            youDont: 'Your answer: I can’t come', silent: 'You did not answer', change: 'Change answer',
            reason: 'Why can’t you come?', send: 'Send', back: 'Back', failed: 'Could not send. Please try again.',
        },
    };

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }
    function button(label, kind, onClick) {
        const node = el('button', `mt-btn mt-${kind}`, label);
        node.type = 'button';
        if (onClick) node.addEventListener('click', onClick);
        return node;
    }

    const when = (iso, lang = 'ru') => new Intl.DateTimeFormat(lang === 'en' ? 'en-GB' : 'ru-RU', {
        timeZone: 'Asia/Bishkek', weekday: 'short', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit',
    }).format(new Date(iso));

    async function request(path, options = {}) {
        const res = await authFetch(API + path, options.body
            ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options.body) }
            : options);
        const data = await res.json().catch(() => null);
        if (!res.ok) {
            const first = data && Object.values(data)[0];
            throw new Error((Array.isArray(first) ? first[0] : first) || `Ошибка ${res.status}`);
        }
        return data;
    }

    // ---------- ответ волонтёра ----------

    const answerBox = document.querySelector('[data-meetings-answer]');
    let meetings = [];

    function renderAnswers() {
        if (!answerBox) return;
        const lang = answerBox.dataset.meetingsAnswer === 'en' ? 'en' : 'ru';
        const shown = answerBox.hasAttribute('data-pending-only')
            ? meetings.filter((meeting) => meeting.is_open && !meeting.my_answer) : meetings;
        answerBox.replaceChildren(...shown.map((meeting) => answerCard(meeting, lang)));
    }

    function answerCard(meeting, lang) {
        const t = TEXTS[lang];
        const card = el('article', 'mt-card');
        const actions = el('div', 'mt-actions');
        const error = el('p', 'mt-error');
        error.setAttribute('role', 'alert');

        const submit = async (body) => {
            actions.querySelectorAll('button').forEach((node) => { node.disabled = true; });
            error.textContent = '';
            try {
                meeting.my_answer = await request(`${meeting.id}/respond/`, { body });
                card.replaceWith(answerCard(meeting, lang));
            } catch (err) {
                error.textContent = err instanceof TypeError ? t.failed : err.message;
                actions.querySelectorAll('button').forEach((node) => { node.disabled = false; });
            }
        };
        const ask = () => {
            actions.className = 'mt-actions';
            actions.replaceChildren(
                button(t.going, 'yes', () => submit({ will_attend: true })),
                button(t.notGoing, 'no', askReason),
            );
        };
        const askReason = () => {
            const input = el('textarea', 'mt-input');
            input.rows = 2;
            input.maxLength = 300;
            input.placeholder = t.reason;
            input.setAttribute('aria-label', t.reason);
            input.value = meeting.my_answer?.reason || '';
            const send = button(t.send, 'yes', () => submit({ will_attend: false, reason: input.value.trim() }));
            send.disabled = !input.value.trim();
            input.addEventListener('input', () => { send.disabled = !input.value.trim(); });
            actions.className = 'mt-actions mt-reason';
            actions.replaceChildren(input, el('div', 'mt-actions', button(t.back, 'plain', ask), send));
            input.focus();
        };

        const answer = meeting.my_answer;
        const answered = answer && el('p', answer.will_attend ? 'mt-state mt-ok' : 'mt-state mt-bad',
            answer.will_attend ? t.youGo : `${t.youDont} (${answer.reason})`);

        card.append(el('p', 'mt-kicker', meeting.is_cancelled ? t.cancelled : t.meeting), ...details(meeting, lang));
        if (meeting.is_cancelled) {
            card.classList.add('mt-off');
            return card;
        }
        if (!meeting.is_open) {
            card.append(answered || el('p', 'mt-state', t.silent), el('p', 'mt-muted', t.closed));
            return card;
        }
        if (answered) actions.append(button(t.change, 'plain', ask));
        else ask();
        card.append(...[answered].filter(Boolean),
            el('p', 'mt-muted', `${t.until} ${when(meeting.respond_until, lang)}`), actions, error);
        return card;
    }

    function details(meeting, lang) {
        return [
            el('h3', 'mt-title', meeting.title),
            el('p', 'mt-when', `${when(meeting.starts_at, lang)}, ${meeting.place}`),
            meeting.description ? el('p', 'mt-text', meeting.description) : '',
        ];
    }

    // ---------- президент и кураторы ----------

    const manageBox = document.querySelector('[data-meetings-manage]');
    const canCreate = manageBox?.dataset.meetingsManage === 'create';
    const list = el('div', 'mt-list');

    async function loadManaged() {
        try {
            const items = await request('manage/');
            list.replaceChildren(...items.map(managedCard));
            if (!items.length) list.append(el('p', 'mt-muted', 'Собраний пока нет.'));
        } catch (err) {
            list.replaceChildren(el('p', 'mt-muted', err.message));
        }
    }

    function managedCard(meeting) {
        const card = el('article', 'mt-card');
        const people = el('div', 'mt-people');
        people.hidden = true;
        people.tabIndex = 0; // столбцы листаются вбок, в том числе с клавиатуры
        const counts = el('p', 'mt-counts',
            el('span', 'mt-ok', `Будут: ${meeting.going}`),
            el('span', 'mt-bad', `Не будут: ${meeting.not_going}`),
            el('span', '', `Не ответили: ${meeting.silent}`));

        const toggle = button('Показать список', 'plain', async () => {
            if (people.hidden) {
                toggle.disabled = true;
                try {
                    fillPeople(people, await request(`${meeting.id}/responses/`));
                } catch (err) {
                    people.replaceChildren(el('p', 'mt-error', err.message));
                }
                toggle.disabled = false;
            }
            people.hidden = !people.hidden;
            toggle.textContent = people.hidden ? 'Показать список' : 'Скрыть список';
        });
        const actions = el('div', 'mt-actions', toggle);
        const upcoming = new Date(meeting.starts_at) > new Date();
        if (canCreate && upcoming && !meeting.is_cancelled) actions.append(cancelButton(meeting));

        const audience = meeting.direction_name ? `Направление: ${meeting.direction_name}` : 'Весь клуб';
        const status = meeting.is_cancelled ? 'Отменено'
            : meeting.is_open ? `Ответы до ${when(meeting.respond_until)}` : 'Приём ответов закрыт';
        if (meeting.is_cancelled) card.classList.add('mt-off');
        card.append(el('p', 'mt-kicker', audience), ...details(meeting, 'ru'),
            el('p', 'mt-muted', status), counts, actions, people);
        return card;
    }

    function cancelButton(meeting) {
        let sure = false;
        const node = button('Отменить собрание', 'no', async () => {
            if (!sure) {
                sure = true;
                node.textContent = 'Точно отменить?';
                setTimeout(() => { sure = false; node.textContent = 'Отменить собрание'; }, 4000);
                return;
            }
            node.disabled = true;
            await request(`${meeting.id}/cancel/`, { method: 'POST' }).catch(() => {});
            loadManaged();
        });
        return node;
    }

    function fillPeople(box, directions) {
        const section = (title, className, people) => el('section', '',
            el('h5', className, `${title}: ${people.length}`),
            el('ul', '', ...people.map((person) => el('li', '',
                el('b', '', person.name),
                person.reason ? el('p', 'mt-text', `Причина: ${person.reason}`) : ''))));
        box.replaceChildren(...directions.map((group) => el('div', 'mt-direction',
            el('h4', '', group.direction),
            section('Будут', 'mt-ok', group.going),
            section('Не будут', 'mt-bad', group.not_going),
            section('Не ответили', '', group.silent))));
        if (!directions.length) box.append(el('p', 'mt-muted', 'В списке пока никого нет.'));
    }

    function createForm() {
        const field = (label, name, input) => {
            input.name = name;
            input.classList.add('mt-input');
            return el('label', 'mt-field', el('span', '', label), input);
        };
        const input = (type, attrs = {}) => Object.assign(el('input'), { type, required: true, ...attrs });

        const direction = el('select', '', new Option('Весь клуб', ''));
        authFetch('/api/volunteer-directions/').then((res) => res.json()).then((data) => {
            (data.results || data).forEach((item) => direction.append(new Option(item.name, item.id)));
        }).catch(() => {});

        const error = el('p', 'mt-error');
        error.setAttribute('role', 'alert');
        const submit = button('Объявить собрание', 'yes');
        submit.type = 'submit';
        const form = el('form', 'mt-card mt-form',
            el('h3', 'mt-title', 'Новое собрание'),
            field('Название', 'title', input('text', { maxLength: 100 })),
            field('Место', 'place', input('text', { maxLength: 200 })),
            field('Когда начало', 'starts_at', input('datetime-local')),
            field('Ответить до', 'respond_until', input('datetime-local')),
            field('Для кого', 'direction', direction),
            field('Описание (не обязательно)', 'description', Object.assign(el('textarea'), { rows: 3, maxLength: 1000 })),
            error, submit,
            el('p', 'mt-muted', 'Время бишкекское. Уведомление придёт всем, кто включил его в приложении.'));

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const body = Object.fromEntries(new FormData(form));
            body.direction = body.direction || null;
            submit.disabled = true;
            error.textContent = '';
            try {
                await request('', { body });
                form.reset();
                await loadManaged();
            } catch (err) {
                error.textContent = err.message;
            }
            submit.disabled = false;
        });
        return form;
    }

    const style = el('style', '', `
        .mt-card { margin-bottom: 16px; padding: 20px; border: 1px solid rgba(128,140,160,.3); border-radius: 20px; background: rgba(128,140,160,.1); color: inherit; font-size: 15px; line-height: 1.45; text-align: left; overflow-wrap: anywhere; }
        .mt-off { opacity: .6; }
        .mt-kicker { margin: 0 0 4px; font-size: 12px; font-weight: 700; opacity: .7; }
        .mt-title { margin: 0 0 4px; font-size: 19px; font-weight: 800; line-height: 1.25; }
        .mt-when { margin: 0; font-weight: 600; }
        .mt-text { margin: 6px 0 0; white-space: pre-line; }
        .mt-muted { margin: 6px 0 0; font-size: 13px; opacity: .7; }
        .mt-state { margin: 10px 0 0; font-weight: 700; }
        .mt-ok { color: #16a34a; } .mt-bad { color: #ef4444; }
        .mt-error { margin: 8px 0 0; color: #ef4444; font-size: 14px; } .mt-error:empty { display: none; }
        .mt-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
        .mt-reason { display: block; }
        .mt-btn { flex: 1 1 120px; min-height: 44px; padding: 10px 16px; border: 1px solid transparent; border-radius: 14px; font: inherit; font-weight: 700; cursor: pointer; }
        .mt-btn:disabled { opacity: .5; cursor: default; }
        .mt-yes { background: #2563EB; color: #fff; }
        .mt-no { background: transparent; border-color: #ef4444; color: #ef4444; }
        .mt-plain { background: transparent; border-color: rgba(128,140,160,.5); color: inherit; }
        .mt-input { box-sizing: border-box; width: 100%; padding: 12px 14px; border: 1px solid rgba(128,140,160,.5); border-radius: 12px; background: rgba(128,140,160,.12); color: inherit; font: inherit; font-size: 16px; }
        .mt-input option { color: #111; background: #fff; }
        .mt-field { display: block; margin-top: 12px; } .mt-field span { display: block; margin-bottom: 4px; font-size: 13px; opacity: .8; }
        .mt-form { max-width: 560px; } .mt-form .mt-btn { width: 100%; margin-top: 16px; }
        .mt-counts { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 10px 0 0; font-weight: 700; }
        .mt-people { display: flex; align-items: flex-start; gap: 12px; margin-top: 16px; padding-bottom: 8px; overflow-x: auto; }
        .mt-people[hidden] { display: none; }
        .mt-direction { box-sizing: border-box; flex: 1 0 210px; max-width: 320px; padding: 14px; border: 1px solid rgba(128,140,160,.35); border-radius: 14px; }
        .mt-card:has(.mt-people:not([hidden])) { grid-column: 1 / -1; }
        .mt-people h4 { margin: 0; font-size: 18px; font-weight: 800; }
        .mt-people section { margin-top: 12px; } .mt-people h5 { margin: 0 0 4px; font-size: 15px; font-weight: 800; }
        .mt-people ul { margin: 0; padding: 0; list-style: none; } .mt-people li { padding: 8px 0; border-top: 1px solid rgba(128,140,160,.25); }
        @media (min-width: 900px) { .mt-list { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: start; } .mt-list .mt-card { margin: 0; } }
    `);
    document.head.append(style);

    window.renderMeetings = renderAnswers;
    window.loadMeetings = loadManaged;

    if (!localStorage.getItem('access')) return;
    if (answerBox) {
        request('').then((items) => { meetings = items; renderAnswers(); }, (err) => console.warn('Собрания:', err));
    }
    if (manageBox) {
        if (canCreate) manageBox.append(createForm());
        manageBox.append(list);
    }
})();
