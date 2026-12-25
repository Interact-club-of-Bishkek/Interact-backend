/* Посещаемость в панелях куратора и президента.
 *
 * <div data-attendance></div> — таблица за месяц: строки — волонтёры направления, столбцы — собрания из базы.
 * Нажатие на ячейку меняет отметку: был → не был → уваж. → пусто. Отметки уходят кнопкой «Сохранить».
 * <div data-attendance="view"></div> — та же таблица только для просмотра (панель президента).
 * loadAttendance() загружает таблицу при открытии вкладки. Тот же журнал ведёт пристав в /bailiff-panel/.
 * Стили mt-* берутся из meetings.js. Нужен auth.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const API = '/api/attendance/';
    const NEXT = { '': 'present', present: 'absent', absent: 'excused', excused: '', late: 'present' };
    // Опоздание ставит пристав в своём журнале, здесь его только видно
    const LABELS = { '': '—', present: 'был', absent: 'не был', excused: 'уваж.', late: 'опоздал' };
    const box = document.querySelector('[data-attendance]');
    if (!box) return;
    const viewOnly = box.dataset.attendance === 'view';

    let directions = null;
    let direction = '';
    let month = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Bishkek' }).slice(0, 7);
    let journal = null;
    let changes = new Map(); // "id_дата" → новая отметка
    let requested = 0;

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }

    function button(label, className, action) {
        const node = el('button', className, label);
        node.type = 'button';
        node.addEventListener('click', action);
        return node;
    }

    async function request(path, body) {
        let res;
        try {
            res = await authFetch(API + path, body && {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
            });
        } catch (err) {
            throw new Error('Нет связи. Проверьте интернет и попробуйте ещё раз.');
        }
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || data.detail || `Ошибка ${res.status}`);
        return data;
    }

    const message = el('p', '');
    message.setAttribute('role', 'status');
    const say = (text, isError) => { message.className = isError ? 'mt-error' : 'mt-state mt-ok'; message.textContent = text; };

    const saved = (person, date) => person.records[date] || '';
    const mark = (person, date) => changes.get(`${person.id}_${date}`) ?? saved(person, date);

    function setMark(person, date, status) {
        const key = `${person.id}_${date}`;
        if (status === saved(person, date)) changes.delete(key);
        else changes.set(key, status);
    }

    // ---------- сохранение ----------

    const saveButton = button('Сохранить', 'mt-btn mt-yes at-save', save);

    function drawSave() {
        saveButton.textContent = `Сохранить (${changes.size})`;
        saveButton.hidden = !changes.size;
    }

    async function save() {
        if (!changes.size) return true;
        saveButton.disabled = true;
        const sent = new Map(changes);
        const records = [...sent].map(([key, status]) => {
            const [id, date] = key.split('_');
            return { volunteer_id: Number(id), date, status: status || null };
        });
        let isSaved = true;
        try {
            await request('mark_bulk/', { direction_id: Number(direction), records });
            records.forEach((record) => {
                journal.volunteers.find((person) => person.id === record.volunteer_id).records[record.date] = record.status;
            });
            // Пока шёл запрос, отметку могли поменять ещё раз
            sent.forEach((status, key) => { if (changes.get(key) === status) changes.delete(key); });
            say('Сохранено');
        } catch (err) {
            isSaved = false;
            say(err.message, true);
        }
        saveButton.disabled = false;
        drawSave();
        return isSaved;
    }

    // ---------- таблица ----------

    function cell(person, date) {
        const answer = person.answers[date];
        const node = viewOnly ? el('span', '') : button('', 'at-mark', () => {
            setMark(person, date, NEXT[mark(person, date)]);
            draw();
            drawSave();
            say('');
        });
        const draw = () => {
            const status = mark(person, date);
            node.className = `at-mark at-${status || 'none'}`;
            node.textContent = LABELS[status];
            if (!viewOnly) node.setAttribute('aria-label', `${person.name}, ${dayName(date)}: ${status ? LABELS[status] : 'не отмечен'}`);
        };
        draw();
        return el('td', '', node, answer
            ? el('span', 'at-answer', answer.will_attend ? 'обещал(а) быть' : `не сможет: ${answer.reason}`) : null);
    }

    const dayName = (date) => new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short' }).format(new Date(`${date}T00:00:00`));

    function table() {
        const { dates, volunteers, meetings } = journal;
        if (!volunteers.length) return el('p', 'mt-muted', 'В этом направлении пока нет волонтёров.');
        if (!dates.length) return el('p', 'mt-muted', 'В этом месяце собраний ещё не было. Столбец появится в день собрания, которое объявил президент.');
        const head = el('tr', '', el('th', 'at-name', 'ФИО'), ...dates.map((date) => {
            const all = button('Все были', 'at-all', () => {
                volunteers.filter((person) => !mark(person, date)).forEach((person) => setMark(person, date, 'present'));
                say('');
                renderTable();
            });
            all.setAttribute('aria-label', `${dayName(date)}: отметить остальных «был»`);
            return el('th', '', el('b', '', dayName(date)), el('span', 'at-title', (meetings[date] || []).join(', ')), viewOnly ? null : all);
        }));
        head.querySelectorAll('th').forEach((node) => { node.scope = 'col'; });
        const rows = volunteers.map((person) => {
            const name = el('th', 'at-name', person.name);
            name.scope = 'row';
            return el('tr', '', name, ...dates.map((date) => cell(person, date)));
        });
        return el('div', 'at-scroll', el('table', 'at-table', el('thead', '', head), el('tbody', '', ...rows)));
    }

    const place = el('div', '');
    function renderTable() {
        const left = place.querySelector('.at-scroll')?.scrollLeft || 0;
        place.replaceChildren(table());
        const scroller = place.querySelector('.at-scroll');
        if (scroller) scroller.scrollLeft = left;
        drawSave();
    }

    // ---------- направление и месяц ----------

    const monthLabel = el('b', 'at-month');
    // Несохранённые отметки не теряем: сначала отправляем их
    const switchTo = (apply) => async () => { if (await save()) { apply(); loadJournal(); } };
    const shift = (step) => switchTo(() => {
        const [year, number] = month.split('-').map(Number);
        const index = year * 12 + number - 1 + step;
        month = `${Math.floor(index / 12)}-${String(index % 12 + 1).padStart(2, '0')}`;
    });

    function toolbar() {
        const select = el('select', 'mt-input at-direction', ...directions.map((item) => new Option(item.name, item.id)));
        select.setAttribute('aria-label', 'Направление');
        select.value = direction;
        select.addEventListener('change', async () => {
            const wanted = select.value;
            await switchTo(() => { direction = wanted; })();
            select.value = direction;
        });
        const back = button('‹', 'at-arrow', shift(-1));
        const forward = button('›', 'at-arrow', shift(1));
        back.setAttribute('aria-label', 'Предыдущий месяц');
        forward.setAttribute('aria-label', 'Следующий месяц');
        return el('div', 'at-toolbar', directions.length > 1 ? select : el('b', 'at-only', directions[0].name),
            el('div', 'at-months', back, monthLabel, forward));
    }

    async function loadJournal() {
        requested += 1;
        const turn = requested;
        const name = new Intl.DateTimeFormat('ru-RU', { month: 'long', year: 'numeric' }).format(new Date(`${month}-01T00:00:00`));
        monthLabel.textContent = name.replace(' г.', '');
        try {
            const data = await request(`month_journal/?direction_id=${direction}&month=${month}`);
            if (turn !== requested) return; // уже выбрали другой месяц
            journal = data;
            changes = new Map();
            renderTable();
            // На телефоне сразу видно последнее собрание: чаще всего отмечают его
            const scroller = place.querySelector('.at-scroll');
            if (scroller) scroller.scrollLeft = scroller.scrollWidth;
        } catch (err) {
            if (turn !== requested) return;
            place.replaceChildren(el('p', 'mt-error', err.message));
        }
    }

    async function load() {
        if (changes.size) return; // вернулись на вкладку с несохранёнными отметками
        try {
            if (!directions) {
                directions = await request('directions/');
                if (directions.length) {
                    direction = String(directions[0].id);
                    box.replaceChildren(toolbar(),
                        el('p', 'mt-muted at-hint', viewOnly
                            ? 'Отметки ставят кураторы направлений и пристав.'
                            : 'Нажимайте на ячейку, чтобы сменить отметку: был, не был, уваж. Потом нажмите «Сохранить».'),
                        place, message, saveButton);
                }
            }
        } catch (err) {
            directions = null;
            box.replaceChildren(el('p', 'mt-error', err.message));
            return;
        }
        if (!directions.length) {
            box.replaceChildren(el('p', 'mt-muted', 'За Вами не закреплено направление, поэтому отмечать пока некого. Направление назначает администратор сайта.'));
            return;
        }
        say('');
        await loadJournal();
    }

    addEventListener('beforeunload', (event) => { if (changes.size) event.preventDefault(); });

    document.head.append(el('style', '', `
        .at-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
        .at-direction { width: auto; max-width: 100%; font-weight: 700; } .at-only { font-size: 19px; font-weight: 800; }
        .at-months { display: flex; align-items: center; gap: 8px; } .at-month { min-width: 130px; text-align: center; font-weight: 700; }
        .at-arrow { width: 44px; height: 44px; border: 1px solid rgba(128,140,160,.5); border-radius: 14px; font-size: 24px; line-height: 1; }
        .at-hint { margin-bottom: 14px; }
        .at-scroll { max-width: 100%; max-height: 70vh; overflow: auto; border: 1px solid rgba(128,140,160,.3); border-radius: 18px; }
        .at-table { border-collapse: separate; border-spacing: 0; font-size: 14px; }
        .at-table th, .at-table td { min-width: 116px; padding: 8px; border-bottom: 1px solid rgba(128,140,160,.25); text-align: center; vertical-align: top; }
        .at-table thead th { position: sticky; top: 0; z-index: 2; background: #131b2c; } .at-table thead b { display: block; font-size: 16px; font-weight: 800; }
        .at-table .at-name { position: sticky; left: 0; z-index: 1; min-width: 130px; max-width: 170px; background: #131b2c; font-weight: 700; text-align: left; vertical-align: middle; overflow-wrap: anywhere; } .at-table thead .at-name { z-index: 3; }
        .at-title { display: block; margin: 2px auto 0; max-width: 150px; font-size: 12px; font-weight: 400; opacity: .75; }
        .at-all { min-height: 36px; margin-top: 4px; padding: 0 10px; border-radius: 10px; font-size: 12px; font-weight: 700; text-decoration: underline; }
        .at-mark { width: 100%; min-height: 44px; border-radius: 12px; font-weight: 800; } .at-none { border: 1px dashed rgba(128,140,160,.6); opacity: .8; }
        span.at-mark { display: flex; align-items: center; justify-content: center; } span.at-none { border: 0; }
        .at-present { background: #15803d; color: #fff; } .at-absent { background: #b91c1c; color: #fff; } .at-excused { background: #1d4ed8; color: #fff; } .at-late { background: #92400e; color: #fff; }
        .at-answer { display: block; max-width: 160px; margin: 4px auto 0; font-size: 12px; line-height: 1.3; opacity: .8; overflow-wrap: anywhere; }
        .at-save { position: sticky; bottom: 16px; z-index: 4; display: block; width: 100%; max-width: 360px; margin: 16px auto 0; box-shadow: 0 8px 24px rgba(0,0,0,.4); } .at-save[hidden] { display: none; }
    `));

    window.loadAttendance = load;
})();
