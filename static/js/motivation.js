/* Челлендж клуба и серия активности.
 *
 * <div data-challenge></div>         — волонтёр: общая шкала челленджа, пусто, если его нет
 * <div data-streak></div>            — волонтёр: огонёк, сколько недель подряд было доброе дело
 * <div data-challenge-manage></div>  — президент: объявить челлендж, список последних
 *
 * loadChallenges() обновляет список президента при открытии вкладки. data-challenge="en" включает
 * английские подписи, после смены языка вызовите renderMotivation(). Стили mt-* берутся из meetings.js.
 * Нужен auth.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const challengeBox = document.querySelector('[data-challenge]');
    const streakBox = document.querySelector('[data-streak]');
    const manageBox = document.querySelector('[data-challenge-manage]');
    const lang = () => (challengeBox?.dataset.challenge === 'en' ? 'en' : 'ru');

    // Склонение: 1 неделя, 2 недели, 5 недель
    function plural(n, one, few, many) {
        const tens = n % 100;
        const units = n % 10;
        if (units === 1 && tens !== 11) return one;
        return units >= 2 && units <= 4 && (tens < 12 || tens > 14) ? few : many;
    }

    const TEXTS = {
        ru: {
            kicker: 'Челлендж клуба', of: (done, goal) => `${done} из ${goal}`,
            left: (n) => (n === 0 ? 'последний день' : `ещё ${n} ${plural(n, 'день', 'дня', 'дней')}`),
            any: 'Считается каждый принятый отчёт.', task: (title) => `Считается задание «${title}».`,
            pending: (n) => `На проверке: ${n}.`, people: (n) => `Участвуют: ${n}.`,
            mine: (n) => `Ваш вклад: ${n}`, noMine: 'Вашего вклада пока нет. Отправьте отчёт, и шкала сдвинется.', top: 'Больше всех',
            won: 'Цель достигнута, мы молодцы!', over: 'Челлендж закончился. В следующий раз получится!',
            streak: (n) => `${plural(n, 'неделя', 'недели', 'недель')} подряд`, best: (n) => `Рекорд: ${n}`,
            done: 'Эта неделя засчитана. Так держать!', go: 'Сделайте доброе дело до воскресенья, чтобы продлить серию.',
            last: 'Прошлая неделя пропущена. Доброе дело до воскресенья спасёт огонёк!',
            start: 'Одно доброе дело на этой неделе, и огонёк загорится.',
            closed: 'Отчёты сейчас не принимаются. Когда приём откроют, укажите в отчёте настоящую дату дела, и неделя засчитается.',
            recent: (n) => `Активных недель из последних 8: ${n}`,
        },
        en: {
            kicker: 'Club challenge', of: (done, goal) => `${done} of ${goal}`,
            left: (n) => (n === 0 ? 'last day' : `${n} ${n === 1 ? 'day' : 'days'} left`),
            any: 'Every approved report counts.', task: (title) => `The task “${title}” counts.`,
            pending: (n) => `Under review: ${n}.`, people: (n) => `Taking part: ${n}.`,
            mine: (n) => `Your share: ${n}`, noMine: 'You have not joined in yet. Send a report to move the bar.', top: 'Top helpers',
            won: 'Goal reached, well done!', over: 'The challenge is over. Next time we will make it!',
            streak: (n) => `${n === 1 ? 'week' : 'weeks'} in a row`, best: (n) => `Best: ${n}`,
            done: 'This week counts. Keep it up!', go: 'Do a good deed by Sunday to keep the streak.',
            last: 'You missed last week. A good deed by Sunday will save the flame!',
            start: 'One good deed this week will light the flame.',
            closed: 'Reports are closed now. When they open, enter the real date of your deed and the week will count.',
            recent: (n) => `Active weeks out of the last 8: ${n}`,
        },
    };

    let challenge = null;
    let streak = null;

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }

    async function request(path, method = 'GET', body) {
        let res;
        try {
            res = await authFetch(`/api/${path}`, {
                method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body),
            });
        } catch (err) {
            throw new Error('Нет связи. Проверьте интернет и попробуйте ещё раз.');
        }
        const data = res.status === 204 ? null : await res.json().catch(() => ({}));
        if (!res.ok) throw new Error([Object.values(data)[0]].flat()[0] || `Ошибка ${res.status}`);
        return data;
    }

    // ---------- челлендж ----------

    function challengeCard(item, language, personal) {
        const t = TEXTS[language];
        const isOver = item.days_left < 0;
        const percent = Math.min(100, Math.floor(item.done * 100 / item.goal));
        const fill = el('i', '');
        fill.style.width = `${percent}%`;
        const bar = el('div', 'mv-bar', fill);
        bar.setAttribute('role', 'progressbar');
        bar.setAttribute('aria-label', item.title);
        bar.setAttribute('aria-valuenow', percent);
        const dates = new Intl.DateTimeFormat(language === 'en' ? 'en-GB' : 'ru-RU', { day: 'numeric', month: 'long' })
            .formatRange(new Date(`${item.starts_on}T00:00:00`), new Date(`${item.ends_on}T00:00:00`));
        const state = item.is_completed ? el('p', 'mt-state mt-ok', t.won) : isOver ? el('p', 'mt-state', t.over) : null;
        const task = item.task && (language === 'en' ? item.task.title_en : item.task.title);
        return el('article', `mt-card mv-challenge${item.is_completed ? ' mv-won' : ''}`,
            personal ? el('p', 'mt-kicker', t.kicker) : null,
            el('h3', 'mt-title', item.title),
            item.description ? el('p', 'mt-text', item.description) : null,
            el('div', 'mv-numbers', el('b', '', t.of(item.done, item.goal)),
                el('span', '', personal && !isOver && !item.is_completed ? t.left(item.days_left) : dates)),
            bar, state,
            personal ? el('p', 'mv-mine', item.mine ? t.mine(item.mine) : isOver || item.is_completed ? '' : t.noMine) : null,
            el('p', 'mt-muted', [task ? t.task(task) : t.any, t.people(item.people),
                item.pending && !isOver ? t.pending(item.pending) : ''].filter(Boolean).join(' ')),
            item.top.length ? el('p', 'mt-muted', `${t.top}: ${item.top.map((row) => `${row.name} (${row.amount})`).join(', ')}`) : null);
    }

    // ---------- серия ----------

    function streakCard(data) {
        const t = TEXTS[lang()];
        let advice = t.start;
        if (data.done) advice = t.done;
        else if (!data.is_submission_open) advice = t.closed;
        else if (data.last_chance) advice = t.last;
        else if (data.weeks) advice = t.go;
        const flame = el('span', `mv-flame${data.weeks ? ' mv-lit' : ''}`, el('i', 'fas fa-fire'));
        flame.setAttribute('aria-hidden', 'true');
        const dots = el('div', 'mv-weeks', ...data.recent.map((done, i) => el('i',
            `${done ? 'mv-on' : ''}${i === data.recent.length - 1 ? ' mv-now' : ''}`)));
        dots.setAttribute('role', 'img');
        dots.setAttribute('aria-label', t.recent(data.recent.filter(Boolean).length));
        return el('article', 'mt-card mv-streak',
            el('div', 'mv-head', flame,
                el('p', 'mv-count', el('b', '', String(data.weeks)), ` ${t.streak(data.weeks)}`),
                data.best > data.weeks ? el('span', 'mt-muted', t.best(data.best)) : null),
            dots, el('p', 'mt-text', advice));
    }

    function render() {
        if (challengeBox) challengeBox.replaceChildren(...(challenge ? [challengeCard(challenge, lang(), true)] : []));
        if (streakBox) streakBox.replaceChildren(...(streak ? [streakCard(streak)] : []));
    }

    async function loadCards() {
        const quiet = (err) => { console.warn('Челлендж и серия:', err); return null; };
        const [current, weeks] = await Promise.all([
            request('challenges/current/').catch(quiet), request('stats/my-streak/').catch(quiet)]);
        if (current) challenge = current.challenge;
        if (weeks) streak = weeks;
        render();
    }

    // ---------- президент ----------

    const day = (shift) => new Date(Date.now() + shift * 864e5).toLocaleDateString('sv-SE', { timeZone: 'Asia/Bishkek' });

    function createForm(tasks, isOpen) {
        const field = (label, name, input) => {
            input.name = name;
            input.classList.add('mt-input');
            return el('label', 'mt-field', el('span', '', label), input);
        };
        const task = el('select', '', new Option('Любое доброе дело (каждый принятый отчёт)', ''),
            ...tasks.map((item) => new Option(item.title, item.id)));
        const error = el('p', 'mt-error');
        error.setAttribute('role', 'alert');
        const submit = el('button', 'mt-btn mt-yes', 'Объявить челлендж');
        submit.type = 'submit';
        const form = el('form', 'mt-card mt-form',
            el('h3', 'mt-title', 'Новый челлендж'),
            isOpen ? null : el('p', 'mt-state mt-bad', 'Отправка отчётов сейчас закрыта, поэтому шкала не сдвинется. Откройте её: «Настройки сайта», раздел «Баллы: сроки».'),
            field('Название', 'title', Object.assign(el('input'), { type: 'text', required: true, maxLength: 100, placeholder: '50 добрых дел за неделю' })),
            field('Описание (не обязательно)', 'description', Object.assign(el('textarea'), { rows: 2, maxLength: 500 })),
            field('Что считаем', 'task', task),
            field('Цель, сколько раз', 'goal', Object.assign(el('input'), { type: 'number', required: true, min: 1, max: 100000, inputMode: 'numeric' })),
            field('Последний день', 'ends_on', Object.assign(el('input'), { type: 'date', required: true, min: day(0), max: day(30), value: day(6) })),
            error, submit,
            el('p', 'mt-muted', 'Челлендж начнётся сегодня. Клуб получит уведомление о старте и ещё одно, когда цель будет достигнута.'));
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            submit.disabled = true;
            error.textContent = '';
            const body = Object.fromEntries(new FormData(form));
            body.task = body.task || null;
            try {
                await request('challenges/', 'POST', body);
                await loadChallenges();
            } catch (err) {
                error.textContent = err.message;
            }
            submit.disabled = false;
        });
        return form;
    }

    function managedCard(item) {
        const card = challengeCard(item, 'ru', false);
        const error = el('p', 'mt-error');
        const remove = el('button', 'mt-btn mt-no', 'Удалить');
        remove.type = 'button';
        let sure = false;
        remove.addEventListener('click', async () => {
            if (!sure) { sure = true; remove.textContent = 'Точно удалить?'; return; }
            remove.disabled = true;
            try {
                await request(`challenges/${item.id}/`, 'DELETE');
                await loadChallenges();
            } catch (err) {
                error.textContent = err.message;
                remove.disabled = false;
            }
        });
        card.append(el('div', 'mt-actions', remove), error);
        return card;
    }

    async function loadChallenges() {
        try {
            const data = await request('challenges/');
            const isRunning = data.items.some((item) => item.days_left >= 0 && !item.is_completed);
            manageBox.replaceChildren(
                ...(isRunning ? [] : [createForm(data.tasks, data.is_submission_open)]),
                el('div', 'mv-list', ...data.items.map(managedCard)));
        } catch (err) {
            manageBox.replaceChildren(el('p', 'mt-error', err.message));
        }
    }

    document.head.append(el('style', '', `
        .mv-cards { display: grid; gap: 16px; } .mv-cards > :empty { display: none; } .mv-cards .mt-card { height: 100%; box-sizing: border-box; margin: 0; }
        .mv-cards:not(:has(.mt-card)) { display: none; }
        @media (min-width: 900px) { .mv-cards:has(.mv-challenge) { grid-template-columns: 3fr 2fr; } }
        .mv-list { max-width: 720px; margin-top: 24px; }
        .mv-numbers { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 16px; margin-top: 14px; font-size: 14px; font-weight: 600; } .mv-numbers b { font-size: 26px; font-weight: 900; }
        .mv-bar { height: 14px; margin-top: 8px; border-radius: 7px; background: rgba(128,140,160,.3); overflow: hidden; }
        .mv-bar i { display: block; height: 100%; border-radius: 7px; background: #2563EB; transform-origin: left; animation: mv-grow 1s cubic-bezier(.2,.8,.2,1); } .mv-won .mv-bar i { background: #16a34a; }
        @keyframes mv-grow { from { transform: scaleX(0); } }
        .mv-mine { margin: 12px 0 0; font-weight: 700; } .mv-mine:empty { display: none; }
        .mv-head { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 14px; }
        .mv-flame { font-size: 36px; line-height: 1; color: rgba(128,140,160,.6); } .mv-lit { color: #f97316; } .mv-lit i { transform-origin: bottom; animation: mv-burn 1.6s ease-in-out infinite; }
        @keyframes mv-burn { 50% { transform: scale(1.06, 1.12) rotate(-2deg); } }
        .mv-count { flex: 1; margin: 0; font-size: 17px; font-weight: 700; white-space: nowrap; } .mv-count b { font-size: 34px; font-weight: 900; }
        .mv-weeks { display: flex; gap: 6px; margin: 14px 0 4px; } .mv-weeks i { flex: 1; height: 10px; border-radius: 5px; background: rgba(128,140,160,.3); } .mv-weeks .mv-on { background: #f97316; } .mv-weeks .mv-now { outline: 2px solid rgba(249,115,22,.7); outline-offset: 2px; }
        @media (prefers-reduced-motion: reduce) { .mv-bar i, .mv-lit i { animation: none; } }
    `));

    window.renderMotivation = render;
    window.loadChallenges = loadChallenges;
    if (!localStorage.getItem('access') || !(challengeBox || streakBox)) return;
    loadCards();
    // Приложение на телефоне остаётся открытым: вернулись в него — обновляем
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') loadCards();
    });
})();
