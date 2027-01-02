import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const [year, month] = kstTodayStr().split('-').map(Number);
const past = year - 1;
const previous = `/calendar?month=${month}&year=${past}`;
const app = 'https://www.endurohub.kr';
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        let body;
        if (path === '/api/v1/sitemap/') {
            body = { calendarMonths: [{ year, month }, { year: past, month }], races: [], posts: [] };
        } else if (path === '/api/v1/home/community/') {
            body = { recentReviews: [], recentRecords: [] };
        } else if (path === '/api/v1/races/calendar/') {
            const params = new URL(req.url, 'http://fixture.local').searchParams;
            const y = Number(params.get('year'));
            const date = y + '-' + String(month).padStart(2, '0') + '-02';
            body = { year: y, month, previousMonth: null, nextMonth: null, sports: [], regions: [],
                racesGrouped: y < past ? {} : { [date]: [{ id: 1, slug: 'event', title: '달리기',
                    raceDate: date, sport: 'running', distances: [] }] } };
        } else return false;
        res.end(JSON.stringify(body));
        return true;
    } });
});
after(async () => { await server?.close(); });
const get = path => fetch(server.baseUrl + path, { redirect: 'manual' });

test('the home page keeps its public schedule and canonical when the route script returns 502', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async (t) => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage();
    const html = await (await get('/')).text();
    const nodes = html.match(/node_ids:\s*\[([\d,\s]+)\]/);
    assert.ok(nodes);
    const chunk = '/nodes/' + nodes[1].split(',').at(-1).trim() + '.';
    let blocked = 0;
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== server.baseUrl) return route.abort();
        if (url.pathname.includes(chunk) && url.pathname.endsWith('.js')) {
            blocked++;
            return route.fulfill({ status: 502, body: 'Bad Gateway' });
        }
        return route.continue();
    });
    await page.goto(server.baseUrl + '/', { waitUntil: 'networkidle' });
    assert.ok(blocked > 0);
    assert.match(await page.title(), /국내 지구력 스포츠 대회 캘린더 - 엔듀로허브/);
    assert.equal(await page.locator('head meta[content*="noindex" i]').count(), 0);
    assert.deepEqual(await page.locator('head link[rel="canonical"]').evaluateAll(els => els.map(el => el.href)), [app + '/']);
    assert.equal(await page.locator('main h1').innerText(), `${year}년 ${month}월 대회 일정`);
    await page.locator('#calendar-list > summary').click();
    assert.equal(await page.locator('#calendar-list a[href^="/races/event"]').isVisible(), true);
});

test('retired calendar routes preserve filters and attribution, with no redirect chains', async () => {
    for (const [path, code, target] of [
        ['/calendar', 301, '/'], ['/calendar/map?view=map&day=4', 301, '/?day=4'],
        ['/calendar?sport=running&sport=cycling&utm_source=abc', 301, '/?sport=running&sport=cycling&utm_source=abc'],
        [`/calendar?year=${year}&month=${month}`, 302, '/'],
        [`/?year=${past}&month=${month}&day=4`, 301, previous + '&day=4'],
        [`/calendar?year=${past}&month=${month}`, 301, previous],
    ]) {
        const r = await get(path);
        assert.equal(r.status, code, path);
        assert.equal(r.headers.get('location'), target);
        assert.equal((await get(target)).status, 200, target);
    }
    for (const path of ['/calendar?month=0', '/?year=02026', '/?month=10&month=2']) {
        assert.equal((await get(path)).status, 404);
    }
});

test('indexable calendars agree with the sitemap and never canonicalize empty archives or filters', async () => {
    const xml = await (await get('/sitemap.xml')).text();
    const links = [...xml.matchAll(/<loc>(.*?)<\/loc>/g)].map(m => m[1].replaceAll('&amp;', '&'));
    assert.deepEqual(links.filter(u => u.startsWith(app + '/calendar')), [app + previous]);
    assert.equal(links.filter(u => u === app + '/').length, 1);
    for (const [path, canonical] of [['/', '/'], ['/?utm_source=a%20b', '/'], [previous, previous],
        ['/?name=a%20b', null], [previous + '&day=2', null], [`/calendar?month=${month}&year=${past-1}`, null]]) {
        const response = await get(path);
        assert.equal(response.status, 200, path);
        const head = (await response.text()).split('</head>')[0].replaceAll('&amp;', '&');
        assert.equal(head.includes('noindex'), !canonical, path);
        assert.deepEqual([...head.matchAll(/rel="canonical" href="([^"]+)"/g)].map(m => m[1]),
            canonical ? [app + canonical] : []);
    }
});
