/* Вход в кабинетах: запросы с токеном и его продление.
 *
 * Токен доступа живёт сутки. Когда он истёк, authFetch сам получает новый по refresh-токену
 * и повторяет запрос. Если продлить нельзя, вход забывается и страница получает обычный ответ 401.
 */
(() => {
    'use strict';

    window.clearSession = () => {
        localStorage.removeItem('access');
        localStorage.removeItem('refresh');
    };

    // Страница шлёт несколько запросов сразу. Продлеваем по очереди (и между вкладками тоже),
    // чтобы первый запрос получил новый токен, а остальные взяли готовый.
    let queue = Promise.resolve();
    const exclusive = (task) => {
        if (navigator.locks) return navigator.locks.request('auth-refresh', task);
        const result = queue.then(task);
        queue = result.catch(() => {});
        return result;
    };

    const renew = (usedToken) => exclusive(async () => {
        const current = localStorage.getItem('access');
        if (current && current !== usedToken) return true; // уже продлил соседний запрос

        const refresh = localStorage.getItem('refresh');
        if (!refresh) return false;
        const res = await fetch('/api/token/refresh/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ refresh }),
        });
        if (res.status === 401 || res.status === 400) {
            clearSession();
            return false;
        }
        // Сбой сервера — не повод выкидывать человека из кабинета
        if (!res.ok) throw new Error(`Не удалось продлить вход: ${res.status}`);
        const data = await res.json();
        localStorage.setItem('access', data.access);
        if (data.refresh) localStorage.setItem('refresh', data.refresh);
        return true;
    });

    window.authFetch = async (url, options = {}) => {
        const send = () => {
            const headers = new Headers(options.headers);
            const access = localStorage.getItem('access');
            if (access) headers.set('Authorization', `Bearer ${access}`);
            return fetch(url, { ...options, headers });
        };
        const usedToken = localStorage.getItem('access');
        const res = await send();
        if (res.status !== 401) return res;
        return await renew(usedToken) ? send() : res;
    };

    window.logoutTo = async (url) => {
        // Чужие уведомления не должны приходить на телефон, с которого вышли
        if (window.disconnectPush) await window.disconnectPush();
        clearSession();
        location.href = url;
    };
})();
