/* Фото клуба: одна общая галерея.
 *
 * <div data-photos></div>                 — волонтёр и куратор: отправить фото, увидеть свои и их статус
 * <div data-photos="manage"></div>        — президент: одобрить или отклонить присланное, убрать лишнее с сайта
 * <span data-photos-count hidden></span>  — сколько фото ждёт одобрения
 *
 * loadPhotos() обновляет раздел при открытии вкладки.
 * Нужен auth.js. Стили sb-* берутся из sponsors.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const box = document.querySelector('[data-photos]');
    if (!box) return;

    const manage = box.dataset.photos === 'manage';
    const API = '/api/photos/';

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

    const live = (className, role) => {
        const node = el('p', className);
        node.setAttribute('role', role);
        return node;
    };
    const dateText = (value) => new Intl.DateTimeFormat('ru-RU', { timeZone: 'Asia/Bishkek', day: 'numeric', month: 'long' }).format(new Date(value));

    async function send(path, options) {
        let res;
        try {
            res = await authFetch(API + path, options);
        } catch (err) {
            throw new Error('Нет связи. Проверьте интернет и попробуйте ещё раз.');
        }
        if (res.status === 413) throw new Error('Фото слишком большое. Выберите другое.');
        const data = res.status === 204 ? null : await res.json().catch(() => ({}));
        if (!res.ok) throw new Error([Object.values(data)[0]].flat()[0] || `Ошибка ${res.status}`);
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

    // Удаление с подтверждением: первое нажатие спрашивает, второе удаляет
    function sureButton(label, error, action) {
        let sure = false;
        return button(label, 'danger', (node) => {
            if (!sure) { sure = true; node.textContent = 'Точно?'; return; }
            run(node, error, action);
        });
    }

    function showPhoto(photo) {
        const picture = Object.assign(el('img'), { src: photo.url, alt: 'Фото клуба' });
        const dialog = el('dialog', 'sb-viewer', picture, button('Закрыть', 'main'));
        dialog.setAttribute('aria-label', picture.alt);
        dialog.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => dialog.remove());
        document.body.append(dialog);
        dialog.showModal();
    }

    function tile(photo, caption, ...actions) {
        const picture = Object.assign(el('img'), { src: photo.thumb, alt: '', loading: 'lazy' });
        const open = button(picture, 'cover', () => showPhoto(photo));
        open.classList.add('ph-photo');
        open.setAttribute('aria-label', `Открыть фото, ${dateText(photo.created_at)}`);
        return el('li', 'ph-tile', open, ...caption, el('div', 'ph-actions', ...actions));
    }

    const removePhoto = (photo, error) => sureButton('Удалить', error, async () => {
        await send(`${photo.id}/`, { method: 'DELETE' });
        await load();
    });

    // ---------- отправка ----------

    const uploads = live('sb-muted', 'status');
    const uploadError = live('sb-error', 'alert');

    function uploadForm() {
        const files = Object.assign(el('input', 'sb-input'), { type: 'file', accept: 'image/*,.heic,.heif', multiple: true, required: true });
        const submit = el('button', 'sb-btn sb-main', manage ? 'Добавить на сайт' : 'Отправить на одобрение');
        submit.type = 'submit';
        const form = el('form', 'sb-card',
            el('h3', 'sb-title', manage ? 'Добавить фото' : 'Отправить фото'),
            el('p', 'sb-muted', manage ? 'Ваши фото сразу появятся на сайте.'
                : 'Президент посмотрит фото. Одобренные увидят все: на странице «Фото» и на главной.'),
            el('label', 'sb-field', el('span', '', 'Фото, можно сразу несколько'), files),
            uploads, uploadError, el('div', 'sb-row ph-gap', submit));

        form.addEventListener('submit', (event) => {
            event.preventDefault();
            const chosen = [...files.files];
            uploads.textContent = '';
            run(submit, uploadError, async () => {
                const failed = [];
                // По одному: на слабой связи не потеряются те, что уже дошли
                for (const [index, file] of chosen.entries()) {
                    uploads.textContent = `Отправляем ${index + 1} из ${chosen.length}…`;
                    const body = new FormData();
                    body.append('image', file);
                    try {
                        await send('', { method: 'POST', body });
                    } catch (err) {
                        failed.push(`${file.name}: ${err.message}`);
                    }
                }
                const done = chosen.length - failed.length;
                uploads.textContent = done ? `Отправлено фото: ${done}.${manage ? '' : ' Когда президент их посмотрит, придёт уведомление.'}` : '';
                files.value = '';
                uploadError.textContent = failed.join('\n');
                if (done) await loadLists();
            });
        });
        return form;
    }

    // ---------- списки ----------

    const lists = el('div', '');

    function ownList(photos) {
        const error = live('sb-error', 'alert');
        return el('div', 'sb-card', el('h3', 'sb-title', 'Мои фото'), error,
            photos.length ? el('ul', 'ph-grid', ...photos.map((photo) => tile(photo, [
                el('span', `sb-pill ${photo.approved ? 'sb-agreed' : 'sb-review'}`, photo.approved ? 'На сайте' : 'На проверке'),
            ], removePhoto(photo, error)))) : el('p', 'sb-muted', 'Вы ещё не отправляли фото.'));
    }

    async function review(photos, approve) {
        await send('review/', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ids: photos.map((photo) => photo.id), approve }),
        });
        await loadLists();
    }

    function pendingCard(photos) {
        if (!photos.length) return el('p', 'sb-card', 'Новых фото на одобрение нет.');
        const error = live('sb-error', 'alert');
        const all = button(`Одобрить все (${photos.length})`, 'main', (node) => run(node, error, () => review(photos, true)));
        return el('div', 'sb-card',
            el('div', 'sb-head', el('div', '', el('h3', 'sb-title', 'Ждут одобрения')), photos.length > 1 ? all : null), error,
            el('ul', 'ph-grid', ...photos.map((photo) => tile(photo,
                [el('span', 'sb-muted', [photo.author, dateText(photo.created_at)].filter(Boolean).join(' · '))],
                button('Одобрить', 'main', (node) => run(node, error, () => review([photo], true))),
                sureButton('Отклонить', error, () => review([photo], false))))));
    }

    function galleryCard(photos) {
        const error = live('sb-error', 'alert');
        return el('div', 'sb-card', el('h3', 'sb-title', 'Сейчас на сайте'), error,
            photos.length ? el('ul', 'ph-grid', ...photos.map((photo) => tile(photo,
                [el('span', 'sb-muted', photo.author)], removePhoto(photo, error)))) : el('p', 'sb-muted', 'Одобренных фото пока нет.'));
    }

    function showCount(count) {
        document.querySelectorAll('[data-photos-count]').forEach((node) => {
            node.textContent = count;
            node.hidden = !count;
        });
    }

    async function loadLists() {
        if (!manage) {
            lists.replaceChildren(ownList(await send('')));
            return;
        }
        const [pending, approved] = await Promise.all([send('?pending=1'), send('?approved=1')]);
        showCount(pending.length);
        lists.replaceChildren(pendingCard(pending), galleryCard(approved));
    }

    async function load() {
        try {
            await loadLists();
            // Форму не пересоздаём, иначе пропали бы выбранные фото
            if (!lists.isConnected) box.replaceChildren(...(manage ? [lists, uploadForm()] : [uploadForm(), lists]));
        } catch (err) {
            const error = live('sb-error', 'alert');
            error.textContent = err.message;
            if (lists.isConnected) { lists.prepend(error); return; }
            box.replaceChildren(error, button('Попробовать ещё раз', 'plain', load));
        }
    }

    document.head.append(el('style', '', `
        [data-photos-count] { display: inline-block; box-sizing: border-box; min-width: 22px; padding: 0 6px; border-radius: 11px; background: #dc2626; color: #fff; font: 700 12px/22px system-ui,-apple-system,sans-serif; text-align: center; }
        [data-photos-count][hidden] { display: none; }
        .ph-gap { margin-top: 12px; }
        .ph-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 150px), 1fr)); gap: 16px 12px; margin: 16px 0 0; padding: 0; list-style: none; }
        .ph-tile { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; min-width: 0; font-size: 14px; }
        .ph-photo { width: 100%; aspect-ratio: 1; } .ph-photo img { width: 100%; height: 100%; object-fit: cover; }
        .ph-tile .sb-muted { margin: 0; }
        .ph-actions { display: flex; flex-wrap: wrap; gap: 6px; width: 100%; margin-top: auto; } .ph-actions .sb-btn { flex: 1 1 auto; min-height: 44px; padding: 8px 10px; }
        [data-photos] .sb-error { white-space: pre-line; }
    `));

    window.loadPhotos = load;
    if (manage && localStorage.getItem('access')) send('?pending=1').then((photos) => showCount(photos.length)).catch(() => {});
})();
