import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const skip = !process.env.PLAYWRIGHT_MODULE;
const app = 'https://www.endurohub.kr';
const adminSecret = 'chunk-recovery-fixture';
const [year, currentMonth] = kstTodayStr().split('-').map(Number);
const calendar = `/calendar?month=${currentMonth === 2 ? 3 : 2}&year=${year}`;
const annual = '/races/year/' + year;

const indexedPages = ['/', '/races', '/running', calendar, annual, '/races/event', '/posts/36', '/tools/vo2max'];
// Public as well, but the server itself keeps these out of search results.
const unlistedPages = ['/races?sport=running', '/terms'];
const errorPages = [['/no-such-page', 404], ['/races/missing', 404], ['/races/broken', 500], ['/races/down', 503]];
const privatePages = [['/auth/login'], ['/mypage', 'auth_token=personal'], ['/mypage/favorites'],
    ['/admin/races', 'admin_token=' + adminSecret]];

function race(y, month) {
    return {
        id: 1, slug: 'event', title: '봄 마라톤', sport: 'running', sportLabel: '마라톤', region: '서울',
        raceDate: `${y}-${String(month).padStart(2, '0')}-20`, status: 'upcoming', location: '잠실',
        distances: [{ name: '10km', distanceMeter: 10000, fee: 30000 }],
    };
}

let server;
let browser;
before(async () => {
    server = await startToolsServer({ adminSecret, respond(req, res, { path }) {
        const query = new URL(req.url, 'http://fixture.local').searchParams;
        const status = { '/api/v1/races/missing/': 404, '/api/v1/races/broken/': 500, '/api/v1/races/down/': 503 }[path];
        if (status) {
            res.writeHead(status).end('{}');
            return true;
        }
        let body;
        if (path === '/api/v1/races/') {
            body = { count: 1, results: [race(year, 12)], filters: { sports: [], regions: [], distanceCategories: {} },
                applied: { sport: query.getAll('sport'), region: [], status: [], distanceCategory: [] } };
        } else if (path === '/api/v1/races/calendar/') {
            const event = race(Number(query.get('year')), Number(query.get('month')));
            body = { year: Number(query.get('year')), month: Number(query.get('month')), previousMonth: null,
                nextMonth: null, sports: [], regions: [], racesGrouped: { [event.raceDate]: [event] } };
        } else if (path === '/api/v1/home/community/') body = { recentReviews: [], recentRecords: [] };
        else if (path === '/api/v1' + annual + '/') body = { year, totalCount: 1, races: { 12: [race(year, 12)] } };
        else if (path === '/api/v1/races/event/') {
            body = { race: race(year, 12), relatedRaces: [], relatedPosts: [], reviews: [],
                reviewStats: { count: 0, average: 0 }, hasReviewed: false, seasonRecords: [] };
        } else if (path === '/api/v1/posts/36/') {
            body = { post: { id: 36, title: '첫 하프 완주 후기', nickname: '러너', content: '<p>끝까지 달렸습니다.</p>',
                contentText: '끝까지 달렸습니다.', createdAt: '2026-04-10T02:00:00Z', createdAtFormatted: '2026.04.10',
                updatedAt: '2026-04-10T02:00:00Z', viewCount: 0, commentCount: 0, likeCount: 0, imageSrcs: [], comments: [] } };
        } else if (path === '/api/v1/admin/races/') body = { races: [], total: 0, page: 1, perPage: 50 };
        else return false;
        res.end(JSON.stringify(body));
        return true;
    } });
    if (skip) return;
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
});
after(async () => {
    await browser?.close();
    await server?.close();
});

async function routeChunk(path, cookie = '') {
    const html = await (await fetch(server.baseUrl + path, { headers: { cookie } })).text();
    // Adding a route renumbers the built chunks, so read the id from this page.
    const chunk = '/nodes/' + html.match(/node_ids:\s*\[([\d,\s]+)\]/)[1].split(',').at(-1).trim() + '.';
    return url => url.pathname.includes(chunk) && url.pathname.endsWith('.js');
}

/**
 * `fails` picks the requests that never succeed. It can be replaced while the page is open.
 * `loads` is how often the page may open its own document.
 */
async function visit(t, path, { cookie, fails = () => false, loads = 1, ...options } = {}) {
    const context = await browser.newContext(options);
    t.after(() => context.close());
    if (cookie) {
        const [name, value] = cookie.split('=');
        await context.addCookies([{ name, value, url: server.baseUrl }]);
    }
    const page = await context.newPage();
    page.setDefaultTimeout(8000);
    const visitor = { page, fails, documents: 0 };
    visitor.loadedTooOften = new Promise(resolve => {
        visitor.count = () => { if (++visitor.documents > loads) resolve(); };
    });
    await page.route('**/*', route => {
        const url = new URL(route.request().url());
        if (url.origin !== server.baseUrl) return route.abort();
        if (route.request().isNavigationRequest()) visitor.count();
        return visitor.fails(url) ? route.fulfill({ status: 404, body: 'Not found' }) : route.continue();
    });
    visitor.reload = page.getByRole('link', { name: '페이지를 새로고침하세요.' });
    visitor.errorTitle = page.locator('#error-title');
    visitor.response = await page.goto(server.baseUrl + path);
    /** Wait until the failed page was kept, replaced with the error screen or loaded again. */
    visitor.settled = () => Promise.race([visitor.reload.waitFor(), visitor.errorTitle.waitFor(), visitor.loadedTooOften]);
    return visitor;
}

function read({ page }, content = 'main') {
    return page.evaluate(selector => {
        const root = document.querySelector(selector).cloneNode(true);
        root.querySelector(':scope > p[role="status"]')?.remove();
        return {
            title: document.title,
            canonical: [...document.querySelectorAll('link[rel="canonical"]')].map(link => link.href),
            robots: [...document.querySelectorAll('meta[name="robots"]')].map(meta => meta.content),
            text: root.textContent.replace(/\s+/g, ' ').trim(),
            links: [...root.querySelectorAll('a')].map(link => link.getAttribute('href')),
        };
    }, content);
}

async function assertKept(t, path, fails) {
    // Race details keep only their public information. Other pages keep everything.
    const content = path === '/races/event' ? '#overview' : 'main';
    const original = await read(await visit(t, path, { javaScriptEnabled: false }), content);
    assert.ok(original.text);
    if (indexedPages.includes(path)) {
        assert.deepEqual(original.canonical, [app + path]);
        assert.deepEqual(original.robots, []);
    }

    const visitor = await visit(t, path, { fails });
    await visitor.settled();
    assert.equal(visitor.documents, 1, 'the page must not load itself again');
    assert.deepEqual(await read(visitor, content), original);
    assert.equal(await visitor.reload.getAttribute('href'), server.baseUrl + path);
    // Without their script, other controls would do nothing or lose what was typed.
    assert.equal(await visitor.page.locator('main :is(button, input, select, textarea):enabled, button[type="button"]:enabled').count(), 0);
    assert.equal(await visitor.page.locator('header form[action="/auth/login"] button:enabled').count(), 1);
}

test('a missing route chunk leaves public pages as the server rendered them', { skip, concurrency: 5 }, async t => {
    await Promise.all([...indexedPages, ...unlistedPages].map(path => t.test(path, async t => {
        await assertKept(t, path, await routeChunk(path));
    })));
});

test('public pages do not reload themselves over and over while the server is unreachable', { skip }, async t => {
    for (const path of ['/races', '/races/event']) {
        const isRouteChunk = await routeChunk(path);
        await assertKept(t, path, url => isRouteChunk(url) || url.pathname.endsWith('/__data.json'));
    }
});

test('other pages try once more and then stay as the server rendered them', { skip, concurrency: 5 }, async t => {
    await Promise.all([...errorPages.map(([path]) => [path]), ...privatePages].map(([path, cookie]) => t.test(path, async t => {
        const isRouteChunk = await routeChunk(path, cookie);
        const original = await read(await visit(t, path, { cookie, javaScriptEnabled: false }));
        // The error screen needs data from the server, so it cannot be drawn either.
        const visitor = await visit(t, path, { cookie, loads: 2,
            fails: url => isRouteChunk(url) || url.pathname.endsWith('/__data.json') });
        await Promise.race([visitor.reload.waitFor(), visitor.loadedTooOften]);
        assert.equal(visitor.documents, 2);
        assert.deepEqual(await read(visitor), original);
    })));
});

test('signed-in readers keep public pages too', { skip }, async t => {
    const cookie = 'auth_token=personal';
    const original = await read(await visit(t, '/races/event', { cookie, javaScriptEnabled: false }));
    const visitor = await visit(t, '/races/event', { cookie, fails: await routeChunk('/races/event', cookie) });
    await visitor.settled();
    assert.deepEqual(await read(visitor), original);
    assert.equal(await visitor.page.locator('button[type="button"]:enabled').count(), 0);
});

test('the reload link returns a working page once the chunk is available', { skip }, async t => {
    const visitor = await visit(t, '/tools/vo2max', { fails: await routeChunk('/tools/vo2max') });
    await visitor.settled();
    assert.equal(await visitor.reload.count(), 1);
    visitor.fails = () => false;
    await visitor.reload.click();
    await visitor.page.locator('main:not([data-ssr]) input:enabled').first().waitFor();
    assert.equal(visitor.documents, 2);
    assert.equal(await visitor.reload.count(), 0);
});

test('error responses keep the error screen and noindex', { skip }, async t => {
    for (const [path, status] of errorPages) {
        const visitor = await visit(t, path);
        await visitor.page.waitForLoadState('networkidle');
        const { title, canonical, robots } = await read(visitor);
        assert.equal(visitor.response.status(), status, path);
        assert.ok(title.startsWith(status + ' '), title);
        assert.deepEqual({ canonical, robots }, { canonical: [], robots: ['noindex'] }, path);
        assert.equal(await visitor.errorTitle.count(), 1, path);
        assert.equal(await visitor.reload.count(), 0, path);
    }
});

test('login, account and admin pages still show the error screen when their chunk is missing', { skip }, async t => {
    for (const [path, cookie] of privatePages) {
        const visitor = await visit(t, path, { cookie, fails: await routeChunk(path, cookie) });
        await visitor.errorTitle.waitFor();
        const { title, robots } = await read(visitor);
        assert.equal(visitor.response.status(), 200, path);
        assert.ok(title.startsWith('500 '), title);
        assert.ok(robots.includes('noindex'), path);
        assert.equal(await visitor.reload.count(), 0, path);
    }
});

test('a failed navigation shows the error screen, never the page left behind', { skip }, async t => {
    const visitor = await visit(t, '/tools');
    await visitor.page.waitForLoadState('networkidle');
    visitor.fails = await routeChunk('/running');
    await visitor.page.locator('footer a[href="/running"]').click();
    await visitor.errorTitle.waitFor();
    const { title, canonical, robots } = await read(visitor);
    assert.equal(visitor.page.url(), server.baseUrl + '/running');
    assert.equal(visitor.documents, 1);
    assert.ok(title.startsWith('500 '), title);
    assert.deepEqual({ canonical, robots }, { canonical: [], robots: ['noindex'] });
    assert.equal(await visitor.reload.count(), 0);
});
