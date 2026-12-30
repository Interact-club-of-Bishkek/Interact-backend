/* Мини-команды и база спонсоров в кабинетах.
 *
 * <div data-sponsor-base></div>              — волонтёр, мини-куратор, базист: свои мини-команды
 * <div data-sponsor-base="manage"></div>     — куратор и президент: ещё проекты, отчёт и создание мини-команд
 * <div data-sponsor-tasks></div>             — свои задачи и спонсоры карточками на странице заданий. Пока они есть,
 *                                              соседний #tasksEmptyState («Нет заданий») спрятан
 *
 * Доска задач лежит отдельно, в team-board.js (подключается раньше).
 * Что можно делать, решает сервер (rights в ответе). Нужен auth.js.
 * Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/miniteams/';
    const STATUSES = [['agreed', 'Согласие'], ['review', 'На рассмотрении'], ['rejected', 'Отказ'],
        ['pending', 'Ожидает внимания']];
    const FINAL = ['agreed', 'rejected'];
    const STATUS_NAMES = Object.fromEntries(STATUSES);
    const ROLES = [['member', 'Обзвонщик'], ['basist', 'Базист'], ['mini_curator', 'Мини-куратор']];

    const box = document.querySelector('[data-sponsor-base]');
    const taskBox = document.querySelector('[data-sponsor-tasks]');
    if (!box) return;
    const canManage = box.dataset.sponsorBase === 'manage';

    let data = null;
    let projects = null;
    let view = 'teams';
    const open = new Set();      // раскрытые мини-команды
    const panes = new Map();     // что открыто внутри мини-команды: вкладка, фильтр, поиск
    const search = { query: '', parent: '' }; // поиск по мини-командам
    let editing = null;          // { id, mode: 'check' | 'edit' | 'history' }
    let openTask = null;         // спонсор, раскрытый на странице заданий

    // ---------- мелочи ----------

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
        return node;
    }
    function button(label, kind, onClick) {
        const node = el('button', `sb-btn sb-${kind}`, label);
        node.type = 'button';
        if (onClick) node.addEventListener('click', onClick);
        return node;
    }
    function field(label, input) {
        input.classList.add('sb-input');
        return el('label', 'sb-field', el('span', '', label), input);
    }
    function input(type, attrs = {}) {
        return Object.assign(el(type === 'textarea' ? 'textarea' : 'input'), type === 'textarea' ? {} : { type }, attrs);
    }
    function select(options, value) {
        const node = el('select', 'sb-input', options.map(([id, name]) => new Option(name, id)));
        if (value !== undefined && value !== null) node.value = value;
        return node;
    }
    /** Кнопка со значком Font Awesome: название видно при наведении и читается вслух. */
    function iconButton(icon, label, onClick, pressed) {
        const node = button(el('i', `fas fa-${icon}`), 'plain', onClick);
        node.classList.add('sb-icon');
        node.title = label;
        node.setAttribute('aria-label', label);
        node.setAttribute('aria-expanded', String(pressed));
        return node;
    }
    function tabs(items, current, onPick, label) {
        const group = el('div', 'sb-tabs');
        group.setAttribute('role', 'group');
        group.setAttribute('aria-label', label);
        group.append(...items.map(([id, name]) => {
            const node = button(name, 'tab', () => onPick(id));
            node.setAttribute('aria-pressed', String(id === current));
            return node;
        }));
        return group;
    }
    function searchInput(label, value, onType) {
        const node = input('search', { placeholder: label, value });
        node.classList.add('sb-input', 'sb-search');
        node.setAttribute('aria-label', label);
        node.addEventListener('input', () => onType(node.value));
        return node;
    }
    const matches = (query, ...texts) => texts.join(' ').toLowerCase().includes(query.trim().toLowerCase());

    function errorLine() {
        const node = el('p', 'sb-error');
        node.setAttribute('role', 'alert');
        return node;
    }
    // Удаление подтверждаем вторым нажатием, без системных окон
    function confirmButton(label, question, run) {
        let sure = false;
        const node = button(label, 'danger', () => {
            if (sure) return run(node);
            sure = true;
            node.textContent = question;
            setTimeout(() => { sure = false; node.textContent = label; }, 4000);
        });
        return node;
    }

    /** Кнопка «Удалить» и вопрос под ней: что пропадёт, а что останется. */
    function removal(name, notes, path, done) {
        const error = errorLine();
        const open = button('Удалить', 'danger', () => {
            panel.hidden = !panel.hidden;
            error.textContent = '';
            open.setAttribute('aria-expanded', String(!panel.hidden));
        });
        open.setAttribute('aria-expanded', 'false');
        open.setAttribute('aria-label', `Удалить: ${name}`);
        const sure = button('Да, удалить', 'danger', () => run(sure, error, async () => {
            await request(path, 'DELETE');
            await done();
        }));
        const panel = el('div', 'sb-form', el('p', 'sb-label', `Удалить «${name}»?`),
            notes.map((note) => note && el('p', 'sb-muted', note)), error,
            el('div', 'sb-row', sure, button('Отмена', 'plain', () => open.click())));
        panel.hidden = true;
        return { open, panel };
    }

    const day = (iso) => iso.split('-').reverse().slice(0, 2).join('.');
    const fullDay = (iso) => iso.split('-').reverse().join('.');
    const today = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Bishkek' }).format(new Date());

    async function request(path, method = 'GET', body) {
        const options = { method };
        if (body instanceof FormData) options.body = body;
        else if (body) {
            options.headers = { 'Content-Type': 'application/json' };
            options.body = JSON.stringify(body);
        }
        let res;
        try {
            res = await authFetch(API + path, options);
        } catch {
            throw new Error('Нет связи с сайтом. Попробуйте ещё раз.');
        }
        const result = await res.json().catch(() => null);
        if (!res.ok) {
            const first = result && Object.values(result)[0];
            throw new Error((Array.isArray(first) ? first[0] : first) || `Ошибка ${res.status}`);
        }
        return result;
    }

    // Кнопка на время запроса выключается, ошибка пишется рядом
    async function run(node, error, task) {
        node.disabled = true;
        error.textContent = '';
        try {
            await task();
        } catch (err) {
            error.textContent = err.message;
        }
        node.disabled = false;
    }

    function replaceTeam(team) {
        const index = data.teams.findIndex((item) => item.id === team.id);
        if (index < 0) data.teams.unshift(team);
        else data.teams[index] = team;
        render();
    }

    /** Телефон, ссылку и @инстаграм делаем нажимаемыми. */
    function contact(text) {
        return text.split(/(\s*[\n,;]\s*)/).map((part) => {
            const value = part.trim();
            let href = null;
            if (/^https?:\/\/\S+$/i.test(value)) href = value;
            else if (/^(www\.|instagram\.com\/|t\.me\/|wa\.me\/)\S+$/i.test(value)) href = `https://${value}`;
            else if (/^@[\w.]+$/.test(value)) href = `https://instagram.com/${value.slice(1)}`;
            else if (/^\+?[\d\s()-]{9,20}$/.test(value)) href = `tel:${value.replace(/[^\d+]/g, '')}`;
            if (!href) return part;
            const link = el('a', '', value.replace(/^https?:\/\/(www\.)?/i, '').replace(/\/$/, ''));
            link.href = href;
            if (!href.startsWith('tel:')) { link.target = '_blank'; link.rel = 'noopener noreferrer'; }
            return link;
        });
    }

    const board = window.createTeamBoard({
        el, button, iconButton, confirmButton, field, input, select, errorLine, run, request, replaceTeam, render, today,
    });

    // Уведомление о задаче ведёт на /cabinet/?tab=miniboard&board=<мини-команда>
    const linkedTeam = Number(new URLSearchParams(location.search).get('board'));
    if (linkedTeam) open.add(linkedTeam);

    // ---------- таблица спонсоров ----------

    const pill = (status) => el('span', `sb-pill sb-${status}`, STATUS_NAMES[status]);

    function sponsorRows(team, sponsor) {
        const mode = editing && editing.id === sponsor.id ? editing.mode : null;
        const toggle = (next) => () => { editing = mode === next ? null : { id: sponsor.id, mode: next }; render(); };
        const cell = (label, ...children) => {
            const node = el('td', children[0] === '—' ? 'sb-empty' : '', ...children);
            node.dataset.label = label;
            return node;
        };
        const final = FINAL.includes(sponsor.status);
        const marked = sponsor.last_checkin === today();
        const state = sponsor.needs_checkin ? el('b', 'sb-warn', 'Нет отметки сегодня')
            : sponsor.last_checkin ? (marked ? 'Сегодня' : day(sponsor.last_checkin)) : '—';

        const actions = el('div', 'sb-row');
        if (sponsor.can_check) {
            const label = final ? 'Изменить' : 'Отметиться';
            actions.append(button(label, sponsor.needs_checkin && sponsor.mine ? 'main' : 'plain', toggle('check')));
        }
        actions.append(iconButton('clock-rotate-left', 'История отметок', toggle('history'), mode === 'history'));
        if (team.rights.fill) actions.append(iconButton('pen', 'Править спонсора', toggle('edit'), mode === 'edit'));

        const row = el('tr', `sb-line sb-line-${sponsor.status}${sponsor.mine ? ' sb-mine' : ''}`,
            cell('Спонсор', el('b', '', sponsor.name)),
            cell('Контакт', ...contact(sponsor.contact)),
            cell('Вердикт', pill(sponsor.status)),
            cell('Комментарий', sponsor.comment || '—'),
            cell('Волонтёр', sponsor.volunteer ? sponsor.volunteer.name : el('span', 'sb-warn', 'Не назначен')),
            cell('Отметка', state),
            el('td', 'sb-tools', actions));
        if (!mode) return [row];
        const panel = { check: checkPanel, edit: editPanel, history: historyPanel }[mode](team, sponsor);
        const wide = el('td', 'sb-panel', panel);
        wide.colSpan = 7;
        return [row, el('tr', 'sb-panel-row', wide)];
    }

    function checkPanel(team, sponsor) {
        let chosen = sponsor.status;
        const comment = input('textarea', { rows: 2, maxLength: 1000, value: sponsor.comment });
        const error = errorLine();
        const choices = el('div', 'sb-choices');
        choices.setAttribute('role', 'group');
        choices.setAttribute('aria-label', 'Что ответил спонсор');
        const draw = () => choices.replaceChildren(...STATUSES.map(([id, name]) => {
            const node = button(name, `choice sb-${id}`, () => { chosen = id; draw(); });
            node.setAttribute('aria-pressed', String(chosen === id));
            return node;
        }));
        draw();
        const save = button('Сохранить отметку', 'main', () => run(save, error, async () => {
            const result = await request(`sponsors/${sponsor.id}/check/`, 'POST',
                { status: chosen, comment: comment.value.trim() });
            editing = null;
            openTask = null;
            replaceTeam(result);
            document.dispatchEvent(new CustomEvent('sponsor-checked'));
        }));
        return el('div', 'sb-form', el('p', 'sb-label', `${sponsor.name}: что сегодня?`), choices,
            field('Комментарий', comment), closedNote(team, sponsor),
            team.rights.fill ? null : el('p', 'sb-muted', 'После согласия или отказа изменить вердикт сможет только базист, мини-куратор или куратор.'),
            error, el('div', 'sb-row', save));
    }

    /** Своему спонсору без баллов: приём закрыт, хотя задания в мини-команде выбраны. */
    function closedNote(team, sponsor) {
        const isUnpaid = !data.points_open && sponsor.mine && !sponsor.claimed && (team.daily_task || team.agreed_task);
        return isUnpaid ? el('p', 'sb-warn', 'Приём баллов закрыт, отметка сохранится без баллов') : null;
    }

    function assigneeOptions(team) {
        return [['', 'Не назначен'], ...team.members.map((member) => [member.id, member.name])];
    }

    function editPanel(team, sponsor) {
        const name = input('text', { maxLength: 255, value: sponsor.name });
        const link = input('textarea', { rows: 2, maxLength: 1000, value: sponsor.contact });
        const options = assigneeOptions(team);
        if (sponsor.volunteer && !team.members.some((member) => member.id === sponsor.volunteer.id)) {
            options.push([sponsor.volunteer.id, sponsor.volunteer.name]);
        }
        const person = select(options, sponsor.volunteer ? sponsor.volunteer.id : '');
        const error = errorLine();
        const save = button('Сохранить', 'main', () => run(save, error, async () => {
            const result = await request(`sponsors/${sponsor.id}/`, 'PATCH', {
                sponsor_name: name.value.trim(), contact_info: link.value.trim(),
                assigned_volunteer: person.value || null,
            });
            editing = null;
            replaceTeam(result);
        }));
        const remove = confirmButton('Удалить спонсора', 'Точно удалить?', (node) => run(node, error, async () => {
            const result = await request(`sponsors/${sponsor.id}/`, 'DELETE');
            editing = null;
            replaceTeam(result);
        }));
        return el('div', 'sb-form', el('div', 'sb-grid', field('Спонсор', name),
            field('Номер, инста или ссылка', link), field('Ответственный волонтёр', person)), error,
        el('div', 'sb-row', save, remove));
    }

    function historyPanel(team, sponsor) {
        const list = el('ul', 'sb-history', el('li', 'sb-muted', 'Загружаем…'));
        request(`sponsors/${sponsor.id}/history/`).then((items) => {
            list.replaceChildren(...items.map((item) => el('li', '', el('b', '', fullDay(item.date)), ' ',
                pill(item.status), ' ', [item.volunteer, item.comment].filter(Boolean).join(': '))));
            if (!items.length) list.append(el('li', 'sb-muted', 'Отметок пока нет.'));
        }).catch((err) => list.replaceChildren(el('li', 'sb-error', err.message)));
        return list;
    }

    function sponsorTable(team, sponsors) {
        // Сначала то, что ждёт отметки от меня, потом остальные мои, потом вся база
        const weight = (sponsor) => (sponsor.mine ? (sponsor.needs_checkin ? 0 : 1) : 2);
        const sorted = [...sponsors].sort((a, b) => weight(a) - weight(b));
        const head = ['Спонсор', 'Номер / инста / ссылка', 'Вердикт', 'Комментарий', 'Волонтёр', 'Отметка', ''];
        return el('div', 'sb-scroll', el('table', 'sb-table sb-base',
            el('thead', '', el('tr', '', head.map((title) => el('th', '', title)))),
            el('tbody', '', sorted.flatMap((sponsor) => sponsorRows(team, sponsor)))));
    }

    /** Действия с базой: стоят в одной строке с вкладками. */
    function sponsorTools(team, pane) {
        const tools = el('div', 'sb-row');
        if (team.rights.fill) {
            const add = button(pane.adding ? 'Скрыть форму' : 'Добавить спонсора', pane.adding ? 'plain' : 'main',
                () => { pane.adding = !pane.adding; render(); });
            add.setAttribute('aria-expanded', String(pane.adding));
            tools.append(add);
        }
        if (team.rights.export) {
            const excel = button('Скачать Excel', 'plain', () => downloadExcel(excel, team));
            tools.append(excel);
        }
        return tools;
    }

    /** База мини-команды: новый спонсор, фильтр по вердикту, поиск, таблица. */
    function sponsorsPane(team, pane) {
        const form = pane.adding && team.rights.fill ? addSponsor(team) : null;
        if (!team.sponsors.length) {
            return [form, el('p', 'sb-muted', team.rights.fill ? 'Спонсоров пока нет. Добавьте первого.'
                : 'Спонсоров пока нет. Их добавляет базист.')];
        }

        const table = el('div');
        const drawTable = () => {
            const shown = team.sponsors.filter((sponsor) => (pane.filter === 'all'
                || (pane.filter === 'mine' ? sponsor.mine : sponsor.status === pane.filter))
                && matches(pane.query, sponsor.name, sponsor.contact, sponsor.comment, sponsor.volunteer?.name || ''));
            table.replaceChildren(shown.length ? sponsorTable(team, shown)
                : el('p', 'sb-muted', 'Никого не нашлось. Измените поиск или фильтр.'));
        };
        const mine = team.sponsors.filter((sponsor) => sponsor.mine).length;
        const filters = [['all', `Все ${team.sponsors.length}`],
            ...(mine && mine < team.sponsors.length ? [['mine', `Мои ${mine}`]] : []),
            ...STATUSES.filter(([id]) => team.report[id] || pane.filter === id).map(([id, name]) => [id, `${name} ${team.report[id]}`])];
        if (!filters.some(([id]) => id === pane.filter)) pane.filter = 'all';
        const controls = el('div', 'sb-controls',
            tabs(filters, pane.filter, (id) => { pane.filter = id; render(); }, 'Каких спонсоров показать'),
            team.sponsors.length > 5 || pane.query
                ? searchInput('Найти спонсора', pane.query, (value) => { pane.query = value; drawTable(); }) : null);
        drawTable();
        return [form, controls, table];
    }

    function addSponsor(team) {
        const name = input('text', { maxLength: 255, required: true });
        const link = input('text', { maxLength: 1000, required: true, placeholder: '+996… , @insta или ссылка' });
        const person = select(assigneeOptions(team), '');
        const error = errorLine();
        const save = button('Добавить', 'main');
        save.type = 'submit';
        const form = el('form', 'sb-form sb-add', el('p', 'sb-label', 'Новый спонсор'),
            el('div', 'sb-grid', field('Спонсор', name), field('Номер, инста или ссылка', link),
                field('Ответственный волонтёр', person)), error, el('div', 'sb-row', save));
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(save, error, async () => {
                replaceTeam(await request(`teams/${team.id}/sponsors/`, 'POST', {
                    sponsor_name: name.value.trim(), contact_info: link.value.trim(),
                    assigned_volunteer: person.value || null,
                }));
                // Базист вносит спонсоров подряд: сразу ставим курсор в новую строку
                box.querySelector(`[data-team="${team.id}"] .sb-add input`)?.focus();
            });
        });
        return form;
    }

    // ---------- мини-команда ----------

    const deadlineLine = (team) => (team.deadline ? `Дедлайн каждый день в ${team.deadline}` : 'Дедлайн не поставлен');

    const counts = (report) => el('p', 'sb-counts',
        el('span', 'sb-pill sb-agreed', `Согласие: ${report.agreed}`),
        el('span', 'sb-pill sb-review', `На рассмотрении: ${report.review}`),
        el('span', 'sb-pill sb-rejected', `Отказ: ${report.rejected}`),
        el('span', 'sb-pill sb-pending', `Ожидает внимания: ${report.pending}`));

    /** Полоса вердиктов: сразу видно, сколько базы уже закрыто. */
    function verdictBar(report) {
        const bar = el('div', 'sb-meter', STATUSES.filter(([id]) => report[id]).map(([id]) => {
            const part = el('span', `sb-${id}`);
            part.style.flexGrow = report[id];
            return part;
        }));
        bar.setAttribute('role', 'img');
        bar.setAttribute('aria-label', STATUSES.map(([id, name]) => `${name}: ${report[id]}`).join(', '));
        return bar;
    }

    function teamCard(team) {
        const isOpen = open.has(team.id);
        const toggle = button(isOpen ? 'Свернуть' : 'Открыть', isOpen ? 'plain' : 'main', () => {
            if (isOpen) open.delete(team.id); else open.add(team.id);
            render();
        });
        toggle.setAttribute('aria-expanded', String(isOpen));
        toggle.setAttribute('aria-label', `${isOpen ? 'Свернуть' : 'Открыть'}: ${team.title}`);
        const leaders = team.members.filter((member) => member.roles.includes('mini_curator')).map((member) => member.name);
        const fact = (label, value) => el('div', '', el('dt', '', label), el('dd', '', value));
        const { report } = team;
        const remove = canManage && team.rights.manage ? removal(team.title, [
            `Пропадут состав, база спонсоров (${report.total}) и доска задач (${team.tasks.length}). Вернуть их нельзя. Баллы волонтёров останутся.`,
            team.project && `Проект «${team.project.name}» останется. Если он тоже не нужен, сначала удалите его во вкладке «Проекты».`,
        ], `teams/${team.id}/`, () => {
            data.teams = data.teams.filter((item) => item.id !== team.id);
            return load();
        }) : null;
        const card = el('article', 'sb-card',
            el('div', 'sb-head', el('h3', 'sb-title', team.title), el('div', 'sb-row sb-actions', toggle, remove?.open)),
            remove?.panel,
            el('dl', 'sb-facts',
                fact('Проект', team.project ? `${team.project.name}${team.project.is_published ? '' : ' (не готов)'}` : 'Не указан'),
                fact('Мини-куратор', leaders.join(', ') || 'Не назначен'),
                fact('Дедлайн', team.deadline ? `Каждый день в ${team.deadline}` : 'Не поставлен'),
                fact('Баллы', pointsLine(team)),
                fact('Задачи', board.summary(team))),
            report.total ? verdictBar(report) : null,
            // В открытой базе те же числа стоят на кнопках фильтра
            report.total && !isOpen ? el('ul', 'sb-legend', STATUSES.map(([id, name]) => el('li', report[id] ? '' : 'sb-none',
                el('i', `sb-dot sb-${id}`), `${name} `, el('b', '', String(report[id]))))) : null,
            !report.total && !isOpen ? el('p', 'sb-muted', 'Спонсоров пока нет') : null);
        if (report.waiting_today) {
            card.append(el('p', 'sb-warn', `Сегодня ещё не отмечено: ${report.waiting_today}`));
        }
        const overdue = board.overdueCount(team);
        if (overdue) card.append(el('p', 'tb-late-line', `Просрочено задач: ${overdue}`));
        card.dataset.team = team.id;
        if (!isOpen) return card;

        if (!panes.has(team.id)) panes.set(team.id, { tab: team.id === linkedTeam ? 'tasks' : 'sponsors', filter: 'all', query: '', adding: false });
        const pane = panes.get(team.id);
        const sections = [['sponsors', 'Спонсоры'], ['tasks', `Задачи ${board.activeCount(team) || ''}`.trim()], ['members', `Состав ${team.members.length}`],
            ...(team.rights.lead ? [['settings', 'Настройки']] : [])];
        const content = {
            sponsors: () => sponsorsPane(team, pane),
            tasks: () => board.pane(team, pane),
            members: () => [membersBlock(team)],
            settings: () => [rulesForm(team), team.rights.manage ? teamSettings(team) : null],
        };
        card.append(el('div', 'sb-sections', tabs(sections, pane.tab, (id) => { pane.tab = id; render(); }, `Разделы: ${team.title}`),
            { sponsors: sponsorTools, tasks: board.tools }[pane.tab]?.(team, pane)),
            el('div', 'sb-pane', content[pane.tab]()));
        return card;
    }

    const DEADLINE_HINT = 'До этого времени волонтёры каждый день отмечают своих спонсоров, пока не получат согласие или отказ. За час тем, кто не отметился, приходит напоминание.';
    const points = (value) => `${String(Number(value)).replace('.', ',')} б.`;

    function pointsLine(team) {
        const parts = [];
        if (team.daily_task) parts.push(`обновление ${points(team.daily_task.per_mark)}`);
        if (team.agreed_task) parts.push(`согласие ${points(team.agreed_task.per_mark)}`);
        return parts.length ? parts.join(', ').replace(/^./, (letter) => letter.toUpperCase()) : 'Не настроены';
    }

    /** Дедлайн и задания, за которые волонтёры получают баллы. */
    function rulesForm(team) {
        const time = input('time', { value: team.deadline || '', min: '08:00' });
        const label = (task) => `${task.title}: ${points(task.per_mark)}`;
        const picker = (task) => select([['', 'Без баллов'], ...(task ? [[task.id, label(task)]] : [])], task ? task.id : '');
        const daily = picker(team.daily_task);
        const agreed = picker(team.agreed_task);
        const error = errorLine();
        request(`teams/${team.id}/tasks/`).then((tasks) => [daily, agreed].forEach((node) => {
            const chosen = node.value;
            tasks.filter((task) => String(task.id) !== chosen).forEach((task) => node.append(new Option(label(task), task.id)));
        })).catch((err) => { error.textContent = err.message; });
        const save = button('Сохранить', 'plain', () => run(save, error, async () => {
            replaceTeam(await request(`teams/${team.id}/`, 'PATCH', {
                deadline: time.value || null, daily_task: daily.value || null, agreed_task: agreed.value || null,
            }));
        }));
        return el('div', 'sb-form', el('p', 'sb-label', 'Дедлайн и баллы'),
            el('div', 'sb-grid', field('Дедлайн на каждый день', time), field('Задание за обновление', daily),
                field('Задание за согласие', agreed)),
            el('p', 'sb-muted', DEADLINE_HINT),
            el('p', 'sb-muted', 'Отметка сама уходит куратору в заявку на баллы. В день согласия засчитываются оба задания.'),
            error, el('div', 'sb-row', save));
    }

    /** Должности кнопками: можно выбрать несколько, последнюю снять нельзя. */
    function rolePicker(team, chosen, label, onChange) {
        const group = el('div', 'sb-tabs');
        group.setAttribute('role', 'group');
        group.setAttribute('aria-label', label);
        const shown = ROLES.filter(([id]) => id !== 'mini_curator' || team.rights.manage || chosen.includes(id));
        group.append(...shown.map(([id, name]) => {
            const node = button(name, 'tab', () => {
                const next = chosen.includes(id) ? chosen.filter((role) => role !== id) : [...chosen, id];
                if (next.length) onChange(next, node);
            });
            node.setAttribute('aria-pressed', String(chosen.includes(id)));
            node.disabled = id === 'mini_curator' && !team.rights.manage;
            return node;
        }));
        return group;
    }

    function membersBlock(team) {
        const block = el('div');
        const error = errorLine();
        const change = (node, volunteer, roles) => run(node, error, async () => {
            replaceTeam(await request(`teams/${team.id}/members/`, 'POST', { volunteer, roles }));
        });
        block.append(el('ul', 'sb-members', team.members.map((member) => {
            const row = el('li', '', el('b', '', member.name));
            if (!team.rights.lead) {
                row.append(el('span', 'sb-muted', member.role_display));
                return row;
            }
            row.append(rolePicker(team, member.roles, `Должности: ${member.name}`,
                (roles, node) => change(node, member.id, roles)));
            if (member.roles.includes('mini_curator') && !team.rights.manage) return row;
            row.append(confirmButton('Убрать', 'Точно убрать?', (node) => run(node, error, async () => {
                replaceTeam(await request(`teams/${team.id}/remove-member/`, 'POST', { volunteer: member.id }));
            })));
            return row;
        })));

        if (team.rights.lead) {
            const person = select([['', 'Загружаем список…']]);
            let chosen = ['member'];
            const positions = el('div');
            const drawPositions = () => positions.replaceChildren(rolePicker(team, chosen, 'Должности нового участника',
                (roles) => { chosen = roles; drawPositions(); }));
            drawPositions();
            const add = button('Добавить в команду', 'main', () => {
                if (!person.value) { error.textContent = 'Выберите волонтёра.'; return; }
                change(add, person.value, chosen);
            });
            request(`teams/${team.id}/candidates/`).then((people) => person.replaceChildren(
                new Option(people.length ? 'Выберите волонтёра' : 'Все уже в команде', ''),
                ...people.map((item) => new Option(item.name, item.id)),
            )).catch((err) => { error.textContent = err.message; });
            block.append(el('div', 'sb-grid', field(`Волонтёр (${team.parent.name})`, person),
                el('div', 'sb-field', el('span', '', 'Должности, можно несколько'), positions)),
                el('div', 'sb-row', add));
        }
        block.append(error);
        return block;
    }

    function projectPicker(current) {
        const options = [['new', 'Новый проект'], ...(projects?.projects || [])
            .filter((item) => !item.is_archived || item.id === current).map((item) => [item.id, item.name])];
        const picker = select(options, current || 'new');
        const name = field('Название нового проекта', input('text', { maxLength: 100 }));
        const sync = () => { name.hidden = picker.value !== 'new'; };
        picker.addEventListener('change', sync);
        sync();
        return {
            nodes: [field('Проект', picker), name],
            value: () => (picker.value === 'new' ? { project_name: name.querySelector('input').value.trim() }
                : { project: Number(picker.value) }),
        };
    }

    function teamSettings(team) {
        const title = input('text', { maxLength: 255, value: team.title });
        const picker = projectPicker(team.project?.id);
        const error = errorLine();
        const save = button('Сохранить', 'plain', () => run(save, error, async () => {
            const project = picker.value();
            const result = await request(`teams/${team.id}/`, 'PATCH',
                { title: title.value.trim(), ...(project.project_name === '' ? {} : project) });
            await loadProjects();
            replaceTeam(result);
        }));
        return el('div', 'sb-form', el('p', 'sb-label', 'Название и проект'),
            el('div', 'sb-grid', field('Название', title), picker.nodes), error, el('div', 'sb-row', save));
    }

    // ---------- новая мини-команда ----------

    function newTeam() {
        const title = input('text', { maxLength: 255, required: true });
        const parent = select(data.parents.map((item) => [item.key, item.name]));
        const leader = select([]);
        const deadline = input('time', { min: '08:00' });
        const picker = projectPicker();
        const error = errorLine();
        const loadPeople = async () => {
            leader.replaceChildren(new Option('Загружаем…', ''));
            const wanted = parent.value;
            try {
                const people = await request(`teams/candidates/?parent=${encodeURIComponent(wanted)}`);
                if (wanted !== parent.value) return;
                leader.replaceChildren(new Option(people.length ? 'Выберите волонтёра' : 'Здесь пока нет волонтёров', ''),
                    ...people.map((item) => new Option(item.name, item.id)));
            } catch (err) {
                error.textContent = err.message;
            }
        };
        parent.addEventListener('change', loadPeople);
        loadPeople();
        const save = button('Создать мини-команду', 'main');
        save.type = 'submit';
        const form = el('form', 'sb-card sb-form', el('h3', 'sb-title', 'Новая мини-команда'),
            el('div', 'sb-grid', field('Название', title), field('Направление или команда', parent),
                field('Ответственный волонтёр', leader), picker.nodes, field('Дедлайн на каждый день (можно потом)', deadline)),
            el('p', 'sb-muted', DEADLINE_HINT),
            el('p', 'sb-muted', 'Новый проект появится во вкладке «Проекты» как «не готов». На сайте его не видно, пока вы не заполните его и не нажмёте «Опубликовать».'),
            error, el('div', 'sb-row', save, button('Отмена', 'plain', () => { view = 'teams'; render(); })));
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(save, error, async () => {
                const team = await request('teams/', 'POST', {
                    title: title.value.trim(), parent: parent.value, leader: leader.value,
                    deadline: deadline.value || null, ...picker.value(),
                });
                await loadProjects();
                open.add(team.id);
                view = 'teams';
                replaceTeam(team);
            });
        });
        return form;
    }

    // ---------- проекты ----------

    const localTime = (iso) => (iso ? new Intl.DateTimeFormat('sv-SE', {
        timeZone: 'Asia/Bishkek', dateStyle: 'short', timeStyle: 'short',
    }).format(new Date(iso)).replace(' ', 'T') : '');

    async function loadProjects() {
        if (canManage) projects = await request('projects/');
    }

    /** Обложка целиком поверх страницы. Закрывается нажатием или клавишей Esc. */
    function showCover(src, name) {
        const picture = el('img');
        picture.src = src;
        picture.alt = `Обложка: ${name}`;
        const dialog = el('dialog', 'sb-viewer', picture, button('Закрыть', 'main'));
        dialog.setAttribute('aria-label', picture.alt);
        dialog.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => dialog.remove());
        document.body.append(dialog);
        dialog.showModal();
    }

    /** Картинка обложки, по нажатию открывается целиком. */
    function coverButton(src, name, className, onError) {
        const picture = el('img');
        picture.alt = '';
        const node = button(picture, 'cover', () => showCover(src, name));
        node.classList.add(className);
        node.title = 'Посмотреть обложку';
        node.setAttribute('aria-label', `Посмотреть обложку: ${name}`);
        picture.addEventListener('error', () => { node.remove(); onError?.(); });
        picture.src = src;
        return node;
    }

    /** Обложка в форме: сейчас стоит эта, а после выбора файла сразу видно новую. */
    function coverPreview(project, image) {
        const box = el('div', 'sb-preview');
        let chosen = null;
        const draw = () => {
            if (chosen) URL.revokeObjectURL(chosen);
            chosen = image.files.length ? URL.createObjectURL(image.files[0]) : null;
            const src = chosen || project.image;
            const label = el('p', 'sb-muted', chosen ? 'Новая обложка, ещё не сохранена' : 'Обложка сейчас');
            box.replaceChildren(...(src ? [label, coverButton(src, project.name, 'sb-cover-full', () => {
                label.textContent = 'Не получилось показать это фото. Лучше взять JPG или PNG.';
            })] : []));
        };
        image.addEventListener('change', draw);
        draw();
        return box;
    }

    function projectCard(project) {
        const teams = data.teams.filter((team) => team.project?.id === project.id);
        const state = project.is_archived ? ['pending', 'В архиве'] : project.is_published ? ['agreed', 'На сайте']
            : ['review', 'Не готов'];
        const card = el('article', 'sb-card', el('div', 'sb-head',
            project.image ? coverButton(project.image, project.name, 'sb-cover-small') : null,
            el('div', '', el('h3', 'sb-title', project.name),
                el('p', 'sb-muted', teams.length ? `Мини-команды: ${teams.map((team) => team.title).join(', ')}`
                    : 'Мини-команд нет')),
            el('span', `sb-pill sb-${state[0]}`, state[1])));
        if (!project.is_published && project.missing.length) {
            card.append(el('p', 'sb-warn', `Осталось заполнить: ${project.missing.join(', ').toLowerCase()}`));
        }
        const controls = el('div', 'sb-row sb-gap');
        if (project.is_published) {
            const link = el('a', 'sb-btn sb-plain', 'Открыть на сайте');
            link.href = `/projects/${project.slug}/`;
            link.target = '_blank';
            link.rel = 'noopener';
            controls.append(link);
        }
        const remove = removal(project.name, [
            project.is_published ? 'Проект пропадёт с сайта и из архива. Вернуть его нельзя.' : 'Черновик пропадёт. Вернуть его нельзя.',
            teams.length && 'Мини-команды и их базы спонсоров останутся, но без проекта.',
        ], `projects/${project.id}/`, load);
        controls.append(remove.open);
        card.append(controls, remove.panel);

        const details = el('details', 'sb-form', el('summary', '', project.is_published ? 'Изменить' : 'Заполнить и опубликовать'));
        details.addEventListener('toggle', () => {
            if (details.open && details.children.length === 1) details.append(projectForm(project));
        });
        card.append(details);
        return card;
    }

    function projectForm(project) {
        const named = (label, name, node) => { node.name = name; return field(label, node); };
        const error = errorLine();
        const image = input('file', { accept: 'image/*' });
        const form = el('form', '', el('div', 'sb-grid',
            named('Название', 'name', input('text', { maxLength: 100, required: true, value: project.name })),
            named('Направление проекта', 'direction', select([['', 'Без направления'],
                ...projects.directions.map((item) => [item.id, item.name])], project.direction || '')),
            named('Категория', 'category', select([['', 'Выберите категорию'],
                ...projects.categories.map((item) => [item.id, item.name])], project.category)),
            named('Цена, сом (0: бесплатно)', 'price', input('number', { min: 0, value: project.price })),
            named('Номер для записи', 'phone_number', input('tel', { maxLength: 50, value: project.phone_number })),
            named('Адрес', 'address', input('text', { maxLength: 200, value: project.address })),
            named('Начало', 'time_start', input('datetime-local', { value: localTime(project.time_start) })),
            named('Конец', 'time_end', input('datetime-local', { value: localTime(project.time_end) })),
            named(project.image ? 'Заменить обложку' : 'Обложка', 'image', image)),
        coverPreview(project, image),
        named('Описание', 'title', input('textarea', { rows: 5, maxLength: 5000, value: project.title })),
        el('p', 'sb-muted', 'Время бишкекское.'));

        const save = async () => {
            const body = new FormData(form);
            if (!image.files.length) body.delete('image');
            await request(`projects/${project.id}/`, 'PATCH', body);
        };
        const finish = async () => { await load(); };
        const draft = button('Сохранить', project.is_published ? 'main' : 'plain', () => {
            if (form.reportValidity()) run(draft, error, async () => { await save(); await finish(); });
        });
        const controls = el('div', 'sb-row', draft);
        if (!project.is_published) {
            const publish = button('Опубликовать', 'main', () => {
                if (!form.reportValidity()) return;
                run(publish, error, async () => {
                    await save();
                    await request(`projects/${project.id}/publish/`, 'POST');
                    await finish();
                });
            });
            controls.append(publish);
            form.append(el('p', 'sb-muted', 'После публикации проект появится на сайте, а клубу придёт уведомление.'));
        }
        form.addEventListener('submit', (event) => event.preventDefault());
        form.append(error, controls);
        return form;
    }

    // ---------- отчёт ----------

    function reportView() {
        if (!data.teams.length) return [el('p', 'sb-muted', 'Мини-команд пока нет.')];
        const groups = new Map();
        data.teams.forEach((team) => {
            const name = team.project ? team.project.name : 'Без проекта';
            const key = team.project ? team.project.id : 0;
            if (!groups.has(key)) groups.set(key, { name, teams: [] });
            groups.get(key).teams.push(team);
        });
        return [...groups.values()].map(({ name, teams }) => {
            const total = { agreed: 0, review: 0, rejected: 0, pending: 0, total: 0 };
            teams.forEach((team) => Object.keys(total).forEach((key) => { total[key] += team.report[key]; }));
            return el('article', 'sb-card', el('p', 'sb-kicker', 'Проект'), el('h3', 'sb-title', name),
                el('p', 'sb-muted', `Всего спонсоров: ${total.total}`), total.total ? verdictBar(total) : null, counts(total),
                teams.map((team) => teamReport(team)));
        });
    }

    function teamReport(team) {
        const { report } = team;
        const head = ['Волонтёр', 'Спонсоров', 'Согласие', 'Рассматривают', 'Отказ', 'Ожидает', 'Пропущено дней'];
        const cell = (label, value, className = '') => {
            const node = el('td', className || (value === 0 ? 'sb-none' : ''), String(value));
            node.dataset.label = label;
            return node;
        };
        const rows = report.volunteers.map((row) => el('tr', '',
            cell(head[0], row.name), cell(head[1], row.total), cell(head[2], row.agreed), cell(head[3], row.review),
            cell(head[4], row.rejected), cell(head[5], row.pending),
            cell(head[6], row.missed_days, row.missed_days ? 'sb-warn' : '')));
        return el('section', 'sb-form', el('h4', 'sb-label', `${team.title} (${team.parent.name})`),
            el('p', 'sb-muted', `${deadlineLine(team)}. Всего ${report.total}, без волонтёра ${report.unassigned}, `
                + `сегодня не отмечено ${report.waiting_today}.`),
            counts(report),
            rows.length ? el('div', 'sb-scroll', el('table', 'sb-table sb-numbers', el('thead', '',
                el('tr', '', head.map((title) => el('th', '', title)))), el('tbody', '', rows))) : null);
    }

    // ---------- страница ----------

    /** Без мини-команды скачивается всё, что человеку можно. */
    async function downloadExcel(node, team) {
        const error = box.querySelector('.sb-top-error');
        await run(node, error, async () => {
            const res = await authFetch(`${API}teams/excel/${team ? `?team=${team.id}` : ''}`);
            if (!res.ok) throw new Error('Не получилось скачать файл. Попробуйте ещё раз.');
            const link = el('a');
            link.href = URL.createObjectURL(await res.blob());
            link.download = `Спонсоры ${team ? `${team.title.replace(/[\\/:*?"<>|]/g, ' ')} ` : ''}${today()}.xlsx`;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 60000);
        });
        if (error.textContent) error.scrollIntoView({ block: 'center' });
    }

    function toolbar() {
        const bar = el('div', 'sb-bar');
        if (canManage) {
            bar.append(tabs([['teams', 'Мини-команды'], ['projects', 'Проекты'], ['report', 'Отчёт']],
                view === 'new' ? 'teams' : view, (id) => { view = id; render(); }, 'Разделы'));
        }
        const actions = el('div', 'sb-row');
        if (canManage && data.can_create && view === 'teams') {
            actions.append(button('Создать мини-команду', 'main', () => { view = 'new'; render(); }));
        }
        // Одну мини-команду скачивают кнопкой у её таблицы
        const label = { all: 'Скачать всю базу', direction: 'Скачать направление' }[data.export];
        if (label) {
            const excel = button(label, 'plain', () => downloadExcel(excel));
            actions.append(excel);
        }
        bar.append(actions);
        return bar;
    }

    function teamsView() {
        if (!data.teams.length) {
            return [el('p', 'sb-muted', data.can_create && canManage
                ? 'Мини-команд пока нет. Создайте первую: у неё сразу появятся проект и база спонсоров.'
                : 'Вас пока не добавили в мини-команду.')];
        }
        const list = el('div');
        const drawList = () => {
            const groups = new Map();
            data.teams.filter((team) => (!search.parent || team.parent.key === search.parent)
                && matches(search.query, team.title, team.project?.name || '', ...team.members.map((member) => member.name)))
                .forEach((team) => {
                    if (!groups.has(team.parent.key)) groups.set(team.parent.key, []);
                    groups.get(team.parent.key).push(team);
                });
            list.replaceChildren(...[...groups.values()].sort((a, b) => a[0].parent.name.localeCompare(b[0].parent.name, 'ru'))
                .map((teams) => el('section', 'sb-group', el('h3', 'sb-group-name', teams[0].parent.name), teams.map(teamCard))));
            if (!groups.size) list.append(el('p', 'sb-muted', 'Ничего не нашлось. Измените поиск или направление.'));
        };
        drawList();
        if (data.teams.length < 4) return [list];

        const parents = new Map(data.teams.map((team) => [team.parent.key, team.parent.name]));
        const parent = select([['', 'Все направления и команды'], ...parents], search.parent);
        parent.setAttribute('aria-label', 'Направление или команда');
        parent.addEventListener('change', () => { search.parent = parent.value; drawList(); });
        return [el('div', 'sb-controls', searchInput('Найти мини-команду, проект или волонтёра', search.query,
            (value) => { search.query = value; drawList(); }), parents.size > 1 ? parent : null), list];
    }

    function render() {
        const views = {
            teams: teamsView,
            new: () => [newTeam()],
            report: reportView,
            projects: () => (projects.projects.length ? projects.projects.map(projectCard)
                : [el('p', 'sb-muted', 'Проектов пока нет. Они появляются вместе с мини-командой.')]),
        };
        const top = errorLine();
        top.classList.add('sb-top-error');
        box.replaceChildren(toolbar(), top, el('div', 'sb-list', views[view]()));
        renderTasks();
    }

    /** Свои задачи с доски и спонсоры без вердикта: на странице заданий они выглядят как задания. */
    function renderTasks() {
        if (!taskBox) return;
        const mine = data.teams.flatMap((team) => team.sponsors.map((sponsor) => ({ team, sponsor })))
            .filter(({ sponsor }) => sponsor.mine && !FINAL.includes(sponsor.status))
            .sort((a, b) => b.sponsor.needs_checkin - a.sponsor.needs_checkin);
        taskBox.replaceChildren();
        const tasks = board.myCards(data.teams);
        if (tasks.length) taskBox.append(el('h3', 'sb-title', 'Мои задачи в мини-команде'), el('div', 'sb-tasks', tasks));
        if (!mine.length) return;
        taskBox.append(el('h3', 'sb-title', 'Мои спонсоры'), el('div', 'sb-tasks', mine.map(taskCard)));
    }

    function taskCard({ team, sponsor }) {
        const isOpen = openTask === sponsor.id;
        const toggle = button(isOpen ? 'Свернуть' : 'Отметиться', sponsor.needs_checkin && !isOpen ? 'main' : 'plain', () => {
            openTask = isOpen ? null : sponsor.id;
            renderTasks();
        });
        toggle.setAttribute('aria-expanded', String(isOpen));
        const marked = sponsor.last_checkin === today();
        const state = marked ? el('p', 'sb-muted', sponsor.claimed ? 'Сегодня отмечено, заявка на баллы у куратора' : 'Сегодня отмечено')
            : sponsor.needs_checkin ? el('p', 'sb-warn', `Отметьтесь сегодня до ${team.deadline}`) : null;
        const card = el('article', 'sb-card',
            el('p', 'sb-kicker', `Мини-команда «${team.title}»`),
            el('h4', 'sb-title', sponsor.name),
            el('p', '', ...contact(sponsor.contact)),
            el('p', 'sb-counts', pill(sponsor.status)),
            sponsor.comment ? el('p', 'sb-muted', sponsor.comment) : '', state || '', (!isOpen && closedNote(team, sponsor)) || '',
            el('div', 'sb-row', toggle));
        if (isOpen) card.append(checkPanel(team, sponsor));
        return card;
    }

    async function load() {
        try {
            const [base] = await Promise.all([request('teams/'), loadProjects()]);
            if (!data && base.teams.length <= 2) base.teams.forEach((team) => open.add(team.id));
            data = base;
            render();
        } catch (err) {
            box.replaceChildren(el('p', 'sb-error', err.message));
        }
    }

    document.head.append(el('style', '', `
        .sb-bar { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
        .sb-tabs, .sb-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
        .sb-card { margin-bottom: 16px; padding: 20px; border: 1px solid rgba(128,140,160,.3); border-radius: 20px; background: rgba(128,140,160,.1); color: inherit; font-size: 15px; line-height: 1.45; text-align: left; overflow-wrap: anywhere; }
        .sb-head { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; }
        .sb-head > div { flex: 1 1 240px; min-width: 0; }
        .sb-head > .sb-actions { flex: 0 0 auto; }
        .sb-gap { margin-top: 12px; }
        .sb-kicker { margin: 0 0 2px; font-size: 13px; font-weight: 700; opacity: .75; }
        .sb-title { margin: 0; font-size: 19px; font-weight: 800; line-height: 1.25; }
        .sb-label { margin: 0 0 8px; font-size: 15px; font-weight: 800; }
        .sb-muted { margin: 4px 0 0; font-size: 14px; opacity: .75; }
        .sb-warn { margin: 8px 0 0; color: #d97706; font-weight: 700; }
        .sb-error { margin: 8px 0 0; color: #ef4444; font-size: 14px; } .sb-error:empty { display: none; }
        .sb-counts { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0 0; }
        .sb-pill { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 13px; font-weight: 700; white-space: nowrap; }
        .sb-agreed { background: #16a34a; color: #fff; }
        .sb-rejected { background: #dc2626; color: #fff; }
        .sb-review { background: #facc15; color: #1f2937; }
        .sb-pending { background: rgba(128,140,160,.3); color: inherit; }
        .sb-btn { display: inline-flex; align-items: center; justify-content: center; min-height: 40px; padding: 8px 14px; border: 1px solid transparent; border-radius: 12px; font: inherit; font-size: 14px; font-weight: 700; cursor: pointer; text-decoration: none; }
        .sb-btn:disabled { opacity: .5; cursor: default; }
        .sb-btn:focus-visible, .sb-input:focus-visible { outline: 2px solid #3b82f6; outline-offset: 2px; }
        .sb-main { background: #2563EB; color: #fff; }
        .sb-plain, .sb-tab { background: transparent; border-color: rgba(128,140,160,.5); color: inherit; }
        .sb-tab[aria-pressed="true"] { background: #2563EB; border-color: #2563EB; color: #fff; }
        .sb-danger { background: transparent; border-color: #ef4444; color: #ef4444; }
        .sb-cover { min-height: 0; padding: 0; overflow: hidden; border-color: rgba(128,140,160,.4); background: rgba(128,140,160,.12); cursor: zoom-in; }
        .sb-cover img { display: block; }
        .sb-cover-small { flex: none; width: 88px; height: 88px; } .sb-cover-small img { width: 100%; height: 100%; object-fit: cover; }
        .sb-cover-small + div { flex-basis: 150px; }
        .sb-cover-full { max-width: 100%; margin-top: 6px; } .sb-cover-full img { max-width: 100%; max-height: 280px; }
        .sb-preview { margin-top: 10px; }
        .sb-viewer { max-width: 100vw; max-height: 100vh; margin: auto; padding: 0; border: 0; background: none; text-align: center; cursor: zoom-out; }
        .sb-viewer::backdrop { background: rgba(0,0,0,.85); }
        .sb-viewer img { display: block; max-width: 94vw; max-height: calc(100vh - 100px); margin: 0 auto 12px; border-radius: 12px; }
        .sb-choices { display: flex; flex-wrap: wrap; gap: 8px; }
        .sb-choice { opacity: .45; } .sb-choice[aria-pressed="true"] { opacity: 1; box-shadow: 0 0 0 3px #3b82f6; }
        .sb-form { margin-top: 16px; padding-top: 16px; border-top: 1px solid rgba(128,140,160,.25); }
        .sb-panel .sb-form, form.sb-card { margin-top: 0; } .sb-panel .sb-form { padding-top: 0; border-top: 0; }
        form.sb-card { padding: 20px; border: 1px solid rgba(128,140,160,.3); }
        .sb-form > .sb-row, .sb-form form > .sb-row { margin-top: 12px; }
        .sb-form summary { cursor: pointer; font-weight: 700; }
        .sb-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 0 12px; }
        .sb-field { display: block; margin-top: 10px; } .sb-field[hidden] { display: none; }
        .sb-field span { display: block; margin-bottom: 4px; font-size: 13px; opacity: .85; }
        .sb-input { box-sizing: border-box; width: 100%; min-height: 44px; padding: 10px 12px; border: 1px solid rgba(128,140,160,.5); border-radius: 12px; background: rgba(128,140,160,.12); color: inherit; font: inherit; font-size: 16px; }
        .sb-input option { color: #111; background: #fff; }
        .sb-tasks { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); align-items: start; gap: 16px; margin-top: 16px; }
        .sb-tasks + .sb-title { margin-top: 24px; } .sb-tasks .sb-card { margin: 0; } .sb-tasks p { margin: 6px 0 0; } .sb-tasks .sb-row { margin-top: 14px; } .sb-tasks a { color: inherit; text-decoration: underline; }
        [data-sponsor-tasks]:not(:empty) ~ #tasksEmptyState { display: none; }
        .sb-scroll { container-type: inline-size; margin-top: 16px; }
        .sb-table { width: 100%; border-collapse: collapse; font-size: 14px; overflow-wrap: break-word; }
        .sb-input::-webkit-calendar-picker-indicator { filter: invert(.55); }
        .sb-table th { padding: 8px 10px; text-align: left; font-size: 13px; opacity: .75; }
        .sb-table td { padding: 10px; border-top: 1px solid rgba(128,140,160,.25); vertical-align: top; }
        .sb-table td .sb-warn { margin: 0; }
        .sb-table a { color: inherit; text-decoration: underline; }
        .sb-mine > td { background: rgba(37,99,235,.12); }
        .sb-tools .sb-row { flex-wrap: nowrap; justify-content: flex-end; gap: 6px; } .sb-tools .sb-btn { min-height: 36px; padding: 6px 10px; font-size: 13px; }
        .sb-icon { min-width: 40px; } .sb-icon[aria-expanded="true"] { background: rgba(128,140,160,.3); }
        .sb-group + .sb-group { margin-top: 28px; }
        .sb-group-name { margin: 0 0 12px; font-size: 22px; font-weight: 800; line-height: 1.25; }
        .sb-facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px 20px; margin: 14px 0 0; }
        .sb-facts dt { font-size: 13px; opacity: .75; } .sb-facts dd { margin: 0; font-weight: 600; }
        .sb-meter { display: flex; gap: 3px; height: 10px; margin-top: 16px; border-radius: 5px; overflow: hidden; } .sb-meter span { flex: 1 1 0; min-width: 6px; }
        .sb-legend { display: flex; flex-wrap: wrap; gap: 4px 18px; margin: 10px 0 0; padding: 0; list-style: none; font-size: 14px; }
        .sb-dot { display: inline-block; width: 10px; height: 10px; margin-right: 7px; border-radius: 50%; } .sb-none { opacity: .5; }
        .sb-sections { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px 20px; margin-top: 18px; border-bottom: 1px solid rgba(128,140,160,.3); }
        .sb-sections .sb-tabs { gap: 20px; margin-bottom: -1px; } .sb-sections > .sb-row { padding-bottom: 12px; }
        .sb-sections .sb-tab { min-height: 44px; padding: 8px 0; border: 0; border-bottom: 3px solid transparent; border-radius: 0; font-size: 15px; opacity: .75; }
        .sb-sections .sb-tab[aria-pressed="true"] { background: none; border-color: #3b82f6; color: inherit; opacity: 1; }
        .sb-pane { margin-top: 16px; } .sb-pane > .sb-form:first-child { margin-top: 0; padding-top: 0; border-top: 0; }
        .sb-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin: 16px 0; } .sb-list > .sb-controls { margin-top: 0; }
        .sb-controls .sb-input { flex: 1 1 220px; width: auto; min-width: 0; } .sb-controls .sb-tab { min-height: 36px; padding: 6px 12px; font-size: 13px; }
        .sb-base .sb-line > td:first-child { box-shadow: inset 4px 0 0 var(--line); padding-left: 16px; }
        .sb-base td:nth-child(2) { overflow-wrap: anywhere; min-width: 126px; } .sb-base td:nth-child(4) { min-width: 110px; }
        .sb-base td, .sb-base th { padding-left: 8px; padding-right: 8px; }
        @container (min-width: 961px) { .sb-base td:nth-child(2) { min-width: 170px; } }
        .sb-line-agreed { --line: #16a34a; } .sb-line-review { --line: #facc15; } .sb-line-rejected { --line: #dc2626; } .sb-line-pending { --line: rgba(128,140,160,.6); }
        .sb-numbers th:not(:first-child), .sb-numbers td:not(:first-child) { text-align: center; font-variant-numeric: tabular-nums; }
        .sb-numbers td:first-child { font-weight: 700; }
        .sb-panel-row > td { border-top: 0; background: rgba(128,140,160,.1); }
        .sb-history, .sb-members { margin: 12px 0 0; padding: 0; list-style: none; } .sb-history li { padding: 6px 0; }
        .sb-members li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 0; border-top: 1px solid rgba(128,140,160,.25); }
        .sb-members b { flex: 1 1 160px; } .sb-members .sb-input { flex: 0 1 220px; width: auto; }
        @media (max-width: 760px) { .sb-card, form.sb-card { padding: 16px; } }
        /* Рядом меню: значки встают под кнопкой, чтобы таблица поместилась */
        @container (max-width: 960px) { .sb-tools .sb-row { flex-wrap: wrap; width: 100px; } .sb-tools .sb-btn { flex: 1 1 auto; } }
        /* Телефон: каждая строка таблицы становится карточкой */
        @container (max-width: 760px) {
            .sb-table thead { display: none; }
            .sb-table, .sb-table tbody, .sb-table tr, .sb-table td { display: block; }
            .sb-table tr { margin-bottom: 12px; border: 1px solid rgba(128,140,160,.35); border-radius: 14px; overflow: hidden; }
            .sb-table td { display: flex; gap: 12px; padding: 8px 12px; border-top: 0; }
            .sb-table td::before { content: attr(data-label); flex: 0 0 96px; font-size: 13px; opacity: .75; }
            .sb-table td.sb-tools, .sb-table td.sb-panel { display: block; text-align: left; white-space: normal; }
            .sb-table td.sb-tools::before, .sb-table td.sb-panel::before { content: none; }
            .sb-tools .sb-row { flex-wrap: nowrap; justify-content: flex-start; width: auto; } .sb-tools .sb-btn { flex: 0 0 auto; min-height: 44px; } .sb-icon { min-width: 48px; }
            .sb-numbers td:not(:first-child) { text-align: left; }
            /* Спонсор: имя и вердикт сверху, остальное под ними */
            .sb-base .sb-line { display: grid; grid-template-columns: minmax(0, 1fr) auto; border-left: 5px solid var(--line); }
            .sb-base .sb-line > td { grid-column: 1 / -1; }
            .sb-base .sb-line > td:first-child { grid-column: 1; padding: 12px 8px 4px 12px; box-shadow: none; font-size: 17px; }
            .sb-base .sb-line > td:nth-child(3) { grid-column: 2; grid-row: 1; align-items: flex-start; padding: 12px 12px 4px 0; }
            .sb-table td.sb-empty { display: none; }
            .sb-base .sb-line > td:first-child::before, .sb-base .sb-line > td:nth-child(3)::before { content: none; }
            .sb-base .sb-line > td.sb-tools { padding-bottom: 12px; }
        }
    `));

    window.loadSponsorBase = load;
    if (!canManage && localStorage.getItem('access')) load(); // карточки заданий нужны сразу, до открытия вкладки
})();
