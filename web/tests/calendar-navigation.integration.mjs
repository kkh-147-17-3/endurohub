import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const [year, month] = kstTodayStr().split('-').map(Number);
const previous = month === 1 ? { year: year - 1, month: 12 } : { year, month: month - 1 };
const archive = '/calendar?month=' + previous.month + '&year=' + previous.year;
const slug = '서울-테스트달리기';
const canonicalRace = '/races/' + encodeURIComponent(slug);

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/home/community/') {
            const race = { id: 2, title: '한강 달리기', slug: 'hangang-run', sport: 'running', raceDate: '2026-04-05' };
            res.end(JSON.stringify({
                recentReviews: [{
                    id: 1, race, nickname: '러너', rating: 5, comment: '강변 코스가 좋았어요.',
                    createdAt: '2026-04-05T12:00:00Z', likeCount: 0, hasLiked: false
                }],
                recentRecords: [{
                    id: 2, race, nickname: '완주자', sport: 'running', courseLabel: '10K', time: '00:48:12'
                }]
            }));
            return true;
        }
        if (path !== '/api/v1/races/calendar/') return false;
        const params = new URL(req.url, 'http://fixture.local').searchParams;
        const y = Number(params.get('year')), m = Number(params.get('month'));
        const date = y + '-' + String(m).padStart(2, '0') + '-04';
        const current = y === year && m === month;
        res.end(JSON.stringify({
            year: y, month: m, previousMonth: current ? previous : null,
            nextMonth: current ? null : { year, month },
            racesGrouped: { [date]: [{
                id: 1, title: '서울 테스트달리기', slug, raceDate: date, region: '서울',
                sport: 'running', sportLabel: '마라톤', status: 'upcoming', distances: [],
            }] },
            sports: [{ value: 'running', label: '마라톤' }], regions: ['서울']
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function calendarHtml(path) {
    const response = await fetch(server.baseUrl + path);
    assert.equal(response.status, 200, path);
    return response.text();
}

async function calendarLinks(path) {
    const html = await calendarHtml(path);
    return [...html.matchAll(/<a\b[^>]*\bhref="([^"]+)"/g)].map((match) => match[1].replaceAll('&amp;', '&'));
}

test('public pages fit nginx response headers and still preload entry scripts', async () => {
    for (const path of ['/', archive, '/tools']) {
        const response = await fetch(server.baseUrl + path);
        assert.equal(response.status, 200, path);
        const lines = [`HTTP/1.1 ${response.status} ${response.statusText}`,
            ...Array.from(response.headers, ([key, value]) => `${key}: ${value}`), '', ''];
        const bytes = Buffer.byteLength(lines.join('\r\n'));
        assert.ok(bytes < 4096, `${path}: ${bytes} header bytes`);
        const html = await response.text();
        assert.match(response.headers.get('link') ?? '', /immutable\/entry\/[^>]+>; rel="modulepreload"/);
        assert.match(html, /import\("[^"]*immutable\/entry\//);
        assert.match(html, /<link\b[^>]*rel="stylesheet"/);
    }
});

test('the annual navigation promotes 2027 while the calendar keeps its own year', async () => {
    const html = await calendarHtml('/');
    const scheduleYear = Math.max(2027, year);
    const nav = html.split('aria-label="주요 메뉴"')[1].split('</nav>')[0];
    assert.ok(nav.includes(`href="/races/year/${scheduleYear}"`));
    assert.ok(nav.includes(`${scheduleYear} 대회`));
    assert.match(html, new RegExp(`href="/races/year/${year}"[^>]*>연간 일정</a>`));
});

test('day, expanded month, and list links always expose the same clean race path', async () => {
    for (const path of ['/', '/?day=4', archive, archive + '&day=4&view=list&sport=running']) {
        const hrefs = await calendarLinks(path);
        const races = hrefs.filter((href) => href.startsWith(canonicalRace));
        assert.deepEqual(races, path.includes('view=list') ? [canonicalRace] : [canonicalRace, canonicalRace]);
        assert.ok(!hrefs.some((href) => href.includes('calendar=')));
    }
});

test('month arrows use canonical month paths and carry filters across the home boundary', async () => {
    assert.ok((await calendarLinks('/')).includes(archive));
    const home = await calendarLinks('/?day=4&sport=running&view=list');
    assert.ok(home.includes(archive + '&sport=running&view=list'));
    const previousMonth = await calendarLinks(archive + '&day=4&sport=running&view=list');
    assert.ok(previousMonth.includes('/?sport=running&view=list'));
});

test('the full month list starts expanded on home and archive calendars', async () => {
    for (const path of ['/', archive]) {
        const html = await calendarHtml(path);
        const details = html.match(/<details\b[^>]*\bid="calendar-list"[^>]*>/)?.[0];
        assert.match(details ?? '', /\sopen\b/, path);
    }
});

test('recent reviews and finish times appear across months and list views', async () => {
    for (const path of ['/', archive, '/?view=list', archive + '&view=list']) {
        const html = await calendarHtml(path);
        assert.ok(/<p\b[^>]*>강변 코스가 좋았어요\.<\/p>/.test(html), 'missing review on ' + path);
        assert.ok(/<dd\b[^>]*>00:48:12<\/dd>/.test(html), 'missing finish time on ' + path);
    }
});
