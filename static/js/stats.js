/* Статистика в панели президента.
 *
 * <div data-stats></div> — сводка: фильтры, цифры, баллы по месяцам, направления, топ волонтёров.
 * loadStats() загружает её при открытии вкладки, openVolunteer(id) открывает карточку волонтёра.
 * Нужен auth.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const PERIODS = { 30: '30 дней', year: 'Этот год', all: 'Всё время' };
    const root = document.querySelector('[data-stats]');
    const filter = { period: 'year', direction: '' };
    let requested = 0;

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }
    const number = (value) => new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 }).format(value);
    const month = (iso, style) => new Intl.DateTimeFormat('ru-RU', style).format(new Date(`${iso}T00:00:00`));

    async function get(path) {
        const res = await authFetch(`/api/stats/${path}`);
        if (res.status === 403) throw new Error('Статистику видят президент и администраторы.');
        if (!res.ok) throw new Error('Не удалось загрузить статистику. Попробуйте ещё раз.');
        return res.json();
    }
    const problem = (err) => el('p', 'st-empty', err instanceof TypeError ? 'Нет связи. Проверьте интернет.' : err.message);

    function avatar(person, size = '') {
        if (person.photo) {
            const image = el('img', `st-avatar ${size}`);
            image.src = person.photo;
            image.alt = '';
            return image;
        }
        const initials = person.name.split(/\s+/).slice(0, 2).map((part) => part[0] || '').join('').toUpperCase();
        const node = el('span', `st-avatar ${size}`, initials);
        node.setAttribute('aria-hidden', 'true');
        return node;
    }

    const tile = (label, value, note) => el('div', 'st-tile',
        el('span', 'st-label', label), el('b', 'st-value', value), note ? el('span', 'st-note', note) : null);

    // Столбики по месяцам: значение видно при наведении, нажатии или переходе клавишей Tab
    function monthChart(months) {
        const max = Math.max(...months.map((item) => item.points), 1);
        const tip = el('p', 'st-tip', 'Нажмите на месяц, чтобы увидеть баллы');
        const bars = months.map((item) => {
            const name = month(item.month, { month: 'long', year: 'numeric' });
            const fill = el('span', 'st-bar');
            fill.style.height = `${Math.max(0, item.points) * 100 / max}%`;
            const bar = el('button', 'st-column', el('span', 'st-plot', fill),
                el('span', 'st-axis', month(item.month, { month: 'short' }).slice(0, 3)));
            bar.type = 'button';
            bar.setAttribute('aria-label', `${name}: ${number(item.points)}`);
            const show = () => {
                bars.forEach((other) => other.classList.toggle('st-on', other === bar));
                tip.textContent = `${name}: ${number(item.points)} б.`;
            };
            ['pointerenter', 'focus', 'click'].forEach((event) => bar.addEventListener(event, show));
            return bar;
        });
        return el('div', '', tip, el('div', 'st-chart', ...bars));
    }

    // ---------- сводка ----------

    function filters(directions) {
        const periods = el('div', 'st-periods', ...Object.entries(PERIODS).map(([key, label]) => {
            const node = el('button', '', label);
            node.type = 'button';
            node.setAttribute('aria-pressed', String(filter.period === key));
            node.addEventListener('click', () => { filter.period = key; load(); });
            return node;
        }));
        const select = el('select', 'st-select', new Option('Весь клуб', ''),
            ...directions.map((item) => new Option(item.name, item.id)));
        select.value = filter.direction;
        select.setAttribute('aria-label', 'Направление');
        select.addEventListener('change', () => { filter.direction = select.value; load(); });
        return el('div', 'st-filters', periods, select, excelButton());
    }

    // Тот же Excel, что у пристава. Фильтры на него не действуют, поэтому об этом сказано рядом с кнопкой
    function excelButton() {
        const note = el('span', 'st-note', 'Весь клуб за всё время');
        note.setAttribute('role', 'status');
        const button = el('button', 'st-excel', 'Скачать таблицу баллов');
        button.type = 'button';
        button.addEventListener('click', async () => {
            button.disabled = true;
            note.classList.remove('st-minus');
            note.textContent = 'Готовим файл…';
            try {
                const res = await authFetch('/api/attendance/download_all_stats_excel/');
                if (!res.ok) throw new Error('Не удалось скачать таблицу. Попробуйте ещё раз.');
                const link = el('a');
                link.href = URL.createObjectURL(await res.blob());
                link.download = `Баллы ${new Date().toLocaleDateString('sv')}.xlsx`;
                document.body.append(link);
                link.click();
                link.remove();
                setTimeout(() => URL.revokeObjectURL(link.href), 60000); // iPhone читает файл не сразу
                note.textContent = 'Весь клуб за всё время';
            } catch (err) {
                note.classList.add('st-minus');
                note.textContent = err instanceof TypeError ? 'Нет связи. Проверьте интернет.' : err.message;
            } finally {
                button.disabled = false;
            }
        });
        return el('div', 'st-export', button, note);
    }

    function directionTable(directions) {
        const max = Math.max(...directions.map((item) => item.points), 1);
        const head = el('tr', '', ...['Направление', 'Баллы', 'С отчётами', 'Посещаемость'].map((text) => el('th', '', text)));
        return el('div', 'st-scroll', el('table', 'st-table', el('thead', '', head), el('tbody', '', ...directions.map((item) => {
            const fill = el('i', '');
            fill.style.width = `${Math.max(0, item.points) * 100 / max}%`;
            return el('tr', '',
                el('td', '', el('b', '', item.name), el('span', 'st-track', fill)),
                el('td', '', number(item.points)),
                el('td', '', `${item.active} из ${item.volunteers}`),
                el('td', '', item.attendance === null ? '—' : `${item.attendance}%`));
        }))));
    }

    function topList(top) {
        return el('ol', 'st-top', ...top.map((person, index) => {
            const row = el('button', index < 3 ? `st-person st-place-${index + 1}` : 'st-person',
                el('span', 'st-rank', String(index + 1)), avatar(person),
                el('span', 'st-who', el('b', '', person.name),
                    el('span', 'st-note', person.directions.join(', ') || 'Без направления')),
                el('span', 'st-score', el('b', '', number(person.points)), el('span', 'st-note', `отчётов: ${person.reports}`)));
            row.type = 'button';
            row.addEventListener('click', () => openVolunteer(person.id));
            return el('li', '', row);
        }));
    }

    async function load() {
        const request = requested += 1;
        root.classList.add('st-loading');
        let content;
        try {
            const data = await get(`overview/?${new URLSearchParams(filter)}`);
            const { totals } = data;
            const share = totals.volunteers ? Math.round(totals.active * 100 / totals.volunteers) : 0;
            content = [
                filters(data.all_directions),
                el('div', 'st-tiles',
                    tile('Волонтёров', number(totals.volunteers)),
                    tile('С отчётами', number(totals.active), `${share}% ${filter.direction ? 'направления' : 'клуба'}`),
                    tile('Баллов', number(totals.points)),
                    tile('Отчётов', number(totals.reports)),
                    tile('Посещаемость', totals.attendance === null ? '—' : `${totals.attendance}%`,
                        totals.attendance === null ? 'отметок пока нет' : 'без уважительных')),
                el('div', 'st-grid',
                    el('section', 'st-card', el('h3', '', 'Топ волонтёров'),
                        data.top.length ? topList(data.top) : el('p', 'st-empty', 'За этот период баллов ещё нет.')),
                    el('div', '',
                        el('section', 'st-card', el('h3', '', 'Баллы за 12 месяцев'), monthChart(data.months)),
                        el('section', 'st-card', el('h3', '', 'Направления'),
                            data.directions.length ? directionTable(data.directions) : el('p', 'st-empty', 'Направлений с волонтёрами пока нет.'),
                            el('p', 'st-note', 'Баллы того, кто состоит в двух направлениях, видны в обоих.')))),
            ];
        } catch (err) {
            content = [problem(err)];
        }
        if (request !== requested) return; // пока грузилось, выбрали другой фильтр
        root.classList.remove('st-loading');
        root.replaceChildren(...content);
    }

    // ---------- карточка волонтёра ----------

    const dialog = el('dialog', 'st-dialog');
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });

    function closeButton() {
        const node = el('button', 'st-close', '×');
        node.type = 'button';
        node.setAttribute('aria-label', 'Закрыть');
        node.addEventListener('click', () => dialog.close());
        return node;
    }

    const chips = (title, items) => (items.length
        ? el('div', 'st-group', el('h4', '', title), el('div', 'st-chips', ...items.map((text) => el('span', '', text)))) : null);

    function card(person) {
        const visits = person.attendance;
        const places = [
            chips('Направления', person.directions),
            chips('Куратор направлений', person.curates),
            chips('Команды', person.commands),
            chips('Руководит командами', person.leads),
            chips('Мини-команды', person.mini_teams.map((team) => `${team.title}: ${team.role}`)),
        ].filter(Boolean);
        return [
            closeButton(),
            el('header', 'st-head', avatar(person, 'st-big'),
                el('div', '', el('h3', '', person.name), el('p', 'st-note', person.is_active ? person.role : `${person.role}, отключён`))),
            el('div', 'st-tiles',
                tile('Баллы', number(person.points), person.rank ? `${person.rank}-е место в клубе` : ''),
                tile('Отчётов', number(person.reports)),
                tile('Посещаемость', visits.percent === null ? '—' : `${visits.percent}%`,
                    visits.percent === null ? 'отметок пока нет' : `посещений: ${visits.came}, пропусков: ${visits.absent}`),
                tile('Серия, недель', number(person.streak)),
                tile('Жёлтые карточки', number(person.yellow_cards))),
            ...(places.length ? places : [el('p', 'st-empty', 'Пока не состоит в направлениях и командах.')]),
            el('div', 'st-group', el('h4', '', 'Баллы за 12 месяцев'), monthChart(person.months)),
            el('div', 'st-group', el('h4', '', 'Последние отчёты'), person.recent.length
                ? el('ul', 'st-reports', ...person.recent.map((item) => el('li', '',
                    el('span', '', el('b', '', item.title),
                        el('span', 'st-note', month(item.date, { day: 'numeric', month: 'long', year: 'numeric' })),
                        item.text ? el('span', 'st-text', item.text) : null),
                    el('b', item.points < 0 ? 'st-minus' : '', `${item.points > 0 ? '+' : ''}${number(item.points)}`))))
                : el('p', 'st-empty', 'Принятых отчётов пока нет.')),
        ];
    }

    async function openVolunteer(id) {
        dialog.replaceChildren(closeButton(), el('p', 'st-empty', 'Загрузка…'));
        if (!dialog.isConnected) document.body.append(dialog);
        if (!dialog.open) dialog.showModal();
        dialog.dataset.id = id;
        let content;
        try {
            content = card(await get(`volunteers/${id}/`));
        } catch (err) {
            content = [closeButton(), problem(err)];
        }
        if (dialog.dataset.id !== String(id)) return;
        dialog.replaceChildren(...content);
        dialog.scrollTop = 0;
    }

    document.head.append(el('style', '', `
        .st-loading { opacity: .5; transition: opacity .2s .15s; }
        [data-stats], .st-dialog { --st-blue: #3987e5; color: #fff; font-size: 14px; line-height: 1.4; }
        [data-stats] h3 { margin: 0 0 14px; font-size: 18px; font-weight: 800; }
        .st-note { display: block; margin: 0; font-size: 12px; font-weight: 400; color: #a3adbd; }
        .st-empty { margin: 0; padding: 20px 0; color: #a3adbd; }
        .st-filters { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
        .st-periods { display: flex; padding: 4px; border: 1px solid rgba(255,255,255,.12); border-radius: 14px; }
        .st-periods button { min-height: 40px; padding: 0 16px; border-radius: 10px; font-weight: 700; color: #a3adbd; }
        .st-periods [aria-pressed=true] { background: #2563eb; color: #fff; }
        .st-select { min-height: 48px; max-width: 100%; padding: 0 14px; border: 1px solid rgba(255,255,255,.12); border-radius: 14px; background: #0f172a; color: #fff; font-size: 16px; font-weight: 600; }
        .st-export { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; }
        .st-excel { min-height: 48px; padding: 0 18px; border-radius: 14px; background: #15803d; color: #fff; font-weight: 700; transition: background .2s; }
        .st-excel:hover { background: #166534; } .st-excel:disabled { opacity: .6; }
        @media (min-width: 1100px) { .st-export { margin-left: auto; flex-direction: row-reverse; } }
        .st-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 12px; margin-bottom: 16px; }
        .st-tile, .st-card { border: 1px solid rgba(255,255,255,.1); border-radius: 20px; background: rgba(15,23,42,.9); }
        .st-tile { padding: 14px 16px; } .st-card { margin-bottom: 16px; padding: 20px; }
        .st-label { display: block; font-size: 13px; color: #c3cad6; }
        .st-value { display: block; font-size: 28px; font-weight: 800; line-height: 1.2; }
        .st-grid { display: grid; gap: 0 16px; align-items: start; } .st-grid > * { min-width: 0; }
        @media (min-width: 1100px) { .st-grid { grid-template-columns: 1fr 1fr; } }
        .st-top, .st-reports { margin: 0; padding: 0; list-style: none; }
        .st-person { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px; border-radius: 14px; text-align: left; transition: background .2s; }
        .st-person:hover, .st-person:focus-visible { background: rgba(255,255,255,.07); }
        .st-rank { flex: none; width: 28px; height: 28px; border-radius: 50%; font-weight: 800; line-height: 28px; text-align: center; color: #a3adbd; }
        .st-place-1 .st-rank { background: #f5c542; color: #1c1503; } .st-place-2 .st-rank { background: #cbd5e1; color: #111827; } .st-place-3 .st-rank { background: #d08a4e; color: #1c0f03; }
        .st-avatar { flex: none; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%; object-fit: cover; background: #1e3a6e; font-weight: 700; }
        .st-big { width: 72px; height: 72px; font-size: 24px; }
        .st-who { flex: 1; min-width: 0; overflow-wrap: anywhere; } .st-who b { display: block; font-size: 15px; }
        .st-score { flex: none; text-align: right; } .st-score b { font-size: 18px; }
        .st-tip { margin: 0 0 8px; min-height: 20px; color: #c3cad6; }
        .st-chart { display: flex; gap: 2px; }
        .st-column { flex: 1; min-width: 0; } .st-plot { display: flex; align-items: flex-end; justify-content: center; height: 130px; border-bottom: 1px solid rgba(255,255,255,.2); }
        .st-bar { width: 70%; max-width: 24px; border-radius: 4px 4px 0 0; background: var(--st-blue); transform-origin: bottom; animation: st-grow .6s ease-out; }
        .st-column.st-on .st-bar { background: #86b6ef; }
        .st-axis { display: block; margin-top: 6px; font-size: 11px; color: #a3adbd; }
        @keyframes st-grow { from { transform: scaleY(0); } }
        .st-scroll { overflow-x: auto; margin-bottom: 8px; } .st-table { width: 100%; border-collapse: collapse; }
        .st-table th { padding: 0 8px 8px 0; font-size: 12px; font-weight: 600; text-align: left; color: #a3adbd; }
        .st-table td { padding: 10px 8px 10px 0; border-top: 1px solid rgba(255,255,255,.08); font-variant-numeric: tabular-nums; }
        .st-table td:first-child { min-width: 130px; }
        .st-track { display: block; height: 6px; margin-top: 6px; border-radius: 3px; background: rgba(255,255,255,.08); } .st-track i { display: block; height: 100%; border-radius: 3px; background: var(--st-blue); }
        .st-dialog { box-sizing: border-box; width: min(640px, calc(100vw - 24px)); max-height: calc(100dvh - 24px); margin: auto; padding: 24px; border: 1px solid rgba(255,255,255,.14); border-radius: 24px; background: #0b1324; overflow-y: auto; overscroll-behavior: contain; }
        .st-dialog::backdrop { background: rgba(0,0,0,.7); } .st-dialog[open] { animation: st-in .25s ease-out; }
        @keyframes st-in { from { opacity: 0; transform: translateY(24px); } }
        .st-close { position: sticky; top: 0; float: right; z-index: 1; width: 44px; height: 44px; margin: -8px -8px 0 0; border-radius: 50%; background: #1e293b; font-size: 26px; line-height: 1; }
        .st-head { display: flex; align-items: center; gap: 16px; margin-bottom: 20px; } .st-head > div { min-width: 0; overflow-wrap: anywhere; } .st-head h3 { margin: 0; font-size: 22px; font-weight: 800; line-height: 1.2; }
        .st-group { margin-top: 20px; } .st-group h4 { margin: 0 0 8px; font-size: 15px; font-weight: 800; }
        .st-chips { display: flex; flex-wrap: wrap; gap: 8px; } .st-chips span { padding: 6px 12px; border-radius: 12px; background: #1e3a6e; font-weight: 600; }
        .st-reports li { display: flex; justify-content: space-between; gap: 16px; padding: 10px 0; border-top: 1px solid rgba(255,255,255,.08); } .st-reports li > span { min-width: 0; overflow-wrap: anywhere; }
        .st-text { display: block; color: #c3cad6; white-space: pre-line; } .st-minus { color: #ff8a8a; }
        @media (prefers-reduced-motion: reduce) { .st-bar, .st-dialog[open] { animation: none; } }
    `));

    window.openVolunteer = openVolunteer;
    window.loadStats = load;
})();
