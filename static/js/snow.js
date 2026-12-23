/* Новогодний режим: падающий снег. Подключается через _newyear.html только в декабре и январе.
 *
 * Снег не мешает нажимать кнопки и останавливается, когда вкладка не видна.
 * Выключатель — круглая кнопка внизу слева. Если на странице есть своя кнопка
 * <button data-snow-toggle hidden>, используется она ("en" в атрибуте включает английскую подпись,
 * после смены языка вызовите renderSnow()). Выбор запоминается на устройстве.
 */
(() => {
    'use strict';

    const KEY = 'snow';
    const FRAME = 1000 / 40; // чаще для снега не нужно, а телефон меньше греется
    let saved = null;
    try { saved = localStorage.getItem(KEY); } catch (err) { /* хранилище запрещено: работаем без памяти */ }
    // Кому система велит убрать анимацию, тому снег включается только кнопкой
    let on = saved ? saved === 'on' : !matchMedia('(prefers-reduced-motion: reduce)').matches;

    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-hidden', 'true');
    canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;z-index:90;pointer-events:none';
    const ctx = canvas.getContext('2d');
    let width = 0;
    let height = 0;
    let flakes = [];
    let frame = 0;
    let last = 0;

    // Снежинки рисуем один раз, дальше только копируем. Голубая тень видна и на светлом фоне.
    function sprite(draw) {
        const image = document.createElement('canvas');
        image.width = image.height = 64;
        const c = image.getContext('2d');
        c.translate(32, 32);
        c.shadowColor = 'rgba(70,120,190,.8)';
        c.shadowBlur = 6;
        c.fillStyle = c.strokeStyle = '#fff';
        draw(c);
        return image;
    }
    const dot = sprite((c) => { c.arc(0, 0, 20, 0, Math.PI * 2); c.fill(); });
    const star = sprite((c) => {
        c.lineWidth = 4;
        c.lineCap = 'round';
        for (let i = 0; i < 6; i += 1) {
            c.beginPath();
            c.moveTo(0, 0); c.lineTo(0, -25);
            c.moveTo(-7, -21); c.lineTo(0, -14); c.lineTo(7, -21);
            c.stroke();
            c.rotate(Math.PI / 3);
        }
    });

    function flake(anywhere) {
        const depth = Math.random(); // 0 — далеко: мелкая, медленная, бледная
        const isStar = depth > 0.7;
        return {
            image: isStar ? star : dot,
            size: isStar ? 14 + depth * 10 : 5 + depth * 8,
            x: Math.random() * width,
            y: anywhere ? Math.random() * height : -30,
            speed: 25 + depth * 45,
            sway: 8 + Math.random() * 18,
            phase: Math.random() * Math.PI * 2,
            alpha: 0.35 + depth * 0.5,
        };
    }

    function resize() {
        if (innerWidth === width && innerHeight === height) return;
        // На телефоне при прокрутке прячется адресная строка: снег при этом не пересоздаём
        const sameWidth = innerWidth === width;
        width = innerWidth;
        height = innerHeight;
        const ratio = Math.min(devicePixelRatio || 1, 2);
        canvas.width = width * ratio;
        canvas.height = height * ratio;
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        if (sameWidth) return;
        const count = Math.round(Math.min(90, Math.max(30, width * height / 11000)));
        flakes = Array.from({ length: count }, () => flake(true));
    }

    function tick(now) {
        frame = requestAnimationFrame(tick);
        const passed = now - last;
        if (passed < FRAME) return;
        last = now;
        const step = Math.min(passed, 100) / 1000;
        ctx.clearRect(0, 0, width, height);
        flakes.forEach((item, i) => {
            item.y += item.speed * step;
            item.phase += step;
            if (item.y > height + 30) { item = flakes[i] = flake(false); }
            ctx.globalAlpha = item.alpha;
            const x = item.x + Math.sin(item.phase) * item.sway;
            ctx.drawImage(item.image, x - item.size / 2, item.y - item.size / 2, item.size, item.size);
        });
    }

    function update() {
        cancelAnimationFrame(frame);
        if (on) {
            if (!canvas.isConnected) document.body.append(canvas);
            resize();
            last = performance.now();
            if (!document.hidden) frame = requestAnimationFrame(tick);
        } else {
            canvas.remove();
        }
        render();
    }

    let button = document.querySelector('[data-snow-toggle]');
    const floating = !button;
    if (floating) {
        button = document.createElement('button');
        button.type = 'button';
        button.textContent = '❄\uFE0E'; // \uFE0E: значок, а не цветной эмодзи
        button.style.cssText = 'position:fixed;left:16px;bottom:16px;z-index:91;width:44px;height:44px;padding:0;border:1px solid rgba(255,255,255,.35);border-radius:50%;background:rgba(10,25,60,.75);color:#fff;font:22px/1 system-ui,sans-serif;cursor:pointer';
        document.body.append(button);
    }

    function render() {
        const english = button.dataset.snowToggle === 'en';
        const label = english ? 'Snow' : 'Снег';
        const state = english ? (on ? 'on' : 'off') : (on ? 'включён' : 'выключен');
        button.hidden = false;
        if (floating) {
            button.style.opacity = on ? '1' : '.5';
            button.setAttribute('aria-label', label);
            button.setAttribute('aria-pressed', String(on));
            button.title = on ? 'Выключить снег' : 'Включить снег';
        } else {
            button.textContent = `❄\uFE0E ${label} ${state}`;
        }
    }

    button.addEventListener('click', () => {
        on = !on;
        try { localStorage.setItem(KEY, on ? 'on' : 'off'); } catch (err) { /* не запомнится, и ладно */ }
        update();
    });
    addEventListener('resize', () => { if (on) resize(); });
    document.addEventListener('visibilitychange', update);

    window.renderSnow = render;
    update();
})();
