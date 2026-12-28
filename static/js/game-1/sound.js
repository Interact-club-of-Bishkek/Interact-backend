// Короткие звуки без файлов: их синтезирует браузер.
const KEY = 'interact_game_sound';
let on = localStorage.getItem(KEY) !== 'off', audio;

function tone(from, to, time, { type = 'sine', volume = 0.12, delay = 0 } = {}) {
    const osc = audio.createOscillator(), gain = audio.createGain(), start = audio.currentTime + delay;
    osc.type = type;
    osc.frequency.setValueAtTime(from, start);
    osc.frequency.exponentialRampToValueAtTime(to, start + time);
    gain.gain.setValueAtTime(volume, start);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + time);
    osc.connect(gain).connect(audio.destination);
    osc.start(start);
    osc.stop(start + time);
}

const SCALE = [523, 587, 659, 784, 880];
const SOUNDS = {
    take: n => tone(SCALE[n % 5], SCALE[n % 5] * 1.5, 0.13, { type: 'triangle' }),
    jump: () => tone(260, 560, 0.2),
    slide: () => tone(420, 160, 0.22),
    step: () => tone(330, 400, 0.07, { volume: 0.06 }),
    hit: () => tone(180, 55, 0.3, { type: 'square', volume: 0.08 }),
    fail: () => [392, 330, 262].forEach((f, i) => tone(f, f * 0.97, 0.25, { delay: i * 0.18, type: 'triangle' })),
    team: () => [523, 659, 784, 1046].forEach((f, i) => tone(f, f, 0.16, { delay: i * 0.07, type: 'triangle' })),
    win: () => [523, 659, 784, 1046, 784, 1046].forEach((f, i) => tone(f, f, 0.24, { delay: i * 0.13, type: 'triangle' })),
};

export const soundOn = () => on;
export function toggleSound() { on = !on; localStorage.setItem(KEY, on ? 'on' : 'off'); }
export function sound(name, n = 0) {
    if (!on) return;
    try {
        audio = audio || new (window.AudioContext || window.webkitAudioContext)();
        if (audio.state === 'suspended') audio.resume();
        SOUNDS[name](n);
    } catch (e) { on = false; }
}
