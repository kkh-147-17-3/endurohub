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
        if (path === '/api/v1/home/today/') {
            const date = kstTodayStr();
            res.end(JSON.stringify({ date, opening: [], closing: [{
                id: 8, title: '마감 검증 대회', slug: 'closing-run', status: 'registration_open',
                registrationEnd: date, region: '경기'
            }], nextOpening: [], nextClosing: [] }));
            return true;
        }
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
        const racesGrouped = { [date]: [{
            id: 1, title: '서울 테스트달리기', slug, raceDate: date, region: '서울',
            sport: 'running', sportLabel: '마라톤', status: 'upcoming', distances: [],
        }] };
        if (y === year - 2) {
            const later = date.slice(0, -2) + '26';
            racesGrouped[later] = [
                { ...racesGrouped[date][0], id: 2, slug: 'uncertain', title: '장소 검토', raceDate: later,
                    status: 'registration_open', scheduleUnderReview: true, daysUntilRegistrationEnd: 2 },
                { ...racesGrouped[date][0], id: 3, slug: 'confirmed', title: '확인한 대회', raceDate: later,
                    status: 'registration_open', daysUntilRegistrationEnd: 15 },
            ];
        }
        res.end(JSON.stringify({
            year: y, month: m, previousMonth: current ? previous : null,
            nextMonth: current ? null : { year, month },
            racesGrouped,
            sports: [{ value: 'running', label: '마라톤' }, { value: 'cycling', label: '사이클' }], regions: ['서울', '지역']
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function calendarHtml(path, headers) {
    const response = await fetch(server.baseUrl + path, { headers });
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

test('empty monthly results offer races across all dates with the same search conditions', async () => {
    for (const path of ['/?day=4', archive + '&view=list']) {
        const html = await calendarHtml(path + '&sport=running&region=서울&name=새해일출런&status=registration_open');
        const monthLabel = path.startsWith(archive) ? previous.month : month;
        assert.ok(html.includes('placeholder="' + monthLabel + '월 대회명 검색"'));
        assert.ok(html.includes(monthLabel + '월에는 조건에 맞는 대회가 없습니다.'));
        const href = html.match(/<a\b[^>]*href="([^"]+)"[^>]*>다른 달에서 찾기<\/a>/)?.[1];
        assert.ok(href, path);
        const url = new URL(href.replaceAll('&amp;', '&'), server.baseUrl);
        assert.equal(url.pathname, '/races');
        assert.deepEqual(Object.fromEntries(url.searchParams), {
            sport: 'running', region: '서울', name: '새해일출런', status: 'registration_open', period: 'all'
        });
    }
});

test('a deliberately selected empty day still points to results in the same month', async () => {
    const html = await calendarHtml('/?day=6&name=테스트달리기');
    assert.ok(html.includes(month + '월 6일 대회'));
    assert.ok(html.includes(month + '월 4일 대회 보기'));
    assert.ok(!html.includes('다른 달에서 찾기'));
});

test('the daily registration feed is discoverable on home without polluting filters or archives', async () => {
    const home = await calendarHtml('/');
    assert.match(home, /href="\/races\/closing-run"/);
    assert.match(home, /오늘 마감/);
    for (const target of [archive, '/?name=달리기', '/?sport=running']) {
        assert.ok(!(await calendarHtml(target)).includes('href="/races/closing-run"'));
    }
});

test('home reserves the favorites update before the calendar for guests and loading members', async () => {
    const guest = await calendarHtml('/');
    const member = await calendarHtml('/', { cookie: 'auth_token=personal' });
    const slot = /<aside[^>]*aria-label="관심 대회 소식"[^>]*>.*?<\/aside>/s;
    for (const [html, busy] of [[guest, false], [member, true]]) {
        const [update] = html.match(slot) ?? [];
        assert.ok(update);
        assert.match(update, new RegExp('aria-busy="' + busy + '"'));
        assert.match(update, /href="\/mypage\/favorites"/);
        assert.ok(html.indexOf(update) < html.indexOf('role="search"'));
    }
    for (const path of [archive, '/?sport=running']) {
        assert.doesNotMatch(await calendarHtml(path), slot);
    }
});

test('the calendar names the search month and opens a query for other dates from a zero-result state', async () => {
    for (const view of ['list', 'cal']) {
        const html = await calendarHtml(archive + '&name=missing&sport=running&region=서울&view=' + view);
        assert.ok(html.includes(`placeholder="${previous.month}월 대회명 검색"`));
        assert.ok(html.includes(`${previous.month}월에는 조건에 맞는 대회가 없습니다.`));
        assert.doesNotMatch(html, /<option[^>]*value="지역"/);
        assert.ok(html.includes('자전거'));
        const href = html.match(/<a[^>]*href="([^"]+)"[^>]*>다른 달에서 찾기<\/a>/)?.[1];
        const url = new URL(href.replaceAll('&amp;', '&'), 'https://example.com');
        assert.equal(url.pathname, '/races');
        assert.deepEqual(Object.fromEntries(url.searchParams), { name: 'missing', sport: 'running', region: '서울', period: 'all' });
    }
});

test('only the selected date is tabbable and the corresponding list group can be focused', async () => {
    const html = await calendarHtml('/?day=4');
    const days = [...html.matchAll(/<button[^>]*\bdata-day="(\d+)"[^>]*>/g)];
    assert.ok(days.length >= 28);
    assert.deepEqual(days.filter(([tag]) => tag.includes('tabindex="0"')).map(([, day]) => day), ['4']);
    assert.match(await calendarHtml('/?view=list&day=4'), /<section[^>]*id="calendar-list-day"[^>]*tabindex="-1"/);
});

test('reviewing a schedule hides its deadline and excludes the race from the actionable count', async () => {
    const path = `/calendar?month=12&year=${year - 2}&day=26&view=list`;
    const html = (await calendarHtml(path)).split('</main>')[0];
    assert.match(html, /접수 가능 1개/);
    assert.match(html, /정보 확인 필요/);
    assert.doesNotMatch(html, /마감 D-2/);
    assert.match(html, /월 처음으로/);
    const grid = (await calendarHtml(path.replace('view=list', 'view=cal'))).split('</main>')[0];
    assert.match(grid, /aria-label="12월 26일 대회 1개/);
    assert.doesNotMatch(grid.split('id="calendar-list"')[0], /href="\/races\/uncertain"/);
    assert.match(grid, /href="\/races\/uncertain"/);
    const open = (await calendarHtml(path + '&status=registration_open')).split('</main>')[0];
    assert.doesNotMatch(open, /href="\/races\/uncertain"/);
    assert.match(open, /href="\/races\/confirmed"/);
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
