// Игра «Волонтёр в деле»: бег по Бишкеку, шесть уровней по проектам клуба.
import * as THREE from './three-0.170.0.module.min.js';
import { LEVELS } from './levels.js';
import * as M from './models.js';
import { sound, toggleSound, soundOn } from './sound.js';

const LANE = 2, GRAVITY = 27, JUMP = 9.7, SLIDE_TIME = 0.62, HEARTS = 3, TEAM_TIME = 8, SAVE = 'interact_game_level';
const $ = id => document.getElementById(id);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const mix = (a, b, k) => a + (b - a) * k;

let renderer;
try {
    renderer = new THREE.WebGLRenderer({ canvas: $('scene'), antialias: true, powerPreference: 'high-performance' });
} catch (e) {
    $('start').hidden = true;
    $('no-webgl').hidden = false;
    throw e;
}
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;

const scene = new THREE.Scene();
scene.fog = new THREE.Fog('#ffffff', 45, 105);
const camera = new THREE.PerspectiveCamera(60, 1, 0.1, 260);
const hemi = new THREE.HemisphereLight('#ffffff', '#8c9a80', 1.5);
const sun = new THREE.DirectionalLight('#fff3dc', 2.6);
sun.position.set(-9, 17, 9);
sun.target.position.set(0, 0, -9);
sun.castShadow = true;
sun.shadow.mapSize.set(1024, 1024);
Object.assign(sun.shadow.camera, { left: -13, right: 13, top: 20, bottom: -17, near: 1, far: 60 });
sun.shadow.bias = -0.0015;
sun.shadow.normalBias = 0.04;
scene.add(hemi, sun, sun.target);

function resize() {
    const w = window.innerWidth, h = window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = clamp(74 - (camera.aspect - 0.46) * 22, 50, 74);
    camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);
resize();

// ---------- Состояние ----------

const game = {
    state: 'menu', level: 0, girl: false, dist: 0, speed: 0, items: 0, total: 0, hearts: HEARTS,
    lane: 0, x: 0, y: 0, vy: 0, slide: 0, safe: 0, team: 0, stumble: 0, clock: 0, finishClock: 0, objects: [], length: 1,
};
window.interactGame = game;
const saved = Number(localStorage.getItem(SAVE)) || 0;
game.level = clamp(saved, 0, LEVELS.length - 1);

let world = new THREE.Group(), road, hero, team = [], crowd = [], confetti = [], flying = [], snow;
scene.add(world);

// ---------- Герой и команда ----------

const TEAM = [
    { girl: true, hair: '#20130f' }, { girl: false, hair: '#17110f' },
    { girl: true, hair: '#4a2a1b' }, { girl: false, hair: '#2a1a13' },
];

function makeHero() {
    if (hero) scene.remove(hero.root);
    hero = M.person({ girl: game.girl, pack: true });
    scene.add(hero.root);
    team.forEach(p => scene.remove(p.root));
    team = TEAM.map(look => {
        const p = M.person({ ...look, print: true });
        scene.add(p.root);
        return p;
    });
}

function pose(p, mode, t) {
    const s = Math.sin(t), c = Math.cos(t);
    p.body.rotation.set(0, 0, 0);
    p.body.position.set(0, 0, 0);
    p.root.rotation.x = 0;
    if (mode === 'run') {
        p.armL.rotation.set(s * 1.15, 0, -0.12); p.armR.rotation.set(-s * 1.15, 0, 0.12);
        p.legL.rotation.set(-s * 1.05, 0, 0); p.legR.rotation.set(s * 1.05, 0, 0);
        p.body.rotation.set(-0.14, s * 0.1, 0);
        p.body.position.y = Math.abs(c) * 0.09;
    } else if (mode === 'jump') {
        p.armL.rotation.set(2.5, 0, -0.35); p.armR.rotation.set(2.5, 0, 0.35);
        p.legL.rotation.set(0.9, 0, 0); p.legR.rotation.set(-0.7, 0, 0);
    } else if (mode === 'slide') {
        p.root.rotation.x = 1.15;
        p.armL.rotation.set(2.6, 0, -0.3); p.armR.rotation.set(2.6, 0, 0.3);
        p.legL.rotation.set(0.25, 0, 0); p.legR.rotation.set(-0.1, 0, 0);
    } else if (mode === 'cheer') {
        p.armL.rotation.set(0, 0, -2.6 - s * 0.25); p.armR.rotation.set(0, 0, 2.6 + s * 0.25);
        p.legL.rotation.set(0, 0, 0); p.legR.rotation.set(0, 0, 0);
        p.body.position.y = 0;
    } else {
        p.armL.rotation.set(0, 0, -0.14 - s * 0.03); p.armR.rotation.set(0, 0, 0.14 + s * 0.03);
        p.legL.rotation.set(0, 0, 0); p.legR.rotation.set(0, 0, 0);
        p.body.position.y = s * 0.012;
    }
}

// ---------- Мир уровня ----------

function sky(colors) {
    const canvas = document.createElement('canvas');
    canvas.width = 4; canvas.height = 256;
    const c = canvas.getContext('2d'), g = c.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0, colors[0]); g.addColorStop(0.62, colors[1]); g.addColorStop(1, colors[1]);
    c.fillStyle = g; c.fillRect(0, 0, 4, 256);
    const t = new THREE.CanvasTexture(canvas);
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
}

const flat = (w, d, hex, x, y) => M.build().add(new THREE.PlaneGeometry(w, d, 1, Math.ceil(d / 4)), hex, x, y, 0, -Math.PI / 2);

function dispose(root) {
    root.traverse(o => {
        if (!o.isMesh) return;
        o.geometry.dispose();
        if (o.material.map) { o.material.map.dispose(); o.material.dispose(); }
    });
}

function put(root, d, x = 0) {
    root.position.set(x, root.position.y, -d);
    world.add(root);
    return root;
}

function loadLevel(index) {
    const L = LEVELS[index];
    scene.remove(world);
    dispose(world);
    if (scene.background) scene.background.dispose();
    world = new THREE.Group();
    scene.add(world);
    scene.background = sky(L.sky);
    scene.fog.color.set(L.sky[1]);
    hemi.intensity = L.ambient;
    sun.intensity = L.sun;
    sun.color.set(L.night ? '#b9c8ff' : '#fff3dc');

    Object.assign(game, {
        dist: 0, speed: 0, items: 0, total: 0, hearts: HEARTS, lane: 0, x: 0, y: 0, vy: 0, slide: 0, safe: 0,
        team: 0, stumble: 0, finishClock: 0, objects: [], length: L.length,
    });
    crowd = []; flying = []; confetti = [];

    // Дорога: один отрезок в 200 м, который едет вместе с героем
    road = new THREE.Group();
    const b = flat(220, 200, L.ground, 0, -0.04);
    b.parts.push(...flat(9.4, 200, L.snow ? '#c9d4de' : '#b9bfc9', 0, 0).parts);
    b.parts.push(...flat(6.9, 200, L.night ? '#39415a' : '#5a6377', 0, 0.02).parts);
    for (let z = -96; z < 100; z += 4) for (const x of [-1, 1]) b.add(new THREE.PlaneGeometry(0.1, 1.9), '#e8ecf3', x, 0.035, z, -Math.PI / 2);
    b.box(0.2, 0.16, 200, '#e3e7ee', -3.55, 0.06, 0).box(0.2, 0.16, 200, '#e3e7ee', 3.55, 0.06, 0);
    road.add(b.mesh(M.paint, false));
    world.add(road);
    const far = M.mountains(L.night ? '#27336b' : '#6f8fb8', L.night ? '#9aa8e0' : '#ffffff', L.sky[1]);
    far.name = 'mountains';
    world.add(far);

    scenery(L);
    course(L);
    finish(L);
    if (snow) { scene.remove(snow); snow.geometry.dispose(); snow.material.dispose(); snow = null; }
    if (L.snow) makeSnow();
    hud();
}

function shared(builder, material) {
    const first = builder.mesh(material);
    return () => new THREE.Mesh(first.geometry, first.material).copy(first);
}

function scenery(L) {
    const walls = L.night ? ['#5a618c', '#6b5f86', '#4d5a82'] : ['#ead9bd', '#dfe6ee', '#e8c7a8'];
    const houses = walls.flatMap((wall, i) => [M.house(wall, 4 + i % 2, L.night), M.house(wall, 5 - i % 2, L.night)]);
    const trees = L.leaves.map(hex => shared(M.tree(hex)));
    trees.push(shared(L.snow ? M.fir(true) : M.poplar(L.leaves[0])));
    const lamp = M.lamp(L.night), kiosks = ['#e2362f', '#2f6fed', '#e0a02c'].map(M.kiosk), yurt = shared(M.yurt());
    let n = 0;
    for (let d = 0; d < L.length + 130; d += 14, n++) {
        for (const side of [-1, 1]) {
            const k = (n * 7 + (side > 0 ? 3 : 0)) % 11;
            if (k === 4) put(yurt(), d, side * 9.5);
            else if (k === 8) { const s = put(kiosks[n % 3].clone(), d, side * 7.4); s.rotation.y = 0; }
            else put(houses[(n + (side > 0 ? 2 : 0)) % houses.length].clone(), d, side * 13.4);
            for (const [shift, x] of [[-6.6, 5.9], [6.4, 6.3]]) {
                const t = put(trees[(n * 3 + (shift > 0 ? 1 : 0) + (side > 0 ? 2 : 0)) % trees.length](), d + shift, side * x);
                t.scale.setScalar(0.85 + ((n * 5 + side + (shift > 0 ? 2 : 0)) % 4) * 0.08);
                t.rotation.y = n;
            }
        }
        if (n % 2) { const s = put(lamp.clone(), d + 1, -4.4); s.rotation.y = 0; } else { const s = put(lamp.clone(), d + 1, 4.4); s.rotation.y = Math.PI; }
    }
}

// Трасса. Одна полоса всегда проходима, по ней же лежат предметы, поэтому каждый уровень можно собрать целиком.
function course(L) {
    const make = {
        low: shared(M.OBSTACLES.low()), high: shared(M.OBSTACLES.high()), bus: shared(M.OBSTACLES.bus()),
        car: ['#e2362f', '#f0b429', '#38a169'].map(hex => shared(M.OBSTACLES.car(hex))),
    };
    const item = shared(M.ITEMS[L.item]()), badge = shared(M.badge());
    const first = L === LEVELS[0], gap = L.speed * 1.12;
    const add = (type, lane, d, y = 0) => {
        const mesh = type === 'item' ? item() : type === 'badge' ? badge() : type === 'car' ? make.car[Math.floor(Math.random() * 3)]() : make[type]();
        put(mesh, d, lane * LANE);
        mesh.position.y = y;
        if (type === 'item') { mesh.receiveShadow = false; game.total++; }
        game.objects.push({ type, lane, d, y, mesh, half: { low: 0.2, high: 0.15, bus: 2.15, car: 1.65 }[type] || 0 });
    };
    let safe = 0, n = 0, badges = 0;
    for (let d = 34; d < L.length - 16; d += gap, n++) {
        const prev = safe;
        let kind = 'none';
        if (first && n < 3) {
            // Обучение: объехать, перепрыгнуть, проскользнуть
            if (n === 0) { safe = 1; add('car', 0, d); }
            else for (const lane of [-1, 0, 1]) add(kind = n === 1 ? 'low' : 'high', lane, d);
        } else {
            safe = clamp(prev + [-1, 0, 1, prev ? -prev : 1][Math.floor(Math.random() * 4)], -1, 1);
            const roll = Math.random();
            kind = roll < 0.3 ? 'low' : roll < 0.52 ? 'high' : 'none';
            if (kind !== 'none') add(kind, safe, d);
            const others = [-1, 0, 1].filter(lane => lane !== safe);
            const crowdLevel = 0.62 + LEVELS.indexOf(L) * 0.06;
            for (const lane of others) if (Math.random() < crowdLevel) add(['bus', 'car', 'low', 'high'][Math.floor(Math.random() * 4)], lane, d);
        }
        // Над барьером предметы лежат дугой, под щитом низко
        const step = 1.75;
        for (let i = -2; i <= 2; i++) add('item', safe, d + i * step, kind === 'low' ? 1 + 1.15 * (1 - (i / 2.6) ** 2) : 0.75);
        if ((n === 5 || n === 15) && badges < 2) { badges++; add('badge', safe, d + gap * 0.5, 1.1); }
    }
}

function finish(L) {
    const gate = new THREE.Group();
    gate.add(M.build().box(0.6, 5.2, 0.6, '#0f5997', -4.2, 2.6, 0).box(0.6, 5.2, 0.6, '#0f5997', 4.2, 2.6, 0)
        .box(9, 1.5, 0.5, '#0f5997', 0, 5.6, 0).box(9.2, 0.14, 0.6, '#d9b45a', 0, 4.84, 0).box(9.2, 0.14, 0.6, '#d9b45a', 0, 6.36, 0).mesh());
    const title = M.label('INTERACT CLUB', 7.6, 1.1, { size: 0.72 });
    title.position.set(0, 5.6, 0.27);
    gate.add(title);
    put(gate, L.length);

    const place = new THREE.Group();
    const wall = L.night ? '#8d86b8' : '#fbf3e3', h = 4.6;
    place.add(M.build().box(9, h, 5, wall, 0, h / 2, 0).cyl(0.01, 6.6, 2.4, '#c2553a', 0, h + 1.2, 0, 0, Math.PI / 4, 0, 4)
        .box(1.7, 2.7, 0.16, '#7a4a2b', 0, 1.35, 2.52).box(2.3, 0.18, 1, '#9aa5b8', 0, 0.09, 2.9)
        .box(1.5, 1.4, 0.12, L.night ? '#ffd879' : '#5b86b5', -2.9, 1.9, 2.5).box(1.5, 1.4, 0.12, L.night ? '#ffd879' : '#5b86b5', 2.9, 1.9, 2.5).mesh());
    const sign = M.label(L.sign, 6.4, 0.9, { size: 0.62 });
    sign.position.set(0, 3.62, 2.62);
    place.add(sign);
    put(place, L.length + 24);

    const spots = [[-3, 17.6], [-1.75, 18.4], [1.75, 18.4], [3, 17.6]];
    spots.forEach(([x, d], i) => {
        let p;
        const cheer = L.crowd !== 'garden' || i % 3 === 0;
        if (L.crowd === 'dogs' && i % 3) p = M.dog(['#c98a4b', '#e9e2d6'][i % 2]);
        else if (!cheer) p = { root: M.tree(L.leaves[i % 3]).mesh() };
        else p = M.person({
            girl: i % 2 === 0, shirt: ['#e0703c', '#4b9e6b', '#b35cc0', '#e0b13d'][i], pants: '#39435a',
            hair: L.crowd === 'elders' ? '#e3e6ea' : ['#20130f', '#17110f', '#4a2a1b', '#2a1a13'][i], elder: L.crowd === 'elders',
        });
        p.root.rotation.y = Math.PI - x * 0.12;
        p.root.scale.setScalar(!p.armL ? (cheer ? 1.15 : 0.6) : L.crowd === 'kids' ? 0.72 : 1);
        put(p.root, L.length + d, x);
        crowd.push(p);
    });
    const box = M.build().box(1.5, 0.85, 1.1, '#c98f55', 0, 0.42, 0).box(1.56, 0.1, 1.16, '#a8713c', 0, 0.86, 0).box(0.3, 0.5, 1.12, '#0f5997', 0, 0.45, 0).mesh();
    put(box, L.length + 16.6);
}

function makeSnow() {
    const spots = [];
    for (let i = 0; i < 500; i++) spots.push((Math.random() - 0.5) * 34, Math.random() * 15, -Math.random() * 45 + 6);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
    snow = new THREE.Points(g, new THREE.PointsMaterial({ color: '#ffffff', size: 0.13, transparent: true, opacity: 0.9 }));
    scene.add(snow);
}

// ---------- Управление ----------

function act(move) {
    if (game.state !== 'run') return;
    if (move === 'left' || move === 'right') {
        const to = clamp(game.lane + (move === 'left' ? -1 : 1), -1, 1);
        if (to !== game.lane) { game.lane = to; sound('step'); }
    } else if (move === 'up' && game.y < 0.05) { game.vy = JUMP; game.slide = 0; sound('jump'); }
    else if (move === 'down') { game.slide = SLIDE_TIME; if (game.y > 0) game.vy = -16; sound('slide'); }
}
game.act = act;

const KEYS = {
    ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right', ArrowUp: 'up', KeyW: 'up', Space: 'up', ArrowDown: 'down', KeyS: 'down',
};
window.addEventListener('keydown', e => {
    if (e.code === 'Escape' || e.code === 'KeyP') return pause();
    if (!KEYS[e.code] || game.state !== 'run') return;
    e.preventDefault();
    if (!e.repeat) act(KEYS[e.code]);
});
let touch = null;
const stage = $('scene');
stage.addEventListener('pointerdown', e => { touch = { x: e.clientX, y: e.clientY }; });
stage.addEventListener('pointermove', e => {
    if (!touch) return;
    const dx = e.clientX - touch.x, dy = e.clientY - touch.y;
    if (Math.max(Math.abs(dx), Math.abs(dy)) < 26) return;
    act(Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 'left' : 'right') : (dy < 0 ? 'up' : 'down'));
    touch = null;
});
['pointerup', 'pointercancel'].forEach(name => window.addEventListener(name, () => { touch = null; }));
document.addEventListener('visibilitychange', () => { if (document.hidden && game.state === 'run') pause(); });

// ---------- Экраны ----------

let byKeys = false;
window.addEventListener('keydown', () => { byKeys = true; }, true);
window.addEventListener('pointerdown', () => { byKeys = false; }, true);

const SCREENS = ['start', 'intro', 'result', 'fail', 'pause', 'final'];
function show(name) {
    SCREENS.forEach(id => { $(id).hidden = id !== name; });
    $('hud').hidden = !['run', 'finish', 'pause'].includes(game.state);
    if (name && byKeys) $(name).querySelector('.go').focus({ preventScroll: true });
}

function hud() {
    $('count').textContent = game.items;
    $('hearts').querySelectorAll('i').forEach((el, i) => el.classList.toggle('off', i >= game.hearts));
    $('hearts').setAttribute('aria-label', `Осталось попыток: ${game.hearts}`);
}

function hint(text) {
    $('hint').textContent = text;
    $('hint').classList.toggle('on', Boolean(text));
}

function intro(index) {
    game.level = index;
    game.state = 'intro';
    const L = LEVELS[index];
    loadLevel(index);
    $('intro-step').textContent = `Проект ${index + 1} из ${LEVELS.length}`;
    $('intro-name').textContent = L.name;
    $('intro-text').textContent = L.intro;
    $('hud-name').textContent = L.name;
    document.querySelectorAll('[data-item]').forEach(el => { el.toggleAttribute('hidden', el.dataset.item !== L.item); });
    show('intro');
}

function run() { game.state = 'run'; game.speed = 6; show(null); }

function pause() {
    if (game.state === 'run') { game.state = 'pause'; show('pause'); }
    else if (game.state === 'pause') { game.state = 'run'; show(null); }
}

function fail() {
    game.state = 'fail';
    hint('');
    sound('fail');
    show('fail');
}

function result() {
    const L = LEVELS[game.level], share = game.items / game.total, stars = share > 0.85 ? 3 : share > 0.55 ? 2 : 1;
    game.state = 'result';
    localStorage.setItem(SAVE, Math.min(game.level + 1, LEVELS.length - 1));
    $('result-name').textContent = L.name;
    $('result-items').textContent = `Собрано ${game.items} из ${game.total}`;
    $('result-text').textContent = L.done;
    $('stars').querySelectorAll('i').forEach((el, i) => el.classList.toggle('off', i >= stars));
    $('stars').setAttribute('aria-label', `Звёзды: ${stars} из 3`);
    $('next').textContent = game.level + 1 < LEVELS.length ? 'Следующий проект' : 'Финал';
    show('result');
}

function menu(name) {
    game.state = name === 'final' ? 'final' : 'menu';
    show(name);
    const again = saved > 0;
    $('restart').hidden = !again;
    $('play').textContent = again ? `Продолжить: ${LEVELS[game.level].name}` : 'Играть';
}

$('play').onclick = () => { sound('step'); intro(game.level); };
$('restart').onclick = () => intro(0);
$('intro-go').onclick = run;
$('next').onclick = () => {
    if (game.level + 1 < LEVELS.length) return intro(game.level + 1);
    localStorage.removeItem(SAVE);
    loadLevel(0);
    menu('final');
};
$('replay').onclick = () => intro(game.level);
$('retry').onclick = () => { intro(game.level); run(); };
$('resume').onclick = pause;
$('pause-btn').onclick = pause;
$('again').onclick = () => intro(0);
$('sound').onclick = () => { toggleSound(); soundLabel(); };
function soundLabel() {
    $('sound').setAttribute('aria-pressed', soundOn());
    $('sound').setAttribute('aria-label', soundOn() ? 'Выключить звук' : 'Включить звук');
    $('sound').firstElementChild.className = soundOn() ? 'fas fa-volume-up' : 'fas fa-volume-mute';
}
document.querySelectorAll('[name="hero"]').forEach(el => el.addEventListener('change', () => { game.girl = el.value === 'girl'; makeHero(); }));

// ---------- Ход игры ----------

function burst(x, y, z, hexes, n, power) {
    for (let i = 0; i < n; i++) {
        const mesh = M.build().box(0.11, 0.11, 0.03, hexes[i % hexes.length], 0, 0, 0).mesh(M.glow, false);
        mesh.receiveShadow = false;
        mesh.position.set(x, y, z);
        scene.add(mesh);
        confetti.push({ mesh, vx: (Math.random() - 0.5) * power, vy: Math.random() * power * 0.9 + 1, vz: (Math.random() - 0.5) * power, life: 0.5 + power * 0.13 });
    }
}

function hit(o) {
    game.hearts--;
    game.stumble = 1.5;
    game.speed *= 0.45;
    const lost = Math.min(3, game.items);
    game.items -= lost;
    o.passed = true;
    burst(game.x, 1, -0.5, ['#ffffff', '#e2362f'], 10, 5);
    sound('hit');
    if (navigator.vibrate) navigator.vibrate(60);
    hud();
    if (game.hearts <= 0) fail();
}

function take(o) {
    o.taken = true;
    o.mesh.visible = false;
    if (o.type === 'badge') {
        game.team = TEAM_TIME;
        sound('team');
        hint('Команда с тобой!');
        return;
    }
    game.items++;
    sound('take', game.items);
    burst(o.mesh.position.x, o.mesh.position.y, -(o.d - game.dist), ['#ffe08a', '#ffffff'], 4, 3);
    hud();
    $('count').animate([{ transform: 'scale(1.35)' }, { transform: 'none' }], 160);
}

function updateRun(dt) {
    const L = LEVELS[game.level];
    game.speed += (L.speed - game.speed) * Math.min(1, dt * 1.6);
    game.dist += game.speed * dt;
    game.x += clamp(game.lane * LANE - game.x, -dt * 15, dt * 15);
    if (game.y > 0 || game.vy > 0) {
        game.vy -= GRAVITY * dt;
        game.y = Math.max(0, game.y + game.vy * dt);
        if (game.y === 0) game.vy = 0;
    }
    if (game.y === 0) game.slide = Math.max(0, game.slide - dt);
    game.stumble = Math.max(0, game.stumble - dt);
    const before = game.team;
    game.team = Math.max(0, game.team - dt);
    if (before && !game.team) hint('');

    for (const o of game.objects) {
        const ahead = o.d - game.dist;
        if (o.taken || o.passed || ahead > 9) continue;
        if (ahead < -4) { o.passed = true; continue; }
        const dx = Math.abs(o.lane * LANE - game.x);
        if (o.type === 'item' || o.type === 'badge') {
            const near = Math.abs(ahead) < 0.75;
            if (near && (game.team || (dx < 1 && Math.abs(game.y + 0.9 - o.y) < 1.25))) take(o);
        } else if (!game.stumble && Math.abs(ahead) < o.half + 0.3 && dx < 1.15) {
            const clear = o.type === 'low' ? game.y > 0.72 : o.type === 'high' ? game.slide > 0 && game.y < 0.5 : false;
            if (!clear) { hit(o); if (game.state !== 'run') return; }
        }
    }

    if (L === LEVELS[0] && !game.team) {
        const keys = matchMedia('(hover: hover)').matches, d = game.dist, gap = L.speed * 1.12;
        hint(d < 33 ? (keys ? 'Стрелки ← →: смени полосу' : 'Смахни влево или вправо, чтобы сменить полосу')
            : d < 34 + gap ? (keys ? 'Стрелка ↑: прыжок' : 'Смахни вверх, чтобы прыгнуть')
                : d < 34 + gap * 2 ? (keys ? 'Стрелка ↓: подкат' : 'Смахни вниз, чтобы проскользнуть') : '');
    }
    $('bar').style.transform = `scaleX(${clamp(game.dist / game.length, 0, 1)})`;
    if (game.dist >= game.length) {
        game.state = 'finish';
        game.lane = 0;
        game.team = 0;
        hint('');
        sound('win');
    }
}

const STOP = 13.4;
function updateFinish(dt) {
    const left = game.length + STOP - game.dist;
    game.speed = clamp(left * 2.6, 0, game.speed);
    game.dist += game.speed * dt;
    game.x += (0 - game.x) * Math.min(1, dt * 5);
    game.vy -= GRAVITY * dt;
    game.y = Math.max(0, game.y + game.vy * dt);
    if (!game.y) game.vy = 0;
    if (left > 0.4) return;
    const before = game.finishClock;
    game.finishClock += dt;
    const t = game.finishClock, L = LEVELS[game.level], n = Math.min(12, Math.max(3, game.items));
    for (let i = 0; i < n; i++) if (before <= i * 0.09 && t > i * 0.09) {
        const mesh = M.ITEMS[L.item]().mesh();
        scene.add(mesh);
        flying.push({ mesh, t: 0, side: (i % 3 - 1) * 0.5 });
    }
    if (before <= 0.7 && t > 0.7) for (const x of [-2.6, 2.6]) burst(x, 2, -3, ['#2f6fed', '#d9b45a', '#ffffff', '#e2362f', '#4b9e6b'], 26, 9);
    if (t > 3) result();
}

const look = new THREE.Vector3(), eye = new THREE.Vector3(0, 1.7, 7), wantEye = new THREE.Vector3(), wantLook = new THREE.Vector3();
const inMenu = () => ['menu', 'intro', 'final'].includes(game.state);

function animate(dt) {
    game.clock += dt;
    const t = game.clock, portrait = camera.aspect < 0.9;

    world.position.z = game.dist;
    road.position.z = -Math.floor(game.dist / 4) * 4 - 60;
    world.getObjectByName('mountains').position.z = -game.dist - 120;

    // Герой
    hero.root.position.set(game.x, game.y, 0);
    hero.root.visible = !(game.stumble > 0 && Math.floor(game.stumble * 12) % 2);
    const running = game.state === 'run' || game.state === 'pause' || (game.state === 'finish' && game.speed > 1.5);
    pose(hero, running ? (game.y > 0.05 ? 'jump' : game.slide > 0 ? 'slide' : 'run') : game.state === 'finish' || game.state === 'result' || game.state === 'final' ? 'cheer' : 'idle', running ? game.dist * 1.05 : t * 4);
    const turn = inMenu() ? Math.PI : running ? (game.x - game.lane * LANE) * 0.22 : 0;
    hero.root.rotation.y += (turn - hero.root.rotation.y) * Math.min(1, dt * 12);

    // Команда: в меню стоит рядом, на трассе прибегает по значку
    team.forEach((p, i) => {
        const side = i % 2 ? 1 : -1, back = i > 1;
        p.root.visible = inMenu() ? !(portrait && back && game.state !== 'menu' && game.state !== 'final') : i < 2 && game.team > 0;
        if (!p.root.visible) return;
        if (inMenu()) {
            p.root.position.set(side * (back ? 1.62 : 0.86), 0, back ? -0.7 : -0.3);
            p.root.rotation.y = Math.PI - side * 0.14;
            pose(p, game.state === 'final' ? 'cheer' : 'idle', t * (game.state === 'final' ? 7 : 3.4) + i);
        } else {
            const slot = [-1, 0, 1].filter(l => l !== game.lane)[i], fade = clamp(Math.min(game.team, TEAM_TIME - game.team) * 2.2, 0, 1);
            p.root.position.x += (slot * LANE - p.root.position.x) * Math.min(1, dt * 12);
            // Препятствия команда перепрыгивает сама
            const near = game.objects.find(o => o.half && !o.taken && Math.abs(o.lane * LANE - p.root.position.x) < 1.1 && Math.abs(o.d - game.dist - 1) < o.half + 2.6);
            const up = near ? (near.type === 'low' ? 1.3 : 2.9) : 0;
            p.root.position.y += (up - p.root.position.y) * Math.min(1, dt * 11);
            p.root.position.z = mix(7, 0.8, fade);
            p.root.rotation.y = 0;
            pose(p, p.root.position.y > 0.3 ? 'jump' : 'run', game.dist * 1.05 + i + 1);
        }
    });

    for (const o of game.objects) {
        if (o.taken) continue;
        const ahead = o.d - game.dist;
        o.mesh.visible = ahead < 110 && ahead > -9;
        if (!o.half) { o.mesh.rotation.y = t * 2.6 + o.d; o.mesh.position.y = o.y + Math.sin(t * 4 + o.d) * 0.07; }
        if (o.type === 'item' && game.team && ahead < 5 && ahead > 0) o.mesh.position.x += (game.x - o.mesh.position.x) * Math.min(1, dt * 9);
    }
    for (const item of world.children) if (item !== road && item.name !== 'mountains' && !item.isMesh) {
        const z = item.position.z + game.dist;
        item.visible = z > -125 && z < 16;
    }
    const party = game.state === 'finish' || game.state === 'result';
    crowd.forEach((p, i) => {
        if (p.armL) pose(p, 'cheer', t * 9 + i * 1.4);
        if (p.armL || p.body) p.root.position.y = party ? Math.abs(Math.sin(t * 6 + i)) * 0.22 : 0;
    });

    flying = flying.filter(f => {
        f.t += dt * 1.7;
        const k = Math.min(1, f.t);
        f.mesh.position.set(game.x + f.side * Math.sin(k * Math.PI), 1.4 + Math.sin(k * Math.PI) * 1.7 - k * 0.7, -0.3 - k * 2.9);
        f.mesh.rotation.y += dt * 8;
        if (k < 1) return true;
        scene.remove(f.mesh); f.mesh.geometry.dispose(); sound('take', 6);
        return false;
    });
    confetti = confetti.filter(c => {
        c.life -= dt; c.vy -= 8 * dt;
        c.mesh.position.x += c.vx * dt; c.mesh.position.y = Math.max(0.05, c.mesh.position.y + c.vy * dt);
        c.mesh.position.z += (c.vz + (game.state === 'run' ? game.speed * 0.4 : 0)) * dt;
        c.mesh.rotation.x += dt * 7; c.mesh.rotation.z += dt * 5;
        if (c.life > 0) return true;
        scene.remove(c.mesh); c.mesh.geometry.dispose();
        return false;
    });
    if (snow) {
        const a = snow.geometry.attributes.position;
        for (let i = 0; i < a.count; i++) {
            let y = a.getY(i) - dt * 2.4, z = a.getZ(i) + dt * game.speed * (running ? 1 : 0);
            if (y < 0) y += 15;
            if (z > 8) z -= 48;
            a.setXYZ(i, a.getX(i) + Math.sin(t + i) * dt * 0.4, y, z);
        }
        a.needsUpdate = true;
    }

    // Камера
    if (inMenu()) {
        const far = portrait ? 7.4 : 5.4;
        wantEye.set(Math.sin(t * 0.3) * 0.35, 1.9, far);
        wantLook.set(0, portrait ? 0.35 : 1.05, 0);
        if (!portrait) { wantEye.x += 1.5; wantLook.x = 1.5; }
        else if (game.state === 'menu') wantLook.y = -0.25;
        camera.position.copy(eye.lerp(wantEye, Math.min(1, dt * 3)));
        look.lerp(wantLook, Math.min(1, dt * 3));
    } else {
        const end = game.state === 'finish' || game.state === 'result';
        wantEye.set(game.x * 0.62, (portrait ? 4.5 : 3.7) - (end ? 0.6 : 0) + game.y * 0.16, portrait ? 6.7 : 6.1);
        wantLook.set(game.x * 0.7, game.state === 'result' && portrait ? -2.6 : end ? 1.9 : 1.1, -7);
        const k = Math.min(1, dt * (game.state === 'run' ? 7 : 3.5));
        camera.position.copy(eye.lerp(wantEye, k));
        look.lerp(wantLook, k);
    }
    camera.lookAt(look);
}

let last = 0;
function frame(now) {
    const dt = Math.min(0.045, (now - last) / 1000 || 0);
    last = now;
    if (game.state === 'run') updateRun(dt);
    else if (game.state === 'finish') updateFinish(dt);
    animate(game.state === 'pause' ? 0 : dt);
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
}

makeHero();
soundLabel();
loadLevel(game.level);
menu('start');
requestAnimationFrame(frame);
// Надписи на вывесках рисуются на холсте: перерисовать, когда загрузится шрифт
document.fonts.load('700 40px Geologica', 'Клуб INTERACT').then(() => { if (game.state === 'menu') { makeHero(); loadLevel(game.level); } });
