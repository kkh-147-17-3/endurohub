import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';
import { comparisonPath } from '../src/lib/race-compare.ts';
import { GUEST_FAVORITES_KEY } from '../src/lib/guest-favorites.ts';

const spring = { id: 1, slug: '봄-대회', title: '봄 마라톤', raceDate: '2027-04-04',
    sport: 'running', sportLabel: '마라톤', status: 'registration_open', statusLabel: '접수 중',
    distances: [{ name: '10K', distanceMeter: 10000, fee: 0 }, { name: '하프', distanceMeter: 21097.5, fee: 45000 }] };
const sea = { ...spring, id: 2, slug: '바다', title: '바다 수영', sport: 'swimming', sportLabel: '수영',
    distances: [{ name: '1.5K', distanceMeter: 1500, fee: 15000 }] };
const trail = { ...spring, id: 3, slug: '산길', title: '산길 트레일러닝', sport: 'trail_running', sportLabel: '트레일러닝',
    distances: [{ name: '42.195km', distanceMeter: 42195, fee: 128000 }, { name: '10km', distanceMeter: 10000 }] };
const sharedPath = comparisonPath([{ race: sea, course: 0 }, { race: spring, course: 1 }]);
const regional = { ...spring, id: 4, slug: 'geumsan', title: '금산 마라톤',
    distances: [{ name: '10km', distanceMeter: 10000, fee: 50000 }, { name: '5km', distanceMeter: 5000, fee: 15000 }],
    minimumCondition: '최저가는 금산군민 5km 기준',
    entryGuide: { entries: [
        { name: '5km 금산군민', meters: 5000, price: 15000 },
        { name: '5km 타지역', meters: 5000, price: 40000 },
        { name: '10km', meters: 10000, price: 50000 }
    ] },
};
const tickets = { ...spring, id: 5, slug: 'tickets', title: '참가권 선택 대회',
    distances: [
        { name: '19km', fee: 50000, feeOptions: [
            { name: '당일권', price: 50000, general: true }, { name: '숙박 포함', price: 70000, general: true }
        ] },
        { name: '걷기', fee: 0, feeOptions: [{ name: '주민 한정', price: 0, general: false }] },
    ],
};
const partial = { ...regional, id: 6, slug: 'partial', entryGuide: undefined };
const pending = { ...regional, id: 7, slug: 'pending', scheduleUnderReview: true };
const closing = { ...spring, id: 8, slug: 'closing', title: '마감 앞둔 대회', daysUntilRegistrationEnd: 3 };
const distant = { ...closing, id: 9, slug: 'distant', title: '마감 먼 대회', raceDate: '2027-10-10', daysUntilRegistrationEnd: 125 };

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path, token }) {
        const name = new URL(req.url, 'http://fixture.local').searchParams.get('name');
        const results = ({ 요금: [regional, tickets, trail], 마감: [closing, distant] }[name] ?? [spring, sea, trail])
            .map(race => ({ ...race, isFavorited: !!token }));
        if (path === '/api/v1/races/favorites/preview/' && req.method === 'POST') {
            let body = '';
            req.on('data', chunk => body += chunk);
            req.on('end', () => {
                const { ids } = JSON.parse(body);
                if (ids.includes(500)) return res.writeHead(503).end('{}');
                results.push(regional, tickets, partial, pending);
                res.end(JSON.stringify({ results: results.filter(row => ids.includes(row.id)), aliases: {},
                    missing: ids.filter(id => !results.some(row => row.id === id)) }));
            });
            return true;
        }
        if (!['/api/v1/races/', '/api/v1/me/favorites/races/'].includes(path)) return false;
        res.end(JSON.stringify({
            count: 21, next: '/races/?page=2', previous: null, results,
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
    // A click before hydration would be discarded when the selection store attaches.
    const choices = comparing.match(/<input\b[^>]*aria-label="[^"]+ 비교 선택"[^>]*>/g) ?? [];
    assert.equal(choices.length, 3);
    assert.ok(choices.every(tag => /\bdisabled\b/.test(tag)), 'selection waits for the comparison controls to mount');
    assert.match(comparing, /compare=1(?:&amp;|&)page=2/);
    assert.match(comparing, /noindex/);
    assert.ok(!comparing.includes('관심 대회에서 추가'));
    assert.ok(!server.requests.some(({ path }) => /^\/api\/v1\/races\/.+/.test(path)));
});

test('search and comparison keep the date heading and count outside the panel of races', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 375, height: 812 } });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    for (const path of ['/races', '/races?compare=1']) {
        await page.goto(server.baseUrl + path);
        const day = page.getByRole('region', { name: '2027.04.04 일요일' });
        const date = day.getByRole('heading');
        assert.equal(await date.count(), 1, path);
        assert.equal(await date.evaluate(el => el.closest('.eh-panel') === null), true, path);
        const panel = day.locator('.eh-panel');
        assert.equal(await panel.getByRole('link').count(), 3, path);
        const top = (await panel.boundingBox()).y;
        for (const label of [date, day.getByText('3개 대회', { exact: true })]) {
            const box = await label.boundingBox();
            assert.ok(box.y + box.height < top, path);
        }
    }
});

test('search and comparison show the same race date, including the year', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    const date = page.getByRole('main').getByRole('link', { name: new RegExp(spring.title) }).locator('time').first();
    for (const [width, shown] of [[1172, '27 04.04 일'], [800, '2027년 4월 4 일요일'], [390, '2027.04.04 (일)']]) {
        await page.setViewportSize({ width, height: 800 });
        for (const path of ['/races', '/races?compare=1']) {
            await page.goto(server.baseUrl + path);
            assert.equal((await date.innerText()).replace(/\s+/g, ' ').trim(), shown, path + ' at ' + width);
        }
    }
});

test('search toggle keeps the comparison actions and first race in place across selection', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ reducedMotion: 'reduce' });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.addInitScript(key => localStorage.setItem(key, '[1]'), GUEST_FAVORITES_KEY);
    await page.goto(server.baseUrl + '/races?period=all');
    await page.evaluate(() => document.fonts.ready);
    const main = page.getByRole('main');
    const enter = main.getByRole('link', { name: '대회 비교', exact: true });
    const exit = main.getByRole('link', { name: '비교 종료' });
    const show = main.getByRole('button', { name: '비교표 보기' });
    const title = main.getByRole('region', { name: '2027.04.04 일요일' }).getByText(spring.title, { exact: true });
    // 601px is the narrowest one-line header. At 480px it must wrap in both modes or in neither.
    for (const width of [1172, 601, 480, 390, 320]) {
        await page.setViewportSize({ width, height: 900 });
        // The preceding comparison interaction may leave the page scrolled. Reset
        // the sticky toolbar and let the responsive layout settle before measuring.
        await page.evaluate(async () => {
            window.scrollTo(0, 0);
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        });
        const toggle = await enter.boundingBox();
        const first = await title.boundingBox();
        const stays = async (locator, box, name) => {
            const next = await locator.boundingBox();
            assert.ok(Math.abs(next.x - box.x) < 1 && Math.abs(next.y - box.y) < 1,
                name + ' moved at ' + width + ' from ' + JSON.stringify(box) + ' to ' + JSON.stringify(next));
        };
        await enter.click();
        await exit.waitFor();
        await stays(exit, toggle, 'toggle');
        await stays(title, first, 'first race');
        assert.equal(await main.getByRole('link', { name: '관심 대회에서 추가' }).count(), 1);
        const check = main.getByLabel(spring.title + ' 비교 선택');
        assert.ok((await check.boundingBox()).x > first.x + first.width);
        if (width <= 390) {
            assert.equal((await title.boundingBox()).width, first.width, 'preserve room for long mobile race names');
            await title.hover();
            const label = check.locator('..');
            const fill = await label.evaluate(el => getComputedStyle(el).backgroundColor);
            assert.notEqual(fill, 'rgba(0, 0, 0, 0)', 'the checkbox must have its own background');
            await check.hover();
            await label.evaluate(async el => Promise.all(el.getAnimations().map(animation => animation.finished.catch(() => {}))));
            assert.notEqual(await label.evaluate(el => getComputedStyle(el).backgroundColor), fill);
        }
        await check.check();
        assert.equal(await show.isEnabled(), false);
        await main.getByLabel(sea.title + ' 비교 선택').check();
        await stays(title, first, 'selected race');
        await stays(exit, toggle, 'exit');
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
        await show.click();
        await page.getByRole('dialog').getByRole('button', { name: '닫기' }).click();
        await exit.click();
        await enter.waitFor();
        assert.equal(new URL(page.url()).search, '?period=all');
        assert.equal(await main.getByRole('checkbox', { name: /비교 선택/ }).count(), 0);
    }
});

test('the comparison checkbox clears the deadline on narrow phones without moving the race', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const [search, comparison] = await Promise.all(['', '&compare=1'].map(async compare => {
        const page = await browser.newPage();
        await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
            ? route.continue() : route.abort());
        await page.goto(server.baseUrl + '/races?name=마감' + compare);
        await page.evaluate(() => document.fonts.ready);
        return page;
    }));
    const measure = async (page, race, text) => {
        const item = page.getByRole('main').getByRole('listitem').filter({ hasText: race.title });
        const row = await item.boundingBox();
        const title = await item.getByText(race.title, { exact: true }).boundingBox();
        const deadline = await item.getByText(text, { exact: true }).boundingBox();
        const end = deadline.x + deadline.width;
        return { item, end, room: row.x + row.width - end, title: title.y - row.y };
    };
    // The widths that bring a deadline up to the checkbox depend on its length and the installed font.
    for (let width = 280; width <= 360; width += 2) {
        for (const page of [search, comparison]) await page.setViewportSize({ width, height: 800 });
        for (const [race, text] of [[closing, '마감 D-3'], [distant, '마감 D-125']]) {
            const at = text + ' at ' + width;
            const before = await measure(search, race, text);
            const after = await measure(comparison, race, text);
            const target = await after.item.locator('label').boundingBox();
            assert.ok(after.end <= target.x, at + ' runs ' + (after.end - target.x).toFixed(1) + 'px under the checkbox');
            assert.ok(target.width >= 44 && target.height >= 44, 'keep the touch target at ' + width);
            // Moving a deadline that fits beside the checkbox to a second line would push the race down.
            if (before.room >= 47) assert.ok(Math.abs(after.title - before.title) < 1, 'the race moved with ' + at);
        }
    }
});

test('search comparison keeps the selection count and actions on screen while scrolling', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 1172, height: 500 }, reducedMotion: 'reduce' });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/races?compare=1');
    const main = page.getByRole('main');
    for (const race of [spring, sea]) await main.getByLabel(race.title + ' 비교 선택').check();
    const controls = {
        count: main.getByText('2개 선택', { exact: true }),
        table: main.getByRole('button', { name: '비교표 보기' }),
        exit: main.getByRole('link', { name: '비교 종료' }),
    };
    for (const width of [1172, 390]) {
        await page.setViewportSize({ width, height: 500 });
        await page.evaluate(async () => {
            window.scrollTo(0, 300);
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        });
        assert.equal(await page.evaluate(() => window.scrollY), 300);
        const nav = await page.getByRole('banner').boundingBox();
        for (const [name, control] of Object.entries(controls)) {
            const box = await control.boundingBox();
            assert.ok(box.y >= nav.y + nav.height && box.y + box.height <= 500, name + ' scrolled away at ' + width);
        }
    }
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
        const logo = await page.getByRole('banner').getByRole('link', { name: '엔듀로허브 홈' }).boundingBox();
        const box = await panel.boundingBox();
        const top = (await title.boundingBox()).y - box.y;
        const button = await action.boundingBox();
        const bottom = box.y + box.height - button.y - button.height;
        assert.ok(Math.abs(box.x - logo.x) < 1, 'header alignment at ' + width);
        assert.ok(top >= 32 && Math.abs(top - bottom) < 1, 'balanced padding at ' + width);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    }
});

test('saved race shows a calendar date and one deadline before the guest storage notice', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    const race = { ...spring, title: '2027 인천k-마라톤', raceDate: '2027-04-11', region: '인천', daysUntilRegistrationEnd: 6,
        distances: ['42.195km', '10km', '5km'].map((name, i) => ({ name, fee: i === 0 ? 60000 : 40000 })) };
    await page.route('**/api/v1/races/favorites/preview/', route =>
        route.fulfill({ json: { results: [race], aliases: {}, missing: [] } }));
    await page.addInitScript(key => localStorage.setItem(key, '[1]'), GUEST_FAVORITES_KEY);
    await page.goto(server.baseUrl + '/mypage/favorites');
    const link = page.getByRole('link', { name: new RegExp(race.title) });
    const remove = page.getByRole('button', { name: race.title + ' 브라우저에서 삭제' });
    await remove.waitFor();
    await page.evaluate(() => document.fonts.ready);
    for (const width of [1440, 1024, 701, 700, 390, 320]) {
        await page.setViewportSize({ width, height: 800 });
        const date = link.locator('time');
        const when = await date.boundingBox();
        const title = await link.getByText(race.title, { exact: true }).boundingBox();
        const button = await remove.boundingBox();
        const row = await link.boundingBox();
        assert.ok(when.x + when.width + 16 <= title.x || when.y + when.height < title.y,
            'separate the date from the race name at ' + width);
        assert.equal(await date.getAttribute('datetime'), race.raceDate);
        const status = link.getByText('마감 임박', { exact: true });
        const deadline = link.getByText('마감 D-6', { exact: true });
        for (const label of [status, deadline]) assert.equal(await label.count(), 1);
        if (width <= 700) {
            const center = box => box.y + box.height / 2;
            for (const label of [status, deadline]) {
                const badge = await label.boundingBox();
                assert.ok(Math.abs(center(when) - center(badge)) < 2, 'date and status share a line at ' + width);
                assert.ok(when.x + when.width < badge.x && badge.x + badge.width < button.x);
                assert.ok(badge.y + badge.height < title.y);
            }
            assert.equal(await date.innerText(), '2027.04.11 (일)');
            assert.ok(when.height < title.height, 'date stays smaller than the race title');
        } else {
            assert.match(await date.innerText(), /2027년 4월\s*11\s*일요일/);
            const day = await date.getByText('11', { exact: true }).boundingBox();
            assert.ok(day.height <= title.height, 'day number should not tower over the race name at ' + width);
            assert.ok(row.height <= 116, 'keep a single-title desktop row compact at ' + width);
        }
        // "접수 마감 D-6" would read as closed while registration is still open.
        assert.doesNotMatch(await link.innerText(), /접수 마감/);
        assert.match(await link.innerText(), /참가비 40,000원부터/);
        const note = await page.getByText(/이 브라우저에만 저장됩니다/).first().boundingBox();
        assert.ok(note.y > row.y + row.height, 'storage help comes after favorites at ' + width);
        assert.ok(button.x >= row.x + row.width);
        assert.ok(button.width >= 44 && button.height >= 44);
        const courses = link.getByText('42.195km · 10km · 5km', { exact: true });
        assert.equal(await courses.count(), 1, 'group the courses separately from region and sport');
        const lines = await courses.evaluate(el => el.offsetHeight / parseFloat(getComputedStyle(el).lineHeight));
        assert.ok(lines < 1.1, 'keep the short course list together at ' + width);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    }
    await remove.click();
    await page.getByRole('heading', { name: '아직 저장한 대회가 없습니다' }).waitFor();
});

test('favorites toggle comparison in place without moving the first race', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage();
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.route('**/api/v1/races/favorites/preview/', route =>
        route.fulfill({ json: { results: [spring, sea, trail], aliases: {}, missing: [] } }));
    await page.addInitScript(key => localStorage.setItem(key, '[1,2,3]'), GUEST_FAVORITES_KEY);
    await page.goto(server.baseUrl + '/mypage/favorites');
    const main = page.getByRole('main');
    const enter = main.getByRole('link', { name: '대회 비교', exact: true });
    const exit = main.getByRole('link', { name: '비교 종료' });
    const title = main.getByText(spring.title, { exact: true });
    const show = main.getByRole('button', { name: '비교표 보기' });
    await enter.waitFor();
    await page.evaluate(() => document.fonts.ready);
    for (const width of [1172, 390, 320]) {
        await page.setViewportSize({ width, height: 800 });
        const before = await enter.boundingBox();
        const first = await title.boundingBox();
        await enter.click();
        await exit.waitFor();
        const after = await exit.boundingBox();
        assert.ok(Math.abs(before.x - after.x) < 1 && Math.abs(before.y - after.y) < 1,
            'keep the compare toggle in place at ' + width);
        const next = await title.boundingBox();
        assert.ok(Math.abs(first.x - next.x) < 1 && Math.abs(first.y - next.y) < 1,
            'keep the first race in place at ' + width);
        assert.equal(await main.getByRole('link', { name: '검색에서 추가' }).count(), 1);
        const check = main.getByLabel(spring.title + ' 비교 선택');
        assert.equal(await check.isChecked(), false);
        await check.check();
        assert.equal(await show.isEnabled(), false);
        await main.getByLabel(sea.title + ' 비교 선택').check();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
        await show.click();
        const dialog = page.getByRole('dialog', { name: '대회 비교표' });
        await dialog.getByRole('button', { name: '닫기' }).click();
        await exit.click();
        await enter.waitFor();
        assert.equal(await main.getByRole('checkbox').count(), 0);
        assert.equal(await main.getByRole('button', { name: /브라우저에서 삭제/ }).count(), 3);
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

test('shared URL renders the exact courses in order and uses the viewer’s own saved state', async () => {
    const before = server.requests.length;
    const publicTable = await html(sharedPath);
    assert.match(publicTable, /noindex, follow/);
    assert.ok(publicTable.includes('https://www.endurohub.kr' + sharedPath));
    assert.match(publicTable, /바다 수영[\s\S]*봄 마라톤/);
    assert.match(publicTable, /15,000원[\s\S]*45,000원/);
    assert.match(publicTable, /링크 복사/);
    assert.match(publicTable, /이 브라우저에 저장/);
    assert.doesNotMatch(publicTable, /관심 대회에 저장됨/);
    const member = await html(sharedPath, true);
    assert.match(member, /관심 대회에 저장됨/);
    const calls = server.requests.slice(before).filter(r => r.path.startsWith('/api/v1/races/'));
    assert.deepEqual(calls.map(r => r.token), ['', 'personal']);
    assert.ok(calls.every(r => r.path === '/api/v1/races/favorites/preview/'));
});

test('shared comparison lists every reviewed price for just the chosen distance', async () => {
    const fees = async course => {
        const table = await html(comparisonPath([{ race: regional, course }, { race: spring, course: 0 }]));
        return table.split('>참가비</th>')[1].split('</td>')[0].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    };
    const five = await fees(1);
    assert.match(five, /금산군민 15,000원/);
    assert.match(five, /타지역 40,000원/);
    assert.doesNotMatch(five, /50,000원/);
    assert.equal(await fees(0), '50,000원');
});

test('partial prices link to their condition and pending races disclose no prices', async () => {
    const table = await html(comparisonPath([{ race: partial, course: 1 }, { race: pending, course: 1 }]));
    const [limited, held] = table.split('>참가비</th>')[1].split('</td>');
    assert.match(limited, /15,000원부터/);
    assert.match(limited, /최저가는 금산군민 5km 기준/);
    assert.match(limited, /href="\/races\/partial"/);
    assert.match(held, /확인 필요/);
    assert.doesNotMatch(held, /15,000|40,000|금산군민/);
});

test('conditional prices follow course changes in the dialog and the shared comparison', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/races?compare=1&name=요금', { waitUntil: 'networkidle' });
    const races = [regional, tickets, trail];
    for (const race of races) await page.getByLabel(race.title + ' 비교 선택').check();
    await page.getByRole('button', { name: '비교표 보기' }).click();
    await page.getByLabel(regional.title + ' 코스').selectOption('1');
    const table = page.getByRole('region', { name: '코스별 비교' });
    const fees = table.locator('.fee');
    const verify = async () => {
        assert.match(await fees.nth(0).innerText(), /금산군민\s*15,000원\s*5km 타지역\s*40,000원/);
        assert.match(await fees.nth(1).innerText(), /당일권\s*50,000원\s*숙박 포함\s*70,000원/);
        for (const width of [320, 390, 1280]) {
            await page.setViewportSize({ width, height: 844 });
            assert.ok(await table.evaluate(el => el.scrollWidth <= el.clientWidth), String(width));
            assert.ok(await fees.locator('dd').evaluateAll(values => values.every(value => {
                const range = document.createRange();
                range.selectNodeContents(value);
                return range.getClientRects().length === 1;
            })), 'each price fits on one line at ' + width);
        }
        await page.getByLabel(regional.title + ' 코스').selectOption('0');
        assert.equal(await fees.nth(0).innerText(), '50,000원');
        await page.getByLabel(tickets.title + ' 코스').selectOption('1');
        assert.match(await fees.nth(1).innerText(), /^주민 한정\s*무료$/);
    };
    await verify();
    const path = comparisonPath(races.map(race => ({ race, course: race === regional ? 1 : 0 })));
    await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    await verify();

    const pair = comparisonPath([{ race: regional, course: 1 }, { race: tickets, course: 0 }]);
    await page.goto(server.baseUrl + pair, { waitUntil: 'networkidle' });
    await verify();
});

test('invalid, deleted, changed and unavailable comparison data have distinct recovery paths', async () => {
    const before = server.requests.length;
    assert.match(await html('/races/compare/1-1'), /비교표 링크를 확인/);
    assert.ok(!server.requests.slice(before).some(r => r.path.startsWith('/api/v1/races/')));
    assert.match(await html(sharedPath + '-77'), /남은 두 대회/);
    assert.match(await html('/races/compare/2-77'), /대회 추가/);
    assert.match(await html('/races/compare/2-500'), /다시 시도/);
    const outdated = await html('/races/compare/1.1.dead-2.0.dead');
    assert.match(outdated, /코스 정보가 변경/);
    assert.doesNotMatch(outdated, /링크 복사|45,000원/);
});

test('copy from the comparison dialog, reopen in a fresh browser and share an edited course', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const freshPage = async () => {
        const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
        await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
            ? route.continue() : route.abort());
        await page.addInitScript(() => {
            Object.defineProperty(navigator, 'clipboard', { value: {
                writeText: async text => { window.copied = text; },
            } });
            navigator.share = async data => { window.shared = data.url; };
        });
        return page;
    };
    const sender = await freshPage();
    await sender.goto(server.baseUrl + '/races?compare=1');
    await sender.getByLabel('바다 수영 비교 선택').check();
    await sender.getByLabel('봄 마라톤 비교 선택').check();
    await sender.getByRole('button', { name: '비교표 보기' }).click();
    await sender.getByLabel('봄 마라톤 코스').selectOption('1');
    await sender.getByRole('button', { name: '링크 복사' }).click();
    const link = await sender.evaluate(() => window.copied);
    assert.equal(link, server.baseUrl + sharedPath);
    const receiver = await freshPage();
    await receiver.goto(link);
    await receiver.reload();
    await receiver.getByRole('button', { name: '공유하기' }).waitFor();
    assert.equal(await receiver.getByLabel('봄 마라톤 코스').inputValue(), '1');
    await receiver.getByLabel('봄 마라톤 코스').selectOption('0');
    await receiver.getByRole('button', { name: '공유하기' }).click();
    assert.equal(await receiver.evaluate(() => window.shared),
        server.baseUrl + comparisonPath([{ race: sea, course: 0 }, { race: spring, course: 0 }]));
    await receiver.getByRole('link', { name: '대회 변경' }).click();
    await receiver.getByText('2개 선택', { exact: true }).waitFor();
    assert.ok(await receiver.getByLabel('바다 수영 비교 선택').isChecked());
});

test('all three mobile fees stay fully readable in the dialog and the shared table', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 360, height: 800 }, isMobile: true, hasTouch: true });
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.goto(server.baseUrl + '/races?compare=1');
    for (const race of [spring, trail, sea]) await page.getByLabel(race.title + ' 비교 선택').check();
    await page.getByRole('button', { name: '비교표 보기' }).tap();

    const checkFees = async () => {
        const table = page.getByRole('region', { name: '코스별 비교' });
        const fees = table.locator('.fee');
        await fees.first().waitFor();
        for (const width of [320, 360, 390]) {
            await page.setViewportSize({ width, height: 800 });
            assert.deepEqual(await fees.allTextContents(), ['무료', '128,000원', '15,000원']);
            assert.ok(await table.evaluate(node => {
                // Simulate the old failure: scrolling to the end obscured the first digits
                // of the middle fee underneath a sticky label.
                node.scrollLeft = node.scrollWidth;
                if (node.scrollWidth > node.clientWidth) return false;
                const titles = node.querySelectorAll('thead th:not(:first-child)');
                return Array.from(node.querySelectorAll('.fee')).every((cell, i) => {
                    const header = titles[i].getBoundingClientRect();
                    const bounds = cell.getBoundingClientRect();
                    if (Math.abs(header.x - bounds.x) > 1 || Math.abs(header.width - bounds.width) > 1) return false;
                    const range = document.createRange();
                    range.selectNodeContents(cell);
                    const rect = range.getBoundingClientRect();
                    const y = rect.top + rect.height / 2;
                    return range.getClientRects().length === 1 && [rect.left + 1, rect.right - 1]
                        .every(x => document.elementFromPoint(x, y) === cell);
                });
            }), 'fee digits fit without horizontal scrolling or overlays at ' + width);
        }
        await page.getByLabel(trail.title + ' 코스').selectOption('1');
        assert.equal(await fees.nth(1).innerText(), '미확인');
    };
    await checkFees();
    const path = comparisonPath([spring, trail, sea].map(race => ({ race, course: 0 })));
    await page.goto(server.baseUrl + path);
    await checkFees();
});
