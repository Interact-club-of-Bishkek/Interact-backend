/* Доска задач мини-команды: «Сделать», «В работе», «Готово».
 *
 * Вкладка внутри карточки мини-команды и карточки «Мои задачи» на странице заданий.
 * Подключается перед sponsors.js, оттуда же берёт элементы, запросы и стили sb-*.
 */
window.createTeamBoard = (ui) => {
    'use strict';

    const { el, button, iconButton, confirmButton, field, input, select, errorLine, run, request, replaceTeam, render, today } = ui;

    const COLUMNS = [['todo', 'Сделать'], ['doing', 'В работе'], ['done', 'Готово']];
    const DONE_SHOWN = 5;
    let editing = null;             // задача, открытая для правки
    const allDone = new Set();      // мини-команды, где показаны все сделанные задачи

    const short = (iso) => iso.split('-').reverse().slice(0, 2).join('.');
    const nextDay = (iso) => new Date(Date.parse(iso) + 864e5).toISOString().slice(0, 10);
    const active = (team) => team.tasks.filter((task) => task.status !== 'done');
    const isOverdue = (task) => task.status !== 'done' && task.deadline && task.deadline < today();

    function due(task) {
        if (task.status === 'done') return el('span', 'tb-due', `Сделано ${short(task.done_on)}`);
        if (!task.deadline) return el('span', 'tb-due', 'Без срока');
        const now = today();
        if (task.deadline < now) return el('span', 'tb-due tb-late', `Просрочено, срок был ${short(task.deadline)}`);
        if (task.deadline === now) return el('span', 'tb-due tb-soon', 'Срок сегодня');
        if (task.deadline === nextDay(now)) return el('span', 'tb-due tb-soon', 'Срок завтра');
        return el('span', 'tb-due', `До ${short(task.deadline)}`);
    }

    /** Кнопки, которые двигают задачу. Название говорит, что произойдёт. */
    function moves(task, error) {
        const send = (label, kind, path, method, body) => {
            const node = button(label, kind, () => run(node, error, async () => replaceTeam(await request(path, method, body))));
            node.setAttribute('aria-label', `${label}: ${task.title}`);
            return node;
        };
        const move = (label, kind, status) => send(label, kind, `board/${task.id}/`, 'PATCH', { status });
        if (task.can_take) return [send('Взять себе', 'main', `board/${task.id}/take/`, 'POST')];
        if (!task.can_move) return [];
        return {
            todo: () => (task.assignee ? [move('Начать', task.mine ? 'main' : 'plain', 'doing')] : []),
            doing: () => [move('Готово', task.mine ? 'main' : 'plain', 'done'), move('Отложить', 'plain', 'todo')],
            done: () => [move('Вернуть в работу', 'plain', 'doing')],
        }[task.status]();
    }

    function taskForm(team, task) {
        const title = input('text', { maxLength: 200, required: true, value: task ? task.title : '' });
        const note = input('textarea', { rows: 2, maxLength: 1000, value: task ? task.note : '' });
        const deadline = input('date', { value: task?.deadline || '' });
        if (!task?.deadline || task.deadline >= today()) deadline.min = today();
        const people = [['', 'Любой, кто возьмёт'], ...team.members.map((member) => [member.id, member.name])];
        if (task?.assignee && !team.members.some((member) => member.id === task.assignee.id)) {
            people.push([task.assignee.id, task.assignee.name]);
        }
        const person = select(people, task?.assignee ? task.assignee.id : '');
        const error = errorLine();
        const save = button(task ? 'Сохранить' : 'Добавить', 'main');
        save.type = 'submit';
        const remove = task && confirmButton('Удалить', 'Точно удалить?', (node) => run(node, error, async () => {
            const result = await request(`board/${task.id}/`, 'DELETE');
            editing = null;
            replaceTeam(result);
        }));
        const form = el('form', task ? 'tb-edit' : 'sb-form tb-add', task ? null : el('p', 'sb-label', 'Новая задача'),
            el('div', 'sb-grid', field('Что сделать', title), field('Срок (можно без него)', deadline), field('Кто делает', person)),
            field('Подробности (необязательно)', note), error,
            el('div', 'sb-row sb-gap', save,
                task ? button('Отмена', 'plain', () => { editing = null; render(); }) : null, remove));
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(save, error, async () => {
                const body = { title: title.value.trim(), note: note.value.trim(), deadline: deadline.value || null, assignee: person.value || null };
                const result = task ? await request(`board/${task.id}/`, 'PATCH', body)
                    : await request('board/', 'POST', { ...body, team: team.id });
                editing = null;
                replaceTeam(result);
                // Задачи вносят подряд: сразу ставим курсор в новую строку
                if (!task) document.querySelector(`[data-team="${team.id}"] .tb-add input`)?.focus();
            });
        });
        return form;
    }

    function taskCard(team, task) {
        if (editing === task.id && team.rights.lead) return el('li', 'tb-task', taskForm(team, task));
        const error = errorLine();
        const controls = el('div', 'sb-row', moves(task, error));
        if (team.rights.lead) {
            controls.append(iconButton('pen', `Править задачу: ${task.title}`, () => { editing = task.id; render(); }, false));
        }
        return el('li', `tb-task${task.mine ? ' tb-mine' : ''}`, el('b', 'tb-title', task.title),
            task.note ? el('p', 'tb-note', task.note) : null,
            el('p', 'tb-meta', due(task), el('span', '', task.assignee ? (task.mine ? 'Вы' : task.assignee.name) : 'Свободна')),
            error, controls.children.length ? controls : null);
    }

    function column(team, status, name) {
        const tasks = team.tasks.filter((task) => task.status === status);
        const cut = status === 'done' && !allDone.has(team.id) && tasks.length > DONE_SHOWN;
        const shown = cut ? tasks.slice(0, DONE_SHOWN) : tasks;
        return el('section', `tb-column tb-${status}`, el('h4', 'tb-name', name, el('span', '', String(tasks.length))),
            tasks.length ? el('ul', '', shown.map((task) => taskCard(team, task))) : el('p', 'sb-muted', 'Пусто'),
            cut ? button(`Показать все: ${tasks.length}`, 'plain', () => { allDone.add(team.id); render(); }) : null);
    }

    /** Вкладка «Задачи» в карточке мини-команды. */
    function pane(team, state) {
        const form = state.addingTask && team.rights.lead ? taskForm(team) : null;
        if (!team.tasks.length) {
            return [form, el('p', 'sb-muted', team.rights.lead ? 'Задач пока нет. Добавьте первую и выберите, кто её сделает.'
                : 'Задач пока нет. Их ставит мини-куратор.')];
        }
        return [form, el('div', 'tb-wrap', el('div', 'tb-board', COLUMNS.map(([status, name]) => column(team, status, name))))];
    }

    function tools(team, state) {
        if (!team.rights.lead) return null;
        const add = button(state.addingTask ? 'Скрыть форму' : 'Добавить задачу', state.addingTask ? 'plain' : 'main',
            () => { state.addingTask = !state.addingTask; render(); });
        add.setAttribute('aria-expanded', String(Boolean(state.addingTask)));
        return el('div', 'sb-row', add);
    }

    /** Строка для свёрнутой карточки мини-команды. */
    function summary(team) {
        const count = (status) => team.tasks.filter((task) => task.status === status).length;
        return team.tasks.length ? `Сделать ${count('todo')}, в работе ${count('doing')}, готово ${count('done')}` : 'Пока нет';
    }

    /** Мои несделанные задачи для страницы заданий. */
    function myCards(teams) {
        const mine = teams.flatMap((team) => active(team).filter((task) => task.mine).map((task) => ({ team, task })))
            .sort((a, b) => (a.task.deadline || '9').localeCompare(b.task.deadline || '9'));
        return mine.map(({ team, task }) => {
            const error = errorLine();
            return el('article', 'sb-card', el('p', 'sb-kicker', `Мини-команда «${team.title}»`), el('h4', 'sb-title', task.title),
                task.note ? el('p', 'tb-note', task.note) : '',
                el('p', 'tb-meta', due(task), el('span', '', task.status === 'doing' ? 'В работе' : 'Ещё не начата')),
                error, el('div', 'sb-row', moves(task, error)));
        });
    }

    document.head.append(el('style', '', `
        .tb-wrap { container-type: inline-size; margin-top: 16px; }
        .tb-board { display: grid; gap: 16px; align-items: start; }
        @container (min-width: 700px) { .tb-board { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
        .tb-column { min-width: 0; padding: 14px; border-radius: 16px; background: rgba(128,140,160,.12); }
        .tb-column ul { display: grid; gap: 10px; margin: 0; padding: 0; list-style: none; } .tb-column > .sb-btn { margin-top: 10px; }
        .tb-name { display: flex; justify-content: space-between; margin: 0 0 10px; font-size: 16px; font-weight: 800; } .tb-name span { opacity: .75; }
        .tb-task { min-width: 0; padding: 12px; border: 1px solid rgba(128,140,160,.35); border-radius: 12px; background: rgba(128,140,160,.1); }
        .tb-mine { border-color: #3b82f6; background: rgba(37,99,235,.12); }
        .tb-title { display: block; font-size: 15px; line-height: 1.35; } .tb-done .tb-title { font-weight: 600; opacity: .8; }
        .tb-note { margin: 4px 0 0; font-size: 14px; white-space: pre-line; opacity: .85; }
        .tb-meta { display: flex; flex-wrap: wrap; gap: 2px 14px; margin: 8px 0 0; font-size: 13px; }
        .tb-due { font-weight: 700; } .tb-soon { color: #d97706; } .tb-late { color: #ef4444; }
        .tb-task .sb-row { margin-top: 10px; } .tb-task .sb-btn { min-height: 40px; padding: 6px 12px; font-size: 13px; }
        .tb-edit .sb-field:first-child { margin-top: 0; }
        .tb-late-line { margin: 8px 0 0; color: #ef4444; font-weight: 700; }
    `));

    return { pane, tools, summary, myCards, activeCount: (team) => active(team).length, overdueCount: (team) => team.tasks.filter(isOverdue).length };
};
