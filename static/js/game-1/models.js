// Модели из простых фигур. Каждая модель склеена в одну сетку с цветами вершин, чтобы телефон рисовал её за один вызов.
import * as THREE from './three-0.170.0.module.min.js';

const BEND = 0.0011;

// Дорога плавно уходит вниз к горизонту
function bend(material) {
    material.onBeforeCompile = shader => {
        shader.vertexShader = shader.vertexShader.replace('#include <project_vertex>', `
            #include <project_vertex>
            mvPosition.y -= ${BEND} * mvPosition.z * mvPosition.z;
            gl_Position = projectionMatrix * mvPosition;`);
    };
    return material;
}

export const paint = bend(new THREE.MeshLambertMaterial({ vertexColors: true }));
export const glow = bend(new THREE.MeshBasicMaterial({ vertexColors: true }));

const color = new THREE.Color();

class Builder {
    constructor() { this.parts = []; }

    add(geometry, hex, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) {
        const g = geometry.index ? geometry.toNonIndexed() : geometry.clone();
        g.applyMatrix4(new THREE.Matrix4().compose(
            new THREE.Vector3(x, y, z),
            new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz)),
            new THREE.Vector3(1, 1, 1)));
        this.parts.push([g, hex]);
        return this;
    }

    box(w, h, d, hex, x, y, z, rx, ry, rz) { return this.add(new THREE.BoxGeometry(w, h, d), hex, x, y, z, rx, ry, rz); }
    cyl(r1, r2, h, hex, x, y, z, rx, ry, rz, n = 14) { return this.add(new THREE.CylinderGeometry(r1, r2, h, n), hex, x, y, z, rx, ry, rz); }
    ball(r, hex, x, y, z, sx = 1, sy = 1, sz = 1) {
        return this.add(new THREE.SphereGeometry(r, 16, 12).scale(sx, sy, sz), hex, x, y, z);
    }
    cap(r, h, hex, x, y, z, rx, ry, rz) { return this.add(new THREE.CapsuleGeometry(r, h, 5, 12), hex, x, y, z, rx, ry, rz); }

    geometry() {
        const total = this.parts.reduce((sum, [g]) => sum + g.attributes.position.count, 0);
        const position = new Float32Array(total * 3), normal = new Float32Array(total * 3), colors = new Float32Array(total * 3);
        let at = 0;
        for (const [g, hex] of this.parts) {
            position.set(g.attributes.position.array, at * 3);
            normal.set(g.attributes.normal.array, at * 3);
            color.set(hex);
            for (let i = 0; i < g.attributes.position.count; i++) color.toArray(colors, (at + i) * 3);
            at += g.attributes.position.count;
            g.dispose();
        }
        const out = new THREE.BufferGeometry();
        out.setAttribute('position', new THREE.BufferAttribute(position, 3));
        out.setAttribute('normal', new THREE.BufferAttribute(normal, 3));
        out.setAttribute('color', new THREE.BufferAttribute(colors, 3));
        return out;
    }

    mesh(material = paint, cast = true) {
        const mesh = new THREE.Mesh(this.geometry(), material);
        mesh.castShadow = cast;
        mesh.receiveShadow = true;
        return mesh;
    }
}

export const build = () => new Builder();

// ---------- Надписи ----------

export function label(text, width, height, { bg = '#0f5997', fg = '#ffffff', size = 0.5 } = {}) {
    const canvas = document.createElement('canvas');
    canvas.width = 1024;
    canvas.height = Math.round(1024 * height / width);
    const c = canvas.getContext('2d');
    if (bg) { c.fillStyle = bg; c.fillRect(0, 0, canvas.width, canvas.height); }
    c.fillStyle = fg;
    c.textAlign = 'center';
    c.textBaseline = 'middle';
    const lines = text.split('\n');
    let px = canvas.height * size;
    c.font = `700 ${px}px Geologica, sans-serif`;
    const widest = Math.max(...lines.map(line => c.measureText(line).width));
    if (widest > canvas.width * 0.9) { px *= canvas.width * 0.9 / widest; c.font = `700 ${px}px Geologica, sans-serif`; }
    lines.forEach((line, i) => c.fillText(line, canvas.width / 2, canvas.height / 2 + (i - (lines.length - 1) / 2) * px * 1.1));
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 4;
    return new THREE.Mesh(new THREE.PlaneGeometry(width, height),
        bend(new THREE.MeshLambertMaterial({ map: texture, transparent: !bg })));
}

// ---------- Люди ----------

const SKIN = ['#e8b48c', '#d99f74', '#f0c39c'];

function limb(parent, x, y, draw) {
    const pivot = new THREE.Group();
    pivot.position.set(x, y, 0);
    pivot.add(draw(build()).mesh());
    parent.add(pivot);
    return pivot;
}

// Герой смотрит в сторону -z (от камеры)
export function person({ girl = false, shirt = '#1f3fd1', pants = '#1b2233', hair = '#1c1512', skin = SKIN[0], pack = false, print = false, elder = false } = {}) {
    const root = new THREE.Group(), body = new THREE.Group();
    root.add(body);

    const torso = build()
        .add(new THREE.CapsuleGeometry(0.27, 0.34, 6, 16).scale(1.12, 1, 0.78), shirt, 0, 1.12, 0)
        .cyl(0.31, 0.29, 0.22, shirt, 0, 0.86, 0, 0, 0, 0, 16)
        .cyl(0.26, 0.24, 0.16, pants, 0, 0.72, 0, 0, 0, 0, 16)
        .cyl(0.09, 0.09, 0.14, skin, 0, 1.55, 0);
    if (pack) {
        torso.box(0.46, 0.5, 0.2, '#c79a3a', 0, 1.14, 0.3)
            .box(0.34, 0.2, 0.08, '#a97f28', 0, 1.03, 0.43)
            .box(0.07, 0.42, 0.06, '#a97f28', -0.17, 1.2, -0.2)
            .box(0.07, 0.42, 0.06, '#a97f28', 0.17, 1.2, -0.2);
    }
    body.add(torso.mesh());

    const head = new THREE.Group();
    head.position.y = 1.62;
    const face = build()
        .ball(0.27, skin, 0, 0.2, 0, 1, 1.06, 0.98)
        .ball(0.05, skin, -0.27, 0.18, 0).ball(0.05, skin, 0.27, 0.18, 0)
        .ball(0.035, '#17120f', -0.1, 0.21, -0.25).ball(0.035, '#17120f', 0.1, 0.21, -0.25)
        .add(new THREE.TorusGeometry(0.075, 0.013, 6, 12, Math.PI), '#8f3d35', 0, 0.12, -0.25, -0.25, 0, Math.PI)
        .ball(0.295, hair, 0, 0.28, 0.045, 1, 0.92, 0.98);
    if (girl) face.cap(0.2, 0.42, hair, 0, -0.02, 0.17).ball(0.13, hair, -0.2, 0.05, 0.1).ball(0.13, hair, 0.2, 0.05, 0.1);
    else face.ball(0.12, hair, -0.1, 0.5, -0.08, 1.3, 0.7, 1.2).ball(0.12, hair, 0.1, 0.51, -0.05, 1.3, 0.7, 1.2);
    head.add(face.mesh());
    body.add(head);

    if (print && !pack) {
        [-1, 1].forEach(side => {
            const text = label('SERVICE\nABOVE\nSELF', 0.42, 0.42, { bg: null, size: 0.24 });
            text.position.set(0, 1.16, side * 0.245);
            text.rotation.y = side < 0 ? Math.PI : 0;
            body.add(text);
        });
    }

    const arm = x => limb(body, x, 1.36, b => b
        .cap(0.095, 0.16, shirt, 0, -0.1, 0)
        .cap(0.07, 0.34, skin, 0, -0.36, 0)
        .ball(0.085, skin, 0, -0.6, 0));
    const leg = x => limb(root, x, 0.72, b => b
        .cap(0.105, 0.42, pants, 0, -0.28, 0)
        .box(0.17, 0.13, 0.32, '#f4f6fa', 0, -0.65, -0.05)
        .box(0.18, 0.04, 0.33, elder ? '#5b4636' : '#2f6fed', 0, -0.7, -0.05));

    return { root, body, head, armL: arm(-0.37), armR: arm(0.37), legL: leg(-0.14), legR: leg(0.14) };
}

export function dog(coat = '#c98a4b') {
    const mesh = build()
        .cap(0.22, 0.5, coat, 0, 0.55, 0, Math.PI / 2)
        .ball(0.23, coat, 0, 0.86, -0.45)
        .cap(0.09, 0.12, '#f3e6d6', 0, 0.8, -0.68, Math.PI / 2)
        .ball(0.05, '#17120f', 0, 0.84, -0.83)
        .ball(0.035, '#17120f', -0.09, 0.92, -0.64).ball(0.035, '#17120f', 0.09, 0.92, -0.64)
        .box(0.1, 0.24, 0.06, '#7a4b25', -0.19, 0.92, -0.4, 0, 0, 0.3).box(0.1, 0.24, 0.06, '#7a4b25', 0.19, 0.92, -0.4, 0, 0, -0.3)
        .cap(0.045, 0.3, coat, 0, 0.8, 0.52, 0.7)
        .cap(0.06, 0.26, coat, -0.13, 0.2, -0.28).cap(0.06, 0.26, coat, 0.13, 0.2, -0.28)
        .cap(0.06, 0.26, coat, -0.13, 0.2, 0.28).cap(0.06, 0.26, coat, 0.13, 0.2, 0.28)
        .mesh();
    const root = new THREE.Group();
    root.add(mesh);
    return { root, body: mesh };
}

// ---------- Что собираем ----------

export const ITEMS = {
    apple: () => build()
        .ball(0.34, '#e2362f', 0, 0, 0, 1.05, 0.95, 1.05).cyl(0.025, 0.03, 0.2, '#6b4423', 0, 0.38, 0, 0, 0, 0.2)
        .ball(0.12, '#58a83b', 0.13, 0.42, 0, 1.3, 0.35, 0.7),
    ball: () => {
        const b = build().ball(0.36, '#ef7d22', 0, 0, 0), line = () => new THREE.TorusGeometry(0.36, 0.014, 6, 28);
        return b.add(line(), '#3a2415').add(line(), '#3a2415', 0, 0, 0, 0, Math.PI / 2).add(line(), '#3a2415', 0, 0, 0, Math.PI / 2);
    },
    mic: () => build()
        .ball(0.21, '#aeb9c9', 0, 0.28, 0).cyl(0.215, 0.215, 0.05, '#e0b13d', 0, 0.2, 0)
        .cyl(0.13, 0.08, 0.6, '#2b3350', 0, -0.13, 0).box(0.05, 0.1, 0.05, '#e2362f', 0, -0.05, 0.11),
    pad: () => build()
        .add(new THREE.CapsuleGeometry(0.17, 0.38, 5, 12).scale(1, 1, 0.75), '#f2f5fb', 0, 0.06, 0, 0, 0, Math.PI / 2)
        .cap(0.12, 0.2, '#f2f5fb', -0.33, -0.12, 0, 0, 0, -0.35).cap(0.12, 0.2, '#f2f5fb', 0.33, -0.12, 0, 0, 0, 0.35)
        .box(0.17, 0.05, 0.05, '#2b3350', -0.23, 0.09, 0.13).box(0.05, 0.17, 0.05, '#2b3350', -0.23, 0.09, 0.13)
        .ball(0.045, '#e2362f', 0.31, 0.09, 0.13).ball(0.045, '#3fae5a', 0.23, 0.01, 0.13)
        .ball(0.045, '#2f6fed', 0.15, 0.09, 0.13).ball(0.045, '#f0b429', 0.23, 0.17, 0.13),
    flower: () => {
        const b = build();
        [[-0.16, '#ef5b8c', 0.22], [0, '#f7c331', 0], [0.16, '#a45bd6', -0.22]].forEach(([x, hex, tilt]) => b
            .cyl(0.022, 0.022, 0.55, '#4c9a3f', x * 0.6, -0.1, 0, 0, 0, tilt)
            .ball(0.13, hex, x * 1.35, 0.25, 0, 1, 1.35, 1).ball(0.09, hex, x * 1.35 - 0.06, 0.32, 0.04).ball(0.09, hex, x * 1.35 + 0.06, 0.32, -0.04));
        return b.cyl(0.2, 0.07, 0.36, '#f4ead7', 0, -0.2, 0).box(0.22, 0.06, 0.22, '#e2362f', 0, -0.22, 0);
    },
    cake: () => build()
        .box(0.78, 0.12, 0.78, '#e8c994', 0, -0.26, 0)
        .cyl(0.31, 0.31, 0.32, '#ffd9e5', 0, -0.04, 0, 0, 0, 0, 24).cyl(0.325, 0.325, 0.06, '#ffffff', 0, 0.13, 0, 0, 0, 0, 24)
        .ball(0.085, '#e2362f', 0, 0.2, 0).ball(0.05, '#ffffff', 0.2, 0.18, 0).ball(0.05, '#ffffff', -0.2, 0.18, 0)
        .ball(0.05, '#ffffff', 0, 0.18, 0.2).ball(0.05, '#ffffff', 0, 0.18, -0.2),
};

// Значок клуба: зовёт на помощь команду
export function badge() {
    const b = build().cyl(0.5, 0.5, 0.1, '#0f5997', 0, 0, 0, Math.PI / 2, 0, 0, 32)
        .add(new THREE.TorusGeometry(0.5, 0.055, 8, 32), '#d9b45a').add(new THREE.TorusGeometry(0.33, 0.03, 8, 28), '#d9b45a', 0, 0, 0.05)
        .add(new THREE.TorusGeometry(0.33, 0.03, 8, 28), '#d9b45a', 0, 0, -0.05);
    [0.06, -0.06].forEach(z => b.box(0.09, 0.36, 0.05, '#ffffff', 0, 0, z).box(0.24, 0.07, 0.05, '#ffffff', 0, 0.17, z).box(0.24, 0.07, 0.05, '#ffffff', 0, -0.17, z));
    return b;
}

// ---------- Препятствия ----------

export const OBSTACLES = {
    low: () => {
        const b = build().box(0.12, 0.85, 0.5, '#5b6678', -0.72, 0.42, 0).box(0.12, 0.85, 0.5, '#5b6678', 0.72, 0.42, 0);
        for (let i = 0; i < 7; i++) b.box(0.25, 0.34, 0.12, i % 2 ? '#ffffff' : '#e2362f', -0.75 + i * 0.25, 0.68, 0);
        return b.ball(0.09, '#ffb52e', -0.72, 0.95, 0).ball(0.09, '#ffb52e', 0.72, 0.95, 0);
    },
    high: () => {
        const b = build().cyl(0.07, 0.07, 2.9, '#5b6678', -0.88, 1.45, 0).cyl(0.07, 0.07, 2.9, '#5b6678', 0.88, 1.45, 0)
            .box(1.9, 1.25, 0.14, '#f0b429', 0, 2.1, 0);
        for (let i = 0; i < 5; i++) b.box(0.17, 0.3, 0.16, '#1d2433', -0.76 + i * 0.38, 1.66, 0, 0, 0, -0.5);
        return b.box(0.14, 0.5, 0.18, '#1d2433', 0, 2.4, 0).box(0.3, 0.12, 0.18, '#1d2433', -0.09, 2.2, 0, 0, 0, -0.75).box(0.3, 0.12, 0.18, '#1d2433', 0.09, 2.2, 0, 0, 0, 0.75);
    },
    bus: () => {
        const b = build().box(1.65, 1.75, 4.3, '#f5f7fb', 0, 1.3, 0).box(1.67, 0.34, 4.32, '#2f6fed', 0, 0.85, 0)
            .box(1.5, 0.16, 4, '#dfe5ef', 0, 2.24, 0).box(1.4, 0.72, 0.06, '#26344f', 0, 1.62, 2.15).box(1.4, 0.72, 0.06, '#26344f', 0, 1.62, -2.15)
            .box(0.28, 0.16, 0.06, '#e2362f', -0.62, 0.86, 2.17).box(0.28, 0.16, 0.06, '#e2362f', 0.62, 0.86, 2.17)
            .box(0.5, 0.18, 0.05, '#ffffff', 0, 0.6, 2.17).box(1.6, 0.14, 0.1, '#39435a', 0, 0.44, 2.16);
        [-1.3, -0.1, 1.1].forEach(z => b.box(1.69, 0.6, 0.95, '#26344f', 0, 1.66, z));
        return wheels(b, 0.8, 1.35, 0.34);
    },
    car: hex => wheels(build().box(1.6, 0.55, 3.3, hex, 0, 0.68, 0).box(1.4, 0.55, 1.75, hex, 0, 1.2, 0.1)
        .box(1.25, 0.42, 1.79, '#26344f', 0, 1.2, 0.1).box(1.43, 0.36, 1.4, '#26344f', 0, 1.2, 0.1)
        .box(0.3, 0.14, 0.06, '#c8211b', -0.58, 0.78, 1.66).box(0.3, 0.14, 0.06, '#c8211b', 0.58, 0.78, 1.66)
        .box(0.45, 0.16, 0.05, '#ffffff', 0, 0.66, 1.67), 0.74, 1.05, 0.32),
};

function wheels(b, x, z, r) {
    [[-x, -z], [x, -z], [-x, z], [x, z]].forEach(([wx, wz]) => b
        .cyl(r, r, 0.22, '#1d2230', wx, r, wz, 0, 0, Math.PI / 2, 16).cyl(r * 0.5, r * 0.5, 0.24, '#b9c3d3', wx, r, wz, 0, 0, Math.PI / 2, 10));
    return b;
}

// ---------- Город ----------

// Пятиэтажка: дом с рядами окон и балконами
export function house(wall, floors, night) {
    const h = floors * 1.9 + 0.8, b = build().box(7, h, 11, wall, 0, h / 2, 0).box(7.4, 0.35, 11.4, '#8d97a8', 0, h, 0);
    const lit = build();
    for (let f = 0; f < floors; f++) {
        for (let i = 0; i < 5; i++) {
            const y = 1.7 + f * 1.9, z = -4.3 + i * 2.15, on = night && (f * 3 + i * 5) % 4 !== 0;
            (on ? lit : b).box(0.08, 1.05, 1.15, on ? '#ffd879' : '#3c5472', 3.5, y, z).box(0.08, 1.05, 1.15, on ? '#ffd879' : '#3c5472', -3.5, y, z);
            if (i % 2 && f) [1, -1].forEach(s => b.box(0.7, 0.6, 1.6, '#f4f1ea', s * 3.8, y - 0.5, z));
        }
        if (f < floors) [-1.9, 1.9].forEach(x => (night && f % 2 ? lit : b).box(1.2, 1.05, 0.08, night && f % 2 ? '#ffd879' : '#3c5472', x, 1.7 + f * 1.9, 5.5));
    }
    const root = new THREE.Group();
    root.add(b.mesh(paint, false));
    if (night) root.add(lit.mesh(glow, false));
    return root;
}

export const tree = hex => build().cyl(0.14, 0.2, 1.5, '#7a5a3c', 0, 0.75, 0)
    .ball(1.05, hex, 0, 2.4, 0, 1, 1.05, 1).ball(0.75, hex, 0.55, 1.95, 0.3).ball(0.7, hex, -0.5, 2.0, -0.35);
export const poplar = hex => build().cyl(0.12, 0.18, 1.4, '#7a5a3c', 0, 0.7, 0).ball(0.75, hex, 0, 3.4, 0, 1, 3.2, 1);
export const fir = snow => build().cyl(0.14, 0.2, 0.8, '#6b4a30', 0, 0.4, 0)
    .cyl(0, 1.25, 1.7, '#3f7d63', 0, 1.4, 0).cyl(0, 1.0, 1.5, '#468a6c', 0, 2.3, 0).cyl(0, 0.7, 1.2, snow ? '#eef5fa' : '#4f9877', 0, 3.1, 0);
export const yurt = () => build().cyl(2, 2.1, 1.5, '#f6f0e4', 0, 0.75, 0, 0, 0, 0, 24).cyl(0.5, 2.15, 1.2, '#fbf7ee', 0, 2.1, 0, 0, 0, 0, 24)
    .cyl(0.52, 0.52, 0.16, '#a8392f', 0, 2.72, 0, 0, 0, 0, 20).cyl(2.13, 2.13, 0.24, '#a8392f', 0, 1.42, 0, 0, 0, 0, 24)
    .box(0.1, 1.2, 0.9, '#a8392f', -2.05, 0.65, 0).box(0.1, 1.2, 0.9, '#a8392f', 2.05, 0.65, 0);

export function lamp(night) {
    const root = new THREE.Group();
    root.add(build().cyl(0.07, 0.1, 4.6, '#4a566c', 0, 2.3, 0).box(1.3, 0.09, 0.12, '#4a566c', 0.6, 4.6, 0).mesh());
    root.add(build().box(0.5, 0.1, 0.24, night ? '#ffeab0' : '#e8edf5', 1.1, 4.52, 0).mesh(night ? glow : paint, false));
    return root;
}

export function kiosk(hex) {
    const root = new THREE.Group(), b = build().box(2.6, 2.3, 3, '#f4f1ea', 0, 1.15, 0).box(3, 0.2, 3.4, hex, 0, 2.4, 0);
    [1, -1].forEach(s => { b.box(0.1, 1, 2.2, '#34507a', s * 1.3, 1.4, 0); for (let i = 0; i < 6; i++) b.box(0.8, 0.08, 0.4, i % 2 ? '#ffffff' : hex, s * 1.6, 2.15, -1 + i * 0.4, 0, 0, s * -0.35); });
    root.add(b.mesh());
    return root;
}

// Горы Ала-Тоо на горизонте
export function mountains(top, snowLine, base) {
    const spots = [], ridge = [];
    for (let i = 0; i <= 60; i++) {
        const x = -150 + i * 5;
        ridge.push([x, 17 + 9 * Math.abs(Math.sin(i * 0.43)) + 7 * Math.abs(Math.sin(i * 0.91 + 1)) + 3 * Math.sin(i * 2.3)]);
    }
    const colors = [], c = new THREE.Color();
    const push = (x, y, hex, k) => { spots.push(x, y, 0); c.set(hex).multiplyScalar(k); colors.push(c.r, c.g, c.b); };
    for (let i = 0; i < 60; i++) {
        const [x1, y1] = ridge[i], [x2, y2] = ridge[i + 1], k = y2 > y1 ? 1 : 0.86;
        const s1 = y1 * (0.66 + 0.08 * (i % 3)), s2 = y2 * (0.66 + 0.08 * ((i + 1) % 3));
        [[x1, s1], [x2, s2], [x2, y2], [x1, s1], [x2, y2], [x1, y1]].forEach(([x, y]) => push(x, y, snowLine, k));
        [[x1, -30, base], [x2, -30, base], [x2, s2, top], [x1, -30, base], [x2, s2, top], [x1, s1, top]].forEach(([x, y, hex]) => push(x, y, hex, k));
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, fog: false }));
    mesh.position.set(0, -6, -120);
    return mesh;
}
