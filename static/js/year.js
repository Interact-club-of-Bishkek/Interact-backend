/* Interact Wrapped, итоги года: истории на весь экран, как в соцсетях. Подключается через _year.html в декабре и январе.
 *
 * <button data-year-open hidden>…</button> — открывает итоги, показывается, когда скрипт загрузился.
 * <span data-year-label></span>            — подпись кнопки.
 * data-year-open="en" включает английский, после смены языка вызовите renderYear().
 * data-music у тега script — музыка. Её выключают кнопкой с нотой, выбор запоминается на устройстве.
 * Управление: нажатие справа и слева, стрелки, удержание — пауза, Esc — закрыть.
 * Нужен auth.js. Весь текст из базы вставляется через textContent.
 */
(() => {
    'use strict';

    const SLIDE_TIME = 7000;
    const MUSIC_KEY = 'yearMusic';
    const musicUrl = document.currentScript.dataset.music;
    const calm = matchMedia('(prefers-reduced-motion: reduce)');
    const lang = () => (document.querySelector('[data-year-open]')?.dataset.yearOpen === 'en' ? 'en' : 'ru');

    // Склонение: 1 отчёт, 2 отчёта, 5 отчётов
    function plural(n, one, few, many) {
        if (!Number.isInteger(n)) return few;
        const tens = n % 100;
        const units = n % 10;
        if (units === 1 && tens !== 11) return one;
        return units >= 2 && units <= 4 && (tens < 12 || tens > 14) ? few : many;
    }
    const en = (n, one, many) => (n === 1 ? one : many);

    const TEXTS = {
        ru: {
            button: 'Interact Wrapped', close: 'Закрыть', music: 'Музыка', next: 'Дальше', prev: 'Назад', loading: 'Собираем Ваш год…',
            failed: 'Не удалось загрузить итоги. Попробуйте ещё раз.',
            hello: (d) => `${d.name}, это Ваш ${d.year}`, helloText: 'Год добрых дел с Interact Club of Bishkek',
            points: 'Вы набрали', pointsUnit: (n) => plural(n, 'балл', 'балла', 'баллов'),
            best: (m) => `Самый яркий месяц: ${m}`,
            reports: 'За год Вы сделали', reportsUnit: (n) => plural(n, 'доброе дело', 'добрых дела', 'добрых дел'),
            favourite: 'Чаще всего', times: (n) => `${n} ${plural(n, 'раз', 'раза', 'раз')}`,
            visits: 'Вы были с нами', visitsUnit: (n) => plural(n, 'раз', 'раза', 'раз'), visitsText: 'на собраниях и встречах направлений',
            teams: 'Ваши люди', teamsText: 'Вместе получается больше',
            soulmate: 'Ваш соулмейт года', you: 'Вы', soulmateShared: 'Вас объединяет', soulmateSame: 'У Вас поровну баллов. Вот это совпадение!',
            soulmateClose: 'Самый похожий на Ваш год во всём клубе. Напишите друг другу!',
            persona: 'В этом году Вы',
            personas: {
                always: ['Талисман клуба', 'Когда Вы рядом, встреча точно удалась. А рядом Вы были почти всегда.'],
                engine: ['Супергерой без плаща', 'Добрых дел столько, что плащ только мешал бы.'],
                evergreen: ['Вечнозелёная ёлка', 'В форме круглый год: Вы помогали почти каждый месяц.'],
                master: ['Швейцарский нож', 'Какое задание ни дай, у Вас уже есть нужный инструмент.'],
                guru: ['Гуру своего дела', 'Нашли своё любимое занятие и довели его до блеска.'],
                sprinter: ['Комета', 'Один месяц, одна яркая вспышка, и её увидел весь клуб.'],
                heart: ['Тайный Санта', 'Делаете добро без лишнего шума. Но мы всё заметили.'],
            },
            top: 'Вы в числе самых активных', topUnit: (n) => `топ ${n}%`, topText: 'волонтёров клуба',
            club: 'А вместе мы', clubReports: (n) => plural(n, 'доброе дело', 'добрых дела', 'добрых дел'),
            clubPeople: (n) => plural(n, 'волонтёр', 'волонтёра', 'волонтёров'), clubProjects: (n) => plural(n, 'проект', 'проекта', 'проектов'),
            final: 'С Новым годом!', finalText: (d) => `Спасибо за Ваш ${d.year}. Впереди ещё больше добрых дел.`,
            newcomer: 'Ваша история только начинается. Первое доброе дело ждёт Вас в новом году.',
            share: 'Поделиться', again: 'Ещё раз', saved: 'Картинка сохранена', myYear: (y) => `Мой ${y}`, stats: ['баллов', 'добрых дел', 'встреч'],
        },
        en: {
            button: 'Interact Wrapped', close: 'Close', music: 'Music', next: 'Next', prev: 'Back', loading: 'Putting your year together…',
            failed: 'Could not load your year. Please try again.',
            hello: (d) => `${d.name}, this is your ${d.year}`, helloText: 'A year of good deeds with Interact Club of Bishkek',
            points: 'You earned', pointsUnit: (n) => en(n, 'point', 'points'), best: (m) => `Your brightest month: ${m}`,
            reports: 'This year you did', reportsUnit: (n) => en(n, 'good deed', 'good deeds'),
            favourite: 'Most often', times: (n) => en(n, 'once', `${n} times`),
            visits: 'You joined us', visitsUnit: (n) => en(n, 'time', 'times'), visitsText: 'at meetings of your directions',
            teams: 'Your people', teamsText: 'Together we do more',
            soulmate: 'Your soulmate of the year', you: 'You', soulmateShared: 'You have in common', soulmateSame: 'You have the same number of points. What a match!',
            soulmateClose: 'The year most like yours in the whole club. Say hi!',
            persona: 'This year you are',
            personas: {
                always: ['The club’s lucky charm', 'When you are around, the meeting goes well. And you almost always were.'],
                engine: ['A superhero without a cape', 'So many good deeds that a cape would only get in the way.'],
                evergreen: ['An evergreen tree', 'In great shape all year round: you helped almost every month.'],
                master: ['A Swiss army knife', 'Whatever the task, you already have the right tool.'],
                guru: ['A true guru', 'You found your favourite thing and polished it to a shine.'],
                sprinter: ['A comet', 'One month, one bright flash, and the whole club saw it.'],
                heart: ['A secret Santa', 'You do good without making noise. But we noticed.'],
            },
            top: 'You are among the most active', topUnit: (n) => `top ${n}%`, topText: 'of the club’s volunteers',
            club: 'And together we are', clubReports: (n) => en(n, 'good deed', 'good deeds'),
            clubPeople: (n) => en(n, 'volunteer', 'volunteers'), clubProjects: (n) => en(n, 'project', 'projects'),
            final: 'Happy New Year!', finalText: (d) => `Thank you for your ${d.year}. More good deeds are ahead.`,
            newcomer: 'Your story is just beginning. Your first good deed awaits you in the new year.',
            share: 'Share', again: 'Watch again', saved: 'Picture saved', myYear: (y) => `My ${y}`, stats: ['points', 'good deeds', 'meetings'],
        },
    };

    // Фон каждой истории: тёмный цвет снизу, яркий сверху и цвет плывущих пятен
    const COLORS = {
        hello: ['#0b2a6b', '#1d5fd1', '#f5c542'], points: ['#4a0d2b', '#b3204d', '#ff9d5c'],
        reports: ['#063f38', '#0b7a63', '#8ce06c'], visits: ['#2d1463', '#6236c9', '#ff7ac3'],
        teams: ['#5a2106', '#b8500f', '#ffd25c'], soulmate: ['#4d0838', '#c22a6e', '#ffb37a'], persona: ['#0a2f4f', '#0c6b94', '#5ef0d0'],
        top: ['#3d2a02', '#94690a', '#fff0a8'], club: ['#0b2a6b', '#1d4fae', '#6fd0ff'], final: ['#5a0814', '#b0162a', '#f5c542'],
    };

    function el(tag, className, ...children) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        node.append(...children.filter((child) => child !== null && child !== undefined));
        return node;
    }
    const format = (n) => new Intl.NumberFormat(lang() === 'en' ? 'en-GB' : 'ru-RU', { maximumFractionDigits: 1 }).format(n);
    const monthName = (iso, style = 'long') => new Intl.DateTimeFormat(lang() === 'en' ? 'en-GB' : 'ru-RU', { month: style })
        .format(new Date(`${iso}T00:00:00`));

    // Части истории появляются по очереди, order задаёт очередь
    const rise = (node, order) => { node.classList.add('yr-rise'); node.style.setProperty('--i', order); return node; };
    const line = (text, order, className = 'yr-line') => rise(el('p', className, text), order);

    function counter(value, order, className = 'yr-number') {
        const node = rise(el('p', className, format(value)), order);
        node.dataset.count = value;
        return node;
    }

    // Число набегает от нуля
    function runCounters(slide) {
        if (calm.matches) return;
        slide.querySelectorAll('[data-count]').forEach((node) => {
            const target = Number(node.dataset.count);
            const start = performance.now() + 350 + Number(node.style.getPropertyValue('--i')) * 180;
            const step = (now) => {
                if (!node.isConnected) return;
                const part = Math.min(1, Math.max(0, (now - start) / 1400));
                const eased = 1 - (1 - part) ** 4;
                node.textContent = format(part === 1 ? target : Math.floor(target * eased));
                if (part < 1) requestAnimationFrame(step);
            };
            node.textContent = format(0);
            requestAnimationFrame(step);
        });
    }

    // ---------- истории ----------

    function portrait(person) {
        if (!person.photo) return el('span', 'yr-photo yr-letter', (person.name[0] || '').toUpperCase());
        const photo = el('img', 'yr-photo');
        photo.src = person.photo;
        photo.alt = '';
        return photo;
    }

    // Два портрета съезжаются, между ними загорается сердце
    function soulmates(d, t) {
        const side = (person, name) => el('div', 'yr-side', portrait(person), el('b', '', name),
            el('span', '', `${format(person.points)} ${t.pointsUnit(person.points)}`));
        const heart = el('i', 'yr-heart', '♥\uFE0E');
        heart.setAttribute('aria-hidden', 'true');
        return el('div', 'yr-pair', side(d, t.you), heart, side(d.soulmate, d.soulmate.name));
    }

    function buildSlides(d) {
        const t = TEXTS[lang()];
        const slides = [];
        const add = (kind, ...children) => slides.push({ kind, children });

        add('hello', line(`Interact Wrapped ${d.year}`, 0, 'yr-brand'), rise(portrait(d), 0), line(t.hello(d), 1, 'yr-title'), line(t.helloText, 2));

        if (d.points > 0) {
            const max = Math.max(...d.months.map((m) => m.points), 1);
            const bars = el('div', 'yr-bars', ...d.months.map((m, i) => {
                const bar = el('i', m.month === d.best_month ? 'yr-best' : '');
                bar.style.height = `${Math.max(2, m.points * 100 / max)}%`;
                bar.style.setProperty('--n', i);
                return el('span', '', el('span', 'yr-bar', bar), monthName(m.month, 'short').slice(0, 1).toUpperCase());
            }));
            bars.setAttribute('aria-hidden', 'true');
            add('points', line(t.points, 0), counter(d.points, 1), line(t.pointsUnit(d.points), 2, 'yr-unit'), rise(bars, 3),
                d.best_month ? line(t.best(monthName(d.best_month)), 6) : null);
        }
        if (d.reports > 0) {
            add('reports', line(t.reports, 0), counter(d.reports, 1), line(t.reportsUnit(d.reports), 2, 'yr-unit'),
                rise(el('div', 'yr-box', el('span', '', t.favourite),
                    el('b', '', lang() === 'en' ? d.favourite.title_en : d.favourite.title), el('span', '', t.times(d.favourite.count))), 5));
        }
        if (d.visits > 0) {
            add('visits', line(t.visits, 0), counter(d.visits, 1), line(t.visitsUnit(d.visits), 2, 'yr-unit'), line(t.visitsText, 4));
        }
        if (d.teams.length) {
            add('teams', line(t.teams, 0, 'yr-title'),
                el('div', 'yr-chips', ...d.teams.slice(0, 8).map((name, i) => rise(el('span', '', name), i + 1))),
                line(t.teamsText, Math.min(d.teams.length, 8) + 2));
        }
        if (d.soulmate) {
            const { shared, points } = d.soulmate;
            add('soulmate', line(t.soulmate, 0, 'yr-title'), soulmates(d, t),
                shared.length ? line(t.soulmateShared, 6) : null,
                shared.length ? el('div', 'yr-chips', ...shared.slice(0, 4).map((name, i) => rise(el('span', '', name), i + 7))) : null,
                line(points === d.points ? t.soulmateSame : t.soulmateClose, 9));
        }
        if (d.persona) {
            const [title, text] = t.personas[d.persona];
            add('persona', line(t.persona, 0), line(title, 2, 'yr-title yr-pop'), line(text, 4));
        }
        if (d.top_percent) add('top', line(t.top, 0), line(t.topUnit(d.top_percent), 2, 'yr-number yr-pop'), line(t.topText, 3, 'yr-unit'));

        const club = [[d.club.reports, t.clubReports], [d.club.volunteers, t.clubPeople], [d.club.projects, t.clubProjects]]
            .filter(([value]) => value > 0);
        if (club.length) {
            add('club', line(t.club, 0, 'yr-title'), ...club.map(([value, unit], i) => rise(el('div', 'yr-row',
                Object.assign(counter(value, i + 1, 'yr-middle')), el('span', '', unit(value))), i + 1)));
        }

        const active = d.points > 0 || d.reports > 0 || d.visits > 0;
        const status = el('p', 'yr-status');
        status.setAttribute('role', 'status');
        const share = el('button', 'yr-action yr-main', t.share);
        const again = el('button', 'yr-action', t.again);
        share.type = again.type = 'button';
        share.addEventListener('click', () => sharePicture(d, share, status));
        again.addEventListener('click', () => show(0));
        add('final', line(t.final, 0, 'yr-title yr-pop'), line(active ? t.finalText(d) : t.newcomer, 2),
            rise(el('div', 'yr-actions', active ? share : null, again), 4), status);
        return slides;
    }

    // ---------- музыка ----------

    let music = null;
    let musicOn = localStorage.getItem(MUSIC_KEY) !== 'off';

    // Телефон разрешает звук только сразу после нажатия, поэтому вызываем до любых запросов к серверу
    function playMusic() {
        if (!musicOn || !musicUrl) return;
        if (!music) {
            music = new Audio(musicUrl);
            music.loop = true;
            music.volume = 0.6;
        }
        music.play().catch((err) => console.warn('Музыка:', err));
    }

    function musicButton() {
        const node = el('button', 'yr-music', '♪');
        node.type = 'button';
        node.setAttribute('aria-label', TEXTS[lang()].music);
        node.setAttribute('aria-pressed', String(musicOn));
        node.addEventListener('click', () => {
            musicOn = !musicOn;
            localStorage.setItem(MUSIC_KEY, musicOn ? 'on' : 'off');
            node.setAttribute('aria-pressed', String(musicOn));
            if (musicOn) playMusic(); else music?.pause();
        });
        return node;
    }

    // ---------- показ ----------

    const dialog = el('dialog', 'yr-dialog');
    let slides = [];
    let current = 0;
    let elapsed = 0;
    let last = 0;
    let frame = 0;
    let held = false;
    let stopSparks = () => {};

    function show(index) {
        if (index < 0 || index >= slides.length) return;
        current = index;
        elapsed = 0;
        const { kind, children } = slides[index];
        const [dark, bright, spot] = COLORS[kind];
        const slide = el('div', 'yr-slide', ...children);
        dialog.style.setProperty('--dark', dark);
        dialog.style.setProperty('--bright', bright);
        dialog.style.setProperty('--spot', spot);
        dialog.querySelector('.yr-slide').replaceWith(slide);
        dialog.querySelector('.yr-prev').hidden = index === 0;
        dialog.querySelector('.yr-next').hidden = index === slides.length - 1;
        runCounters(slide);
        stopSparks();
        stopSparks = kind === 'final' ? sparks(dialog.querySelector('canvas')) : () => {};
        drawProgress();
    }

    function drawProgress() {
        dialog.querySelectorAll('.yr-progress i').forEach((node, i) => {
            const part = i < current ? 1 : i > current ? 0 : current === slides.length - 1 || calm.matches ? 1 : elapsed / SLIDE_TIME;
            node.style.transform = `scaleX(${part})`;
        });
    }

    function tick(now) {
        frame = requestAnimationFrame(tick);
        const passed = Math.min(now - last, 100);
        last = now;
        // Последняя история ждёт решения человека. Без анимации листает только он сам
        if (held || calm.matches || current === slides.length - 1) return;
        elapsed += passed;
        if (elapsed >= SLIDE_TIME) show(current + 1);
        else drawProgress();
    }

    function stage() {
        const t = TEXTS[lang()];
        const control = (className, label, action) => {
            const node = el('button', className);
            node.type = 'button';
            node.setAttribute('aria-label', label);
            node.addEventListener('click', action);
            return node;
        };
        const close = control('yr-close', t.close, () => dialog.close());
        close.textContent = '×';
        const canvas = el('canvas', 'yr-sparks');
        canvas.setAttribute('aria-hidden', 'true');

        // Долгое удержание — пауза, а не переход
        let pressed = 0;
        const go = (step) => () => { if (performance.now() - pressed < 400 || !pressed) show(current + step); };
        const prev = control('yr-prev', t.prev, go(-1));
        const next = control('yr-next', t.next, go(1));
        [prev, next].forEach((node) => {
            node.addEventListener('pointerdown', () => { pressed = performance.now(); held = true; });
            node.addEventListener('contextmenu', (event) => event.preventDefault());
            node.addEventListener('keydown', () => { pressed = 0; });
        });

        const slide = el('div', 'yr-slide');
        dialog.setAttribute('aria-label', t.button);
        dialog.replaceChildren(el('div', 'yr-stage', el('i', 'yr-spot'), el('i', 'yr-spot yr-spot2'), canvas, slide, prev, next,
            el('div', 'yr-progress', ...slides.map(() => el('span', '', el('i', '')))), musicButton(), close));
    }

    async function open() {
        const t = TEXTS[lang()];
        const message = el('p', 'yr-message', t.loading);
        const close = el('button', 'yr-close', '×');
        close.type = 'button';
        close.setAttribute('aria-label', t.close);
        close.addEventListener('click', () => dialog.close());
        slides = [];
        dialog.replaceChildren(el('div', 'yr-stage', message, close));
        const [dark, bright, spot] = COLORS.hello;
        dialog.style.cssText = `--dark:${dark};--bright:${bright};--spot:${spot}`;
        if (!dialog.isConnected) document.body.append(dialog);
        dialog.showModal();
        if (music) music.currentTime = 0;
        playMusic();
        try {
            const res = await authFetch('/api/stats/my-year/');
            if (!res.ok) throw new Error(`Ошибка ${res.status}`);
            const data = await res.json();
            if (!dialog.open) return;
            slides = buildSlides(data);
            stage();
            held = false;
            show(0);
            last = performance.now();
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(tick);
        } catch (err) {
            console.warn('Итоги года:', err);
            message.textContent = t.failed;
            music?.pause();
        }
    }

    ['pointerup', 'pointercancel'].forEach((name) => addEventListener(name, () => { held = false; }));
    dialog.addEventListener('close', () => { cancelAnimationFrame(frame); stopSparks(); music?.pause(); });
    // Свернули приложение или заблокировали телефон — музыка молчит
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) music?.pause();
        else if (dialog.open && slides.length) playMusic();
    });
    dialog.addEventListener('keydown', (event) => {
        if (!slides.length) return;
        if (event.key === 'ArrowRight') show(current + 1);
        if (event.key === 'ArrowLeft') show(current - 1);
    });

    // ---------- салют на последней истории ----------

    function sparks(canvas) {
        if (calm.matches) return () => {};
        const ctx = canvas.getContext('2d');
        const ratio = Math.min(devicePixelRatio || 1, 2);
        const width = canvas.clientWidth;
        const height = canvas.clientHeight;
        canvas.width = width * ratio;
        canvas.height = height * ratio;
        ctx.scale(ratio, ratio);
        const colors = ['#f5c542', '#fff', '#ff8a5c', '#8fd3ff', '#9be27a'];
        let parts = [];
        let id = 0;
        let before = performance.now();
        let wait = 0;
        const burst = () => {
            const x = width * (0.15 + Math.random() * 0.7);
            const y = height * (0.12 + Math.random() * 0.3);
            const color = colors[Math.floor(Math.random() * colors.length)];
            for (let i = 0; i < 46; i += 1) {
                const angle = Math.PI * 2 * i / 46;
                const speed = 60 + Math.random() * 130;
                parts.push({ x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed, life: 1, color });
            }
        };
        const step = (now) => {
            id = requestAnimationFrame(step);
            const dt = Math.min(now - before, 50) / 1000;
            before = now;
            wait -= dt;
            if (wait <= 0) { burst(); wait = 0.7 + Math.random() * 0.6; }
            ctx.clearRect(0, 0, width, height);
            parts = parts.filter((p) => p.life > 0);
            parts.forEach((p) => {
                p.life -= dt / 1.6;
                p.vx *= 1 - 1.2 * dt;
                p.vy = p.vy * (1 - 1.2 * dt) + 70 * dt;
                p.x += p.vx * dt;
                p.y += p.vy * dt;
                ctx.globalAlpha = Math.max(0, p.life);
                ctx.fillStyle = p.color;
                ctx.beginPath();
                ctx.arc(p.x, p.y, 2.4, 0, Math.PI * 2);
                ctx.fill();
            });
        };
        id = requestAnimationFrame(step);
        return () => { cancelAnimationFrame(id); ctx.clearRect(0, 0, width, height); };
    }

    // ---------- картинка для сторис ----------

    function picture(d) {
        const t = TEXTS[lang()];
        const canvas = el('canvas', '');
        canvas.width = 1080;
        canvas.height = 1920;
        const ctx = canvas.getContext('2d');
        const [dark, bright, spot] = COLORS.final;
        const back = ctx.createLinearGradient(0, 0, 0, 1920);
        back.addColorStop(0, bright);
        back.addColorStop(1, dark);
        ctx.fillStyle = back;
        ctx.fillRect(0, 0, 1080, 1920);
        const glow = ctx.createRadialGradient(900, 260, 0, 900, 260, 720);
        glow.addColorStop(0, `${spot}99`);
        glow.addColorStop(1, `${spot}00`);
        ctx.fillStyle = glow;
        ctx.fillRect(0, 0, 1080, 1920);
        ctx.fillStyle = '#fff';
        for (let i = 0; i < 90; i += 1) {
            ctx.globalAlpha = 0.2 + Math.random() * 0.5;
            ctx.beginPath();
            ctx.arc(Math.random() * 1080, Math.random() * 1920, 2 + Math.random() * 6, 0, Math.PI * 2);
            ctx.fill();
        }
        ctx.globalAlpha = 1;

        // Длинный текст уменьшаем, чтобы поместился в строку
        const write = (text, y, size, weight = 800, color = '#fff') => {
            let px = size;
            do { ctx.font = `${weight} ${px}px Inter, system-ui, sans-serif`; px -= 4; } while (ctx.measureText(text).width > 900 && px > 28);
            ctx.fillStyle = color;
            ctx.fillText(text, 90, y);
        };
        write('Interact Wrapped', 190, 64, 800);
        write(t.myYear(d.year), 400, 170, 900);
        write(d.name, 500, 64, 700, '#ffe9a8');
        [d.points, d.reports, d.visits].map((value, i) => [value, t.stats[i]]).filter(([value]) => value > 0)
            .forEach(([value, label], i) => {
                write(format(value), 800 + i * 260, 150, 900);
                write(label, 865 + i * 260, 50, 600, '#ffe9a8');
            });
        if (d.persona) write(t.personas[d.persona][0], 1640, 84, 900);
        write(t.final, 1760, 54, 700, '#ffe9a8');
        return new Promise((resolve) => { canvas.toBlob(resolve, 'image/png'); });
    }

    async function sharePicture(d, button, status) {
        button.disabled = true;
        status.textContent = '';
        try {
            const file = new File([await picture(d)], `interact-${d.year}.png`, { type: 'image/png' });
            if (navigator.canShare?.({ files: [file] })) {
                await navigator.share({ files: [file] });
            } else {
                const link = el('a', '');
                link.href = URL.createObjectURL(file);
                link.download = file.name;
                link.click();
                setTimeout(() => URL.revokeObjectURL(link.href), 10000);
                status.textContent = TEXTS[lang()].saved;
            }
        } catch (err) {
            if (err.name !== 'AbortError') console.warn('Итоги года:', err); // AbortError: человек передумал делиться
        }
        button.disabled = false;
    }

    document.head.append(el('style', '', `
        .yr-dialog { width: 100vw; height: 100dvh; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; background: #05070d; color: #fff; overflow: hidden; }
        .yr-stage { position: relative; height: 100%; max-width: 520px; margin: 0 auto; overflow: hidden; background: linear-gradient(180deg, var(--bright), var(--dark)); user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
        @media (min-width: 560px) and (min-height: 700px) { .yr-stage { top: 3vh; height: 94vh; border-radius: 28px; } }
        .yr-spot { position: absolute; left: -30%; top: -12%; width: 100%; aspect-ratio: 1; border-radius: 50%; background: radial-gradient(circle, var(--spot), transparent 65%); opacity: .55; animation: yr-float 11s ease-in-out infinite alternate; }
        .yr-spot2 { left: 45%; top: 62%; opacity: .35; animation-duration: 14s; animation-direction: alternate-reverse; }
        @keyframes yr-float { to { transform: translate(35%, 22%) scale(1.25); } }
        .yr-sparks { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
        .yr-slide { position: absolute; inset: 0; box-sizing: border-box; display: flex; flex-direction: column; justify-content: center; padding: 80px 32px; overflow-wrap: anywhere; }
        .yr-slide p { margin: 0; }
        .yr-line { font-size: 21px; font-weight: 600; line-height: 1.4; margin-top: 14px !important; }
        .yr-title { font-size: clamp(36px, 11vw, 54px); font-weight: 900; line-height: 1.08; margin: 8px 0 !important; }
        .yr-number { font-size: clamp(80px, 27vw, 140px); font-weight: 900; line-height: 1.05; letter-spacing: -.03em; font-variant-numeric: tabular-nums; }
        .yr-unit { font-size: 30px; font-weight: 800; line-height: 1.2; }
        .yr-photo { width: 128px; height: 128px; margin-bottom: 24px; border: 4px solid #fff; border-radius: 50%; object-fit: cover; }
        .yr-letter { display: grid; place-items: center; background: rgba(255,255,255,.18); font-size: 56px; font-weight: 900; }
        .yr-brand { align-self: flex-start; margin-bottom: 28px !important; padding: 8px 16px; border-radius: 999px; background: #fff; color: #0b2a6b; font-size: 16px; font-weight: 900; }
        .yr-pair { position: relative; display: flex; justify-content: center; gap: 28px; margin: 28px 0 8px; text-align: center; }
        .yr-side { flex: 1; min-width: 0; animation: yr-left 1s cubic-bezier(.2,.9,.3,1.1) both .4s; } .yr-side:last-child { animation-name: yr-right; }
        @keyframes yr-left { from { opacity: 0; transform: translateX(-70%) rotate(-12deg); } } @keyframes yr-right { from { opacity: 0; transform: translateX(70%) rotate(12deg); } }
        .yr-side .yr-photo { margin: 0 auto 12px; } .yr-side b { display: block; font-size: 20px; font-weight: 900; line-height: 1.2; } .yr-side > span:last-child { display: block; margin-top: 4px; font-size: 16px; font-weight: 700; }
        .yr-heart { position: absolute; z-index: 1; left: 50%; top: 36px; width: 60px; height: 60px; margin-left: -30px; display: grid; place-items: center; border-radius: 50%; background: #fff; color: #c22a6e; font-size: 34px; font-style: normal; line-height: 1; animation: yr-pop .6s cubic-bezier(.2,1.5,.4,1) both 1.2s, yr-beat 1.2s ease-in-out infinite 1.9s; }
        @keyframes yr-beat { 0%, 40%, 100% { transform: scale(1); } 20% { transform: scale(1.18); } }
        .yr-bars { display: flex; gap: 6px; margin-top: 32px; } .yr-bars > span { flex: 1; font-size: 13px; font-weight: 700; text-align: center; }
        .yr-bar { display: flex; align-items: flex-end; height: 130px; margin-bottom: 6px; }
        .yr-bar i { width: 100%; border-radius: 6px 6px 2px 2px; background: rgba(255,255,255,.45); transform-origin: bottom; animation: yr-grow .7s cubic-bezier(.2,.9,.3,1.2) both; animation-delay: calc(.8s + var(--n) * .07s); }
        .yr-bar .yr-best { background: #ffe07a; }
        @keyframes yr-grow { from { transform: scaleY(0); } }
        .yr-box { margin-top: 32px; padding: 18px 20px; border-radius: 20px; background: rgba(0,0,0,.25); font-size: 16px; } .yr-box b { display: block; margin: 4px 0; font-size: 24px; font-weight: 800; line-height: 1.2; } .yr-box span { display: block; }
        .yr-chips { display: flex; flex-wrap: wrap; gap: 10px; margin: 16px 0; } .yr-chips span { padding: 12px 20px; border-radius: 18px; background: rgba(0,0,0,.28); font-size: 21px; font-weight: 800; }
        .yr-row { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 14px; margin-top: 10px; font-size: 24px; font-weight: 700; } .yr-middle { font-size: 66px; font-weight: 900; line-height: 1.1; font-variant-numeric: tabular-nums; }
        .yr-rise { animation: yr-rise .7s cubic-bezier(.2,.8,.2,1) both; animation-delay: calc(.15s + var(--i) * .18s); }
        @keyframes yr-rise { from { opacity: 0; transform: translateY(36px); } }
        .yr-pop { animation-name: yr-pop; animation-timing-function: cubic-bezier(.2,1.5,.4,1); }
        @keyframes yr-pop { from { opacity: 0; transform: scale(.4) rotate(-5deg); } }
        .yr-prev, .yr-next { position: absolute; top: 70px; bottom: 0; background: none; border: 0; -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
        .yr-prev { left: 0; width: 32%; } .yr-next { right: 0; width: 68%; }
        .yr-prev[hidden], .yr-next[hidden] { display: none; }
        .yr-prev:focus-visible, .yr-next:focus-visible { outline: 3px solid #fff; outline-offset: -6px; border-radius: 20px; }
        .yr-progress { position: absolute; top: calc(12px + env(safe-area-inset-top)); left: 14px; right: 14px; display: flex; gap: 4px; pointer-events: none; }
        .yr-progress span { flex: 1; height: 4px; border-radius: 2px; background: rgba(255,255,255,.3); overflow: hidden; } .yr-progress i { display: block; height: 100%; background: #fff; transform: scaleX(0); transform-origin: left; }
        .yr-music { position: absolute; right: 62px; font-size: 22px; } .yr-music[aria-pressed=false] { color: rgba(255,255,255,.6); }
        .yr-music[aria-pressed=false]::after { content: ''; position: absolute; left: 9px; right: 9px; top: 21px; height: 2px; border-radius: 1px; background: #fff; transform: rotate(-45deg); }
        .yr-close { right: 10px; font-size: 28px; }
        .yr-close, .yr-music { position: absolute; top: calc(24px + env(safe-area-inset-top)); width: 44px; height: 44px; border: 0; border-radius: 50%; background: rgba(0,0,0,.25); color: #fff; line-height: 1; cursor: pointer; }
        .yr-actions { position: relative; z-index: 2; display: flex; flex-wrap: wrap; gap: 12px; margin-top: 32px; }
        .yr-action { flex: 1; min-height: 52px; padding: 0 20px; border: 2px solid #fff; border-radius: 18px; background: rgba(0,0,0,.15); color: #fff; font: inherit; font-size: 17px; font-weight: 800; cursor: pointer; } .yr-main { background: #fff; color: #8a0f20; }
        .yr-status { min-height: 24px; margin-top: 12px !important; } .yr-message { position: absolute; inset: 0; display: grid; place-items: center; margin: 0; padding: 32px; font-size: 20px; font-weight: 700; text-align: center; }
        [data-year-open][hidden] { display: none; }
        .yr-banner { position: relative; display: flex; align-items: center; justify-content: space-between; gap: 16px; width: 100%; margin: 0 0 24px; padding: 20px 22px; border: 0; border-radius: 24px; background: linear-gradient(110deg, #b0162a, #6236c9 55%, #1d5fd1); color: #fff; font-size: 20px; font-weight: 900; text-align: left; overflow: hidden; cursor: pointer; }
        .yr-banner::before { content: ''; position: absolute; inset: 0; background: linear-gradient(110deg, transparent 35%, rgba(255,255,255,.35) 50%, transparent 65%); animation: yr-shine 4s ease-in-out infinite; }
        @keyframes yr-shine { 0%, 55% { transform: translateX(-100%); } 100% { transform: translateX(100%); } }
        @media (prefers-reduced-motion: reduce) { .yr-dialog *, .yr-banner::before { animation: none !important; } }
    `));

    function render() {
        document.querySelectorAll('[data-year-label]').forEach((node) => { node.textContent = TEXTS[lang()].button; });
        document.querySelectorAll('[data-year-open]').forEach((node) => { node.hidden = false; });
    }
    document.addEventListener('click', (event) => { if (event.target.closest('[data-year-open]')) open(); });
    window.renderYear = render;
    if (localStorage.getItem('access')) render();
})();
