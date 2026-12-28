import http from 'k6/http';
import { check, sleep } from 'k6';

// Только load.py записывает порт и контекст после запуска своего сервера.
const { port, context } = JSON.parse(open('./instance.json'));
if (!Number.isInteger(port) || port < 1 || port > 65535 || !/^\/load-[0-9a-f]{16}$/.test(context)) {
    throw new Error('Запустите load.py для подготовки временного сервера.');
}
const notes = 'http://127.0.0.1:' + port + context + '/notes';
const input = { title: 'Проба', body: '  текст  ' };

export const options = {
    scenarios: {
        read: { executor: 'per-vu-iterations', vus: 2, iterations: 15, maxDuration: '20s' },
    },
    maxRedirects: 0,
    thresholds: {
        'http_req_duration{scenario:read}': ['p(95)<500'],
        http_req_failed: ['rate==0'],
        checks: ['rate==1'],
        iterations: ['count==30'],
        http_reqs: ['count==31'],
    },
};

function matches(response) {
    try {
        const note = response.json();
        return note.id === 1 && note.title === input.title && note.body === input.body;
    } catch (_) {
        return false;
    }
}

export function setup() {
    const created = http.post(notes, JSON.stringify(input), {
        headers: { 'Content-Type': 'application/json' },
        timeout: '3s',
    });
    if (created.status !== 201 || !matches(created)) {
        throw new Error('Не удалось создать первую заметку с исходным текстом.');
    }
}

export default function () {
    const response = http.get(notes + '/1', { timeout: '2s' });
    check(response, {
        'GET вернул 200': r => r.status === 200,
        'id, title и body совпали с ожиданием': matches,
    });
    sleep(0.1);
}
