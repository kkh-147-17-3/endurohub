import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path, token }) {
        if (!['/api/v1/races/', '/api/v1/me/favorites/races/'].includes(path)) return false;
        const race = { id: 1, slug: '봄-대회', title: '봄 마라톤', raceDate: '2027-04-04',
            sport: 'running', sportLabel: '마라톤', status: 'registration_open', statusLabel: '접수 중',
            distances: [{ name: '10K', distanceMeter: 10000, fee: 0 }], isFavorited: !!token };
        res.end(JSON.stringify({
            count: 21, next: '/races/?page=2', previous: null,
            results: [race, { ...race, id: 2, slug: '바다', title: '바다 수영', sport: 'swimming', sportLabel: '수영' }],
            filters: { sports: [], regions: [], distanceCategories: {} },
            applied: { sport: [], status: [], region: [], distanceCategory: [], name: null },
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function html(path, signedIn = false) {
    const response = await fetch(server.baseUrl + path, {
        headers: signedIn ? { cookie: 'auth_token=personal' } : {},
    });
    assert.equal(response.status, 200);
    return (await response.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '');
}

test('compare is discoverable from tools and search without changing the default race list', async () => {
    assert.match(await html('/tools'), /href="\/races\?compare=1"/);
    const normal = await html('/races');
    assert.match(normal, /href="\/races\?compare=1"/);
    assert.ok(!normal.includes('봄 마라톤 비교 선택'));
    const comparing = await html('/races?compare=1');
    assert.match(comparing, /봄 마라톤 비교 선택/);
    assert.match(comparing, /바다 수영 비교 선택/);
    assert.match(comparing, /compare=1(?:&amp;|&)page=2/);
    assert.match(comparing, /noindex/);
    assert.ok(!comparing.includes('관심 대회에서 추가'));
    assert.ok(!server.requests.some(({ path }) => /^\/api\/v1\/races\/.+/.test(path)));
});

test('guest favorites can open without login or a request for private account data', async () => {
    const before = server.requests.length;
    const favorites = await html('/mypage/favorites');
    assert.match(favorites, /이 브라우저에만 저장됩니다/);
    assert.match(favorites, /noindex/);
    assert.ok(!server.requests.slice(before).some(r => r.path.includes('/me/favorites')));
});

test('empty favorites align with the header and keep clear space around the heading and action', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/mypage/favorites');
    const title = page.getByRole('heading', { name: '아직 저장한 대회가 없습니다' });
    const panel = page.locator('main section').filter({ has: title });
    const action = panel.getByRole('link', { name: '대회 둘러보기' });
    await action.waitFor();
    for (const width of [1440, 390, 320]) {
        await page.setViewportSize({ width, height: 800 });
        const logo = await page.getByRole('banner').getByRole('link', { name: 'ENDURO/HUB' }).boundingBox();
        const box = await panel.boundingBox();
        const top = (await title.boundingBox()).y - box.y;
        const button = await action.boundingBox();
        const bottom = box.y + box.height - button.y - button.height;
        assert.ok(Math.abs(box.x - logo.x) < 1, 'header alignment at ' + width);
        assert.ok(top >= 32 && Math.abs(top - bottom) < 1, 'balanced padding at ' + width);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    }
});

test('signed-in search and favorites allow switching source without a new detail request', async () => {
    const search = await html('/races?compare=1', true);
    assert.match(search, /href="\/mypage\/favorites\?compare=1"/);
    const favorites = await html('/mypage/favorites?compare=1', true);
    assert.match(favorites, /봄 마라톤 비교 선택/);
    assert.match(favorites, /검색에서 추가/);
    assert.match(favorites, /href="\/mypage\/favorites"/);
    assert.ok(server.requests.some(r => r.path === '/api/v1/me/favorites/races/' && r.token === 'personal'));
});
