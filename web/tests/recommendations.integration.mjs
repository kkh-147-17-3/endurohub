import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const [year, month] = kstTodayStr().split('-').map(Number);
const races = [3, 1, 5, 4].map(id => ({
    id, title: '추천 마라톤 ' + id, slug: '추천-' + id, region: id === 1 ? '부산' : '서울',
    raceDate: (year + 1) + '-04-0' + id, sport: 'running', sportLabel: '마라톤',
    status: 'registration_open', daysUntilRegistrationEnd: id === 3 ? 0 : id,
    distances: [{ name: '10km' }]
}));
const review = { ...races[0], id: 15, slug: 'review', scheduleUnderReview: true };
const link = id => '/races/' + encodeURIComponent('추천-' + id);
const listedRace = { ...races[0], id: 20, slug: 'month-calendar-race', raceDate: kstTodayStr() };

let server;
let options;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path, token }) {
        if (path === '/api/v1/races/calendar/') {
            res.end(JSON.stringify({ year, month, racesGrouped: { [listedRace.raceDate]: [listedRace] },
                previousMonth: null, nextMonth: null,
                sports: [{ value: 'running', label: '마라톤' }], regions: ['서울', '부산'] }));
        } else if (path === '/api/v1/races/recommendations/') {
            options = { token, session: req.headers['x-session-id'], agent: req.headers['x-forwarded-user-agent'],
                compact: new URL(req.url, 'http://fixture.local').searchParams.get('compact') };
            if (token === 'no-api') res.writeHead(503).end('unavailable');
            else res.end(JSON.stringify({ type: 'personalized', reason: { topSports: ['running'], topRegions: ['서울'] },
                races: [review, { ...races[0], id: 12, slug: 'closed', status: 'registration_closed' }, ...races] }));
        } else if (path === '/api/v1/races/old/') {
            res.end(JSON.stringify({
                race: { ...races[1], slug: 'old', id: 20, status: 'finished', statusLabel: '종료', raceDate: '2024-01-01' },
                relatedRaces: [{ label: '연관 대회', races: [review, races[0], races[0], races[1]] }],
                reviews: [], reviewStats: { count: 0 }, seasonRecords: []
            }));
        } else return false;
        return true;
    } });
});
after(async () => { await server?.close(); });

test('home requests a private preview and preserves rank, canonical paths and highlighted deadline', async () => {
    const response = await fetch(server.baseUrl + '/', {
        headers: { cookie: 'ehub_sid=browser-test; auth_token=demo', 'user-agent': 'browser-agent' }
    });
    assert.equal(response.status, 200);
    assert.match(response.headers.get('cache-control'), /no-store/);
    const html = await response.text();
    assert.deepEqual(options, { token: 'demo', session: 'browser-test', agent: 'browser-agent', compact: '1' });
    const section = html.split('id="recommendations"')[1].split('</section>')[0];
    assert.deepEqual([...section.matchAll(/href="([^"]+)"/g)].map(m => m[1]), [link(3), link(1), link(5)]);
    assert.match(section, /관심 종목과 지역/);
    assert.match(section, /오늘 마감/);
    assert.match(section, /대회 1개 더 보기/);
});

test('the month list precedes recommendations that may change after reading guest favorites', async () => {
    const response = await fetch(server.baseUrl + '/');
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.match(html, /<details[^>]*id="calendar-list"[^>]*>[\s\S]*?<\/details>[\s\S]*?<section[^>]*id="recommendations"/);
});

test('a region filter narrows the preview and a failed optional read leaves the calendar usable', async () => {
    const filtered = await (await fetch(server.baseUrl + '/?region=부산')).text();
    assert.ok(filtered.includes('전체 기간에서 찾기'));
    assert.ok(!filtered.includes('id="calendar-day"'));
    assert.ok(filtered.indexOf('id="recommendations"') > filtered.indexOf('전체 기간에서 찾기'),
        'matching recommendations from other dates follow the empty-month action');
    assert.ok(filtered.includes('href="' + link(1) + '"'));
    assert.ok(!filtered.includes('href="' + link(3) + '"'));
    const failed = await fetch(server.baseUrl + '/', { headers: { cookie: 'auth_token=no-api' } });
    assert.equal(failed.status, 200);
    const html = await failed.text();
    assert.match(html, /id="calendar-day"/);
    assert.doesNotMatch(html, /id="recommendations"/);
});

test('an archive race has a direct jump to distinct open alternatives', async () => {
    const response = await fetch(server.baseUrl + '/races/old');
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.match(html, /href="#related"/);
    const section = html.split('id="related"')[1].split('</section>')[0];
    assert.deepEqual([...section.matchAll(/href="([^"]+)"/g)].map(m => m[1]), [link(3), link(1)]);
});

test('recommendation links leave space around the date and deadline and show a single focus ring', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ reducedMotion: 'reduce', colorScheme: 'light' });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    for (const path of ['/races/old#related', '/#recommendations']) {
        await page.goto(server.baseUrl + path);
        const panel = page.locator(path.slice(path.indexOf('#')));
        const links = panel.getByRole('link');
        await links.first().waitFor();
        for (const width of [1100, 390]) {
            await page.setViewportSize({ width, height: 850 });
            const insets = await links.evaluateAll(rows => rows.map(row => {
                const bounds = row.getBoundingClientRect();
                const date = row.querySelector('time').getBoundingClientRect();
                const deadline = row.querySelector('.signup-date').getBoundingClientRect();
                return Math.min(date.left - bounds.left, bounds.right - deadline.right);
            }));
            assert.ok(insets.every(inset => inset >= 8), path + ' at ' + width + ' insets: ' + insets);
            await links.first().hover();
            await links.first().evaluate(async row => {
                for (let i = 0; i < 30 && getComputedStyle(row).backgroundColor === 'rgba(0, 0, 0, 0)'; i++) {
                    await new Promise(requestAnimationFrame);
                }
            });
            const background = await links.first().evaluate(row => getComputedStyle(row).backgroundColor);
            assert.equal(background, 'rgb(238, 241, 239)');
            await panel.getByRole('button', { name: /목록 공유/ }).press('Tab');
            const rings = await links.first().evaluate(row => {
                const css = getComputedStyle(row);
                return Number(css.outlineStyle !== 'none') + Number(css.boxShadow !== 'none');
            });
            assert.equal(rings, 1);
        }
    }
});
