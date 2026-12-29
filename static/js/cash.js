/* Касса проектов: доходы, расходы, фото чеков, Excel.
 *
 * <div data-cash></div>        — президент: все проекты и записи
 * <div data-cash="own"></div>  — куратор: добавляет запись, выбирая проект, и видит только свои записи
 *
 * loadCash() загружает список при открытии вкладки.
 * Нужен auth.js. Стили sb-* берутся из sponsors.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const box = document.querySelector('[data-cash]');
    if (!box) return;

    const own = box.dataset.cash === 'own';
    const API = '/api/cash/';
    const KINDS = { income: 'Доход', expense: 'Расход' };
    const TITLES = { income: 'От кого', expense: 'На что' };
    let projects = [];
    let current = null; // id открытого проекта
    let entries = [];
    let search = '';

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }

    function button(label, kind, action) {
        const node = el('button', `sb-btn sb-${kind}`, label);
        node.type = 'button';
        if (action) node.addEventListener('click', () => action(node));
        return node;
    }

    const alertLine = () => {
        const node = el('p', 'sb-error');
        node.setAttribute('role', 'alert');
        return node;
    };
    const money = (value) => `${new Intl.NumberFormat('ru-RU', { minimumFractionDigits: value % 1 ? 2 : 0, maximumFractionDigits: 2 }).format(value)} сом`;
    const today = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Bishkek' }).format(new Date());
    const dateText = (value) => new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' })
        .format(new Date(`${value}T00:00:00Z`));

    async function send(path, options) {
        let res;
        try {
            res = await authFetch(API + path, options);
        } catch (err) {
            throw new Error('Нет связи. Проверьте интернет и попробуйте ещё раз.');
        }
        if (res.ok) return res;
        if (res.status === 413) throw new Error('Фото слишком большое. Выберите другое.');
        const data = await res.json().catch(() => ({}));
        throw new Error([Object.values(data)[0]].flat()[0] || `Ошибка ${res.status}`);
    }
    const get = async (path) => (await send(path)).json();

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

    function excelButton(label, project) {
        const error = alertLine();
        const node = button(label, 'plain', () => run(node, error, async () => {
            const res = await send(`excel/${project ? `?project=${project.id}` : ''}`);
            const link = el('a');
            link.href = URL.createObjectURL(await res.blob());
            link.download = `Касса ${project ? `${project.name.replace(/[\\/:*?"<>|]/g, ' ')} ` : ''}${today()}.xlsx`;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 60000);
        }));
        return el('div', '', node, error);
    }

    function sums(row) {
        const item = (label, value, className) => el('div', '', el('dt', '', label), el('dd', className, money(value)));
        return el('dl', 'cs-sums', item('Доходы', row.income, 'cs-income'), item('Расходы', row.expense, 'cs-expense'),
            item('Остаток', row.balance, Number(row.balance) < 0 ? 'cs-expense' : ''));
    }

    const receiptWarning = (row) => (row.no_receipt ? el('p', 'sb-warn', `Расходов без чека: ${row.no_receipt}`) : null);

    // ---------- все проекты ----------

    function projectCard(project) {
        const open = button(project.count ? 'Открыть кассу' : 'Начать кассу', project.count ? 'main' : 'plain',
            () => openProject(project.id));
        open.setAttribute('aria-label', `${open.textContent}: ${project.name}`);
        return el('article', 'sb-card',
            project.is_archived ? el('p', 'sb-kicker', 'В архиве') : null,
            el('h3', 'sb-title', project.name),
            project.count ? sums(project) : el('p', 'sb-muted', 'Записей пока нет.'),
            receiptWarning(project), el('div', 'sb-row cs-gap', open));
    }

    function renderProjects() {
        if (!projects.length) {
            box.replaceChildren(el('p', 'sb-card', 'Проектов пока нет. Они появятся здесь, когда куратор создаст мини-команду или проект добавят в админке.'));
            return;
        }
        const total = { income: 0, expense: 0, no_receipt: 0 };
        const kept = own ? projects.filter((p) => p.count) : projects;
        projects.forEach((p) => Object.keys(total).forEach((key) => { total[key] += Number(p[key]); }));
        total.balance = total.income - total.expense;

        const grid = el('div', 'cs-grid');
        const fill = () => {
            const found = kept.filter((p) => p.name.toLowerCase().includes(search.trim().toLowerCase()));
            // Сначала проекты, где касса уже ведётся
            found.sort((a, b) => Boolean(b.count) - Boolean(a.count));
            grid.replaceChildren(...(found.length ? found.map(projectCard) : [el('p', 'sb-muted', 'Такого проекта нет.')]));
        };
        const input = Object.assign(el('input', 'sb-input'), { type: 'search', placeholder: 'Поиск проекта', value: search });
        input.setAttribute('aria-label', 'Поиск проекта');
        input.addEventListener('input', () => { search = input.value; fill(); });
        fill();
        const summary = el('div', 'sb-card',
            el('div', 'cs-head', el('h2', 'sb-title', own ? 'Мои записи по всем проектам' : 'Все проекты вместе'), excelButton('Скачать Excel')),
            sums(total), receiptWarning(total));
        box.replaceChildren(...(own ? [entryForm()] : []),
            ...(kept.length ? [summary, el('div', 'sb-controls', input), grid]
                : [el('p', 'sb-muted', 'Вы ещё ничего не записывали. Ваши записи увидит президент.')]));
    }

    // ---------- один проект ----------

    // Выбор проекта: сначала те, что идут сейчас, потом архив
    function projectSelect() {
        const group = (label, items) => {
            const node = Object.assign(el('optgroup', '', ...items.map((p) => new Option(p.name, p.id))), { label });
            return items.length ? node : null;
        };
        const select = el('select', 'sb-input', new Option('Выберите проект', ''),
            group('Сейчас', projects.filter((p) => !p.is_archived)), group('В архиве', projects.filter((p) => p.is_archived)));
        select.required = true;
        return select;
    }

    function entryForm(entry, onCancel) {
        const project = current ? null : projectSelect();
        let kind = entry ? entry.kind : 'expense';
        const amount = Object.assign(el('input', 'sb-input'), {
            type: 'text', inputMode: 'decimal', required: true, placeholder: '0', value: entry ? String(Number(entry.amount)).replace('.', ',') : '',
        });
        const title = Object.assign(el('input', 'sb-input'), { type: 'text', required: true, maxLength: 200, value: entry ? entry.title : '' });
        const titleLabel = el('span', '', TITLES[kind]);
        const date = Object.assign(el('input', 'sb-input'), { type: 'date', required: true, max: today(), value: entry ? entry.date : today() });
        const photo = Object.assign(el('input', 'sb-input'), { type: 'file', accept: 'image/*,.heic,.heif' });
        const remove = Object.assign(el('input'), { type: 'checkbox' });
        const error = alertLine();
        const submit = el('button', 'sb-btn sb-main', entry ? 'Сохранить' : 'Записать');
        submit.type = 'submit';

        const kinds = el('div', 'sb-tabs');
        kinds.append(...Object.entries(KINDS).map(([key, label]) => {
            const node = button(label, 'tab', () => {
                kind = key;
                titleLabel.textContent = TITLES[kind];
                [...kinds.children].forEach((other) => other.setAttribute('aria-pressed', String(other === node)));
            });
            node.setAttribute('aria-pressed', String(key === kind));
            return node;
        }));

        const field = (label, input) => el('label', 'sb-field', typeof label === 'string' ? el('span', '', label) : label, input);
        const form = el('form', entry ? 'cs-edit' : 'sb-card',
            entry ? null : el('h3', 'sb-label', 'Новая запись'), kinds,
            project ? field('Проект', project) : null,
            el('div', 'sb-grid', field('Сумма, сом', amount), field(titleLabel, title), field('Дата', date),
                field(entry && entry.has_receipt ? 'Заменить фото чека' : 'Фото чека (не обязательно)', photo)),
            entry && entry.has_receipt ? el('label', 'cs-check', remove, el('span', '', 'Убрать фото чека')) : null,
            error, el('div', 'sb-row cs-gap', submit, onCancel ? button('Отмена', 'plain', onCancel) : null));

        form.addEventListener('submit', (event) => {
            event.preventDefault();
            run(submit, error, async () => {
                const value = amount.value.replace(/\s/g, '').replace(',', '.');
                if (!/^\d+(\.\d{1,2})?$/.test(value) || !Number(value)) throw new Error('Напишите сумму числом, например 1500 или 99,50.');
                const body = new FormData();
                Object.entries({ project: current || project.value, kind, amount: value, title: title.value, date: date.value })
                    .forEach(([key, item]) => body.append(key, item));
                if (photo.files[0]) body.append('receipt', photo.files[0]);
                if (remove.checked) body.append('remove_receipt', 'true');
                await send(entry ? `entries/${entry.id}/` : 'entries/', { method: entry ? 'PATCH' : 'POST', body });
                if (project) await openProject(Number(project.value)); // сразу видно новую запись
                else await refresh();
            });
        });
        return form;
    }

    async function showReceipt(entry) {
        const res = await send(`entries/${entry.id}/receipt/`);
        const image = Object.assign(el('img'), { src: URL.createObjectURL(await res.blob()), alt: `Чек: ${entry.title}` });
        const dialog = el('dialog', 'cs-dialog', image);
        dialog.append(button('Закрыть', 'main', () => dialog.close()));
        dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
        dialog.addEventListener('close', () => { URL.revokeObjectURL(image.src); dialog.remove(); });
        document.body.append(dialog);
        dialog.showModal();
    }

    function entryRow(entry) {
        const error = alertLine();
        const row = el('li', 'cs-entry');
        const receipt = button('Чек', 'plain', () => run(receipt, error, () => showReceipt(entry)));
        let sure = false;
        const remove = button('Удалить', 'danger', () => {
            if (!sure) { sure = true; remove.textContent = 'Точно удалить?'; return; }
            run(remove, error, async () => {
                await send(`entries/${entry.id}/`, { method: 'DELETE' });
                await refresh();
            });
        });
        const view = [
            el('div', 'cs-line',
                el('div', '', el('b', '', entry.title),
                    el('p', 'sb-muted', [dateText(entry.date), entry.author].filter(Boolean).join(' · '))),
                el('b', `cs-amount cs-${entry.kind}`, `${entry.kind === 'income' ? '+' : '−'} ${money(entry.amount)}`)),
            el('div', 'sb-row cs-gap',
                entry.has_receipt ? receipt : entry.kind === 'expense' ? el('span', 'sb-warn cs-none', 'Нет чека') : null,
                button('Изменить', 'plain', () => row.replaceChildren(entryForm(entry, () => row.replaceChildren(...view)))), remove),
            error];
        row.append(...view);
        return row;
    }

    // Текст для отчёта: доходы и расходы списком и итог
    function reportText(project) {
        const part = (kind, title, total) => {
            const own = entries.filter((entry) => entry.kind === kind).reverse();
            return own.length ? [`${title}: ${money(total)}`, ...own.map((entry) => `• ${entry.title}: ${money(entry.amount)}`), ''] : [];
        };
        return [`${project.name}: отчёт по деньгам`, '', ...part('income', 'Собрали', project.income),
            ...part('expense', 'Потратили', project.expense), `Остаток: ${money(project.balance)}`].join('\n');
    }

    function renderProject() {
        const project = projects.find((other) => other.id === current);
        if (!project) { current = null; renderProjects(); return; }
        const error = alertLine();
        const copy = button('Скопировать итог', 'plain', () => run(copy, error, async () => {
            try {
                await navigator.clipboard.writeText(reportText(project));
            } catch (err) {
                throw new Error('Не получилось скопировать. Скачайте Excel.');
            }
            copy.textContent = 'Скопировано';
            setTimeout(() => { copy.textContent = 'Скопировать итог'; }, 2000);
        }));
        box.replaceChildren(
            el('div', 'sb-bar', button('← Все проекты', 'plain', () => { current = null; renderProjects(); })),
            el('div', 'sb-card', el('h2', 'sb-title', project.name),
                own ? el('p', 'sb-muted', 'Здесь только Ваши записи. Общую кассу проекта видит президент.') : null, sums(project), receiptWarning(project),
                entries.length ? el('div', 'sb-row cs-gap cs-top', copy, excelButton('Скачать Excel', project)) : null, error),
            entryForm(),
            el('div', 'sb-card', el('h3', 'sb-label', own ? 'Мои записи' : 'Записи'),
                entries.length ? el('ul', 'cs-list', ...entries.map(entryRow)) : el('p', 'sb-muted', 'Записей пока нет.')));
    }

    async function refresh() {
        const id = current;
        const [freshProjects, freshEntries] = await Promise.all([get(''), id ? get(`entries/?project=${id}`) : []]);
        if (id !== current) return; // уже открыли другой проект
        projects = freshProjects;
        entries = freshEntries;
        if (current) renderProject(); else renderProjects();
    }

    async function open() {
        box.replaceChildren(el('p', 'sb-muted', 'Загружаем…'));
        try {
            await refresh();
        } catch (err) {
            const error = alertLine();
            error.textContent = err.message;
            box.replaceChildren(error, button('Попробовать ещё раз', 'plain', open));
        }
    }

    function openProject(id) {
        current = id;
        box.scrollIntoView({ block: 'start' });
        return open();
    }

    document.head.append(el('style', '', `
        .cs-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); gap: 16px; }
        .cs-grid .sb-card { display: flex; flex-direction: column; margin: 0; } .cs-grid .cs-gap { margin-top: auto; padding-top: 16px; }
        .cs-sums { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 10px 20px; margin: 14px 0 0; }
        .cs-grid .cs-sums { grid-template-columns: 1fr; gap: 6px; } .cs-grid .cs-sums div { display: flex; justify-content: space-between; gap: 12px; }
        .cs-sums dt { font-size: 14px; opacity: .75; } .cs-sums dd { margin: 0; font-size: 20px; font-weight: 800; font-variant-numeric: tabular-nums; } .cs-grid .cs-sums dd { font-size: 16px; }
        .cs-income { color: #4ade80; } .cs-expense { color: #f87171; }
        .cs-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
        .cs-gap { margin-top: 12px; } .cs-top { align-items: flex-start; }
        .cs-list { margin: 0; padding: 0; list-style: none; }
        .cs-entry { padding: 14px 0; border-top: 1px solid rgba(128,140,160,.25); } .cs-entry:first-child { border-top: 0; }
        .cs-line { display: flex; justify-content: space-between; gap: 16px; } .cs-line > div { min-width: 0; }
        .cs-amount { white-space: nowrap; font-size: 17px; font-variant-numeric: tabular-nums; }
        .cs-none { margin: 0; margin-right: 6px; font-size: 14px; }
        .cs-check { display: flex; align-items: center; gap: 12px; min-height: 44px; margin-top: 8px; cursor: pointer; } .cs-check input { width: 22px; height: 22px; accent-color: #2563EB; }
        .cs-dialog { max-width: min(94vw, 700px); max-height: 94dvh; margin: auto; padding: 16px; border: 0; border-radius: 20px; background: #0f172a; color: #fff; text-align: center; }
        .cs-dialog::backdrop { background: rgba(0,0,0,.75); }
        .cs-dialog img { display: block; max-width: 100%; max-height: calc(94dvh - 100px); margin: 0 auto 16px; border-radius: 10px; }
    `));

    window.loadCash = open;
})();
