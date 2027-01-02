import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const options = { skip: !process.env.PLAYWRIGHT_MODULE };
let server, browser;
const title = '한강 봄맞이 마라톤 첫 참가, 5km와 10km 중 어떤 코스로 도전하면 좋을까요?';
const races = ['한강 봄맞이 마라톤', '금산 마라톤'].map((title, i) => ({
    id: i + 1, slug: 'race-' + i, title, sport: 'running', sportLabel: '마라톤', raceDate: '2027-02-21'
}));

before(async () => {
    if (options.skip) return;
    server = await startToolsServer({ respond(req, res, { path }) {
        const query = new URL(req.url, 'http://fixture.local').searchParams;
        const send = (body) => { res.end(JSON.stringify(body)); return true; };
        if (path === '/api/v1/races/') {
            const sport = query.get('sport');
            if (sport === 'swimming' || sport === 'cycling') {
                const label = sport === 'swimming' ? '3K' : '100K';
                return send({ count: 1, results: [{
                    ...races[0], sport, title: '한강 ' + label, status: 'registration_open',
                    distances: [{ name: label }, { name: label + ' 챌린지' }], daysUntilRegistrationEnd: 2
                }] });
            }
            return send({ count: 208, results: [
                ...races, { ...races[0], id: 3, slug: 'solo', title: '단독 대회', raceDate: '2027-02-22' }
            ], filters: { regions: [], sports: [], distanceCategories: {} },
            applied: { sport: [], status: [], region: [], distanceCategory: [] }, next: '?page=6', previous: '?page=4' });
        }
        if (path === '/api/v1/notices/') {
            const news = { id: 2, title: '교통 통제 구간', category: 'racenews', date: '2026·12·20' };
            return send({ counts: { all: 2, notice: 1, racenews: 1, event: 0 }, data: [
                ...(!query.has('tab') ? [{ ...news, id: 1, title: '참가 안내', category: 'notice', pinned: true }] : []),
                news
            ] });
        }
        if (path === '/api/v1/posts/') return send({
            search: query.get('search'), results: [], count: 0, sidebar: { popularPosts: [], upcomingRaces: [] }
        });
        if (path === '/api/v1/posts/races/') return send({ races });
        if (path === '/api/v1/posts/1/') return send({ post: {
            id: 1, title, nickname: '러너', category: 'question', content: '<p>어디에서 출발할까요?</p>',
            createdAt: '2026-09-10T00:00:00Z', viewCount: 1, likeCount: 0, commentCount: 0, comments: [],
            imageSrcs: [], images: [], taggedRaces: races
        }, sidebar: { popularPosts: [], upcomingRaces: [], sameRacePosts: [] } });
        return false;
    } });
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
});
after(async () => {
    await browser?.close();
    await server?.close();
});

async function open(t, path, width = 320, cookies = {}) {
    const page = await browser.newPage({ viewport: { width, height: 740 }, reducedMotion: 'reduce', colorScheme: 'dark' });
    t.after(() => page.close());
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    await page.context().addCookies(Object.entries(cookies).map(([name, value]) => ({ name, value, url: server.baseUrl })));
    const response = await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
    assert.equal(response.status(), 200, server.getLogs());
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), path);
    return page;
}

test('sport distances use km without changing race or course names', options, async t => {
    for (const [sport, km] of [['swimming', '3'], ['cycling', '100']]) {
        const page = await open(t, '/' + sport);
        const race = page.locator('.schedule .race-row').first();
        assert.equal(await race.locator('.row-name').innerText(), '한강 ' + km + 'K');
        const distances = await race.locator('.row-details').first().innerText();
        assert.ok(distances.includes(km + 'km'));
        assert.ok(distances.includes(km + 'K 챌린지'));
        assert.match(await race.locator('.row-status').innerText(), /마감 임박\s+마감 D-2/);
    }
});

test('a single race carries its date and the mobile pager keeps the period on page six', options, async t => {
    const page = await open(t, '/races?period=all&page=5');
    const solo = page.locator('a[href="/races/solo"]');
    assert.equal(await solo.locator('time[datetime="2027-02-22"]').count(), 1);
    assert.equal(await page.locator('.day-heading').count(), 1);
    assert.match(await page.locator('.day-count').innerText(), /2개 대회/);
    const pager = page.locator('.pager');
    assert.match(await pager.innerText(), /5\s*\/\s*11/);
    assert.ok((await pager.boundingBox()).height <= 48);
    const links = pager.locator('a:visible');
    assert.equal(await links.count(), 2);
    await links.last().click();
    await page.waitForURL(url => url.searchParams.get('page') === '6' && url.searchParams.get('period') === 'all');
});

test('the predictor links from its results and tool navigation uses the same VDOT name', options, async t => {
    const page = await open(t, '/tools/race-predictor');
    const result = page.locator('section[aria-labelledby="prediction-result"]');
    assert.equal(await result.getByRole('link', { name: '구간표 만들기' }).getAttribute('href'), '/tools/race-plan');
    assert.equal(await result.getByRole('button', { name: /페이스 계산 보기/ }).count(), 4);
    const links = await page.locator('a[href="/tools/vo2max"]').allInnerTexts();
    // The guide link also includes a description on the following line.
    assert.ok(links.length >= 2 && links.every(label => label.split('\n')[0].trim() === 'VDOT 계산기'));
});

test('a long community query wraps and has one clear action', options, async t => {
    const page = await open(t, '/community?search=' + 'SeoulInternationalMarathon'.repeat(3));
    const clear = page.getByRole('button', { name: /검색 지우기/ });
    assert.equal(await clear.count(), 1);
    await clear.click();
    await page.waitForURL(server.baseUrl + '/community');
    assert.equal(await page.getByRole('searchbox', { name: '게시글 검색' }).inputValue(), '');
});

test('post text precedes the linked races and its classification appears once', options, async t => {
    const page = await open(t, '/posts/1');
    const content = await page.locator('.post-detail').innerText();
    assert.equal(content.match(/Q&A/g)?.length, 1);
    assert.match(content, /어디에서 출발할까요[\s\S]*금산 마라톤/);
    assert.equal(await page.locator('article.reading a[href^="/races/"]').count(), 2);
});

test('both mobile editors keep the first toolbar to one row and expand a long single-line title', options, async t => {
    for (const path of ['/posts/create', '/posts/1/edit?token=fixture']) {
        const page = await open(t, path);
        const heading = page.locator('#title');
        if (path.includes('edit')) assert.equal(await heading.inputValue(), title);
        await heading.fill('짧은 제목');
        const short = await heading.boundingBox();
        await heading.fill('대'.repeat(100));
        const long = await heading.boundingBox();
        assert.ok(long.height > short.height && long.height <= short.height + 30);
        assert.equal(await heading.evaluate(field =>
            field.clientHeight / parseFloat(getComputedStyle(field).lineHeight)), 2);
        await heading.fill('한강\n마라톤');
        assert.doesNotMatch(await heading.inputValue(), /\n/);
        const toolbar = page.getByRole('group', { name: '글 서식' });
        await toolbar.waitFor();
        const rows = await toolbar.locator('button:visible').evaluateAll(buttons =>
            new Set(buttons.map(button => Math.round(button.getBoundingClientRect().top))).size);
        assert.equal(rows, 1);
        assert.ok(await toolbar.getByRole('button', { name: '이미지 삽입' }).isVisible());
        assert.equal(await toolbar.getByTitle('제목 2').isVisible(), false);
        await toolbar.getByRole('button', { name: '서식 더보기' }).click();
        assert.ok(await toolbar.getByTitle('제목 2').isVisible());
        await toolbar.getByRole('button', { name: '서식 접기' }).click();
        const editor = page.getByRole('textbox', { name: '글 내용' });
        await editor.focus();
        await page.waitForFunction(() => document.activeElement.getBoundingClientRect().top + 180 < innerHeight);
    }
});

test('notices only show useful categories and the password hint remains available while typing', options, async t => {
    const notice = await open(t, '/notice');
    assert.deepEqual(await notice.locator('.notice-row').first().locator('.tag').allInnerTexts(), ['고정 공지']);
    await notice.goto(server.baseUrl + '/notice?tab=racenews');
    assert.match(await notice.locator('main').innerText(), /교통 통제 구간/);
    assert.equal(await notice.locator('.notice-row .tag').count(), 0);
    const page = await open(t, '/posts/1');
    const nick = page.getByLabel('닉네임', { exact: true });
    const password = page.getByLabel('수정 또는 삭제용 비밀번호');
    const first = await nick.boundingBox();
    assert.ok((await password.boundingBox()).y >= first.y + first.height);
    await password.fill('1234');
    const hint = page.getByText('댓글을 수정하거나 삭제할 때 사용합니다', { exact: false });
    assert.ok(await hint.isVisible());
    assert.equal(await password.getAttribute('aria-describedby'), await hint.getAttribute('id'));
});

test('onboarding keeps required labels by their boxes and optional consent stays optional', options, async t => {
    const page = await open(t, '/auth/onboarding', 390, { pending_social_token: 'fixture' });
    const checks = page.locator('.consents input:not([data-consent-all])');
    assert.deepEqual(await checks.evaluateAll(items => items.map(el => [
        el.labels[0].innerText.trim().slice(0, 2), el.required,
        Math.abs(el.labels[0].querySelector('small').getBoundingClientRect().y - el.getBoundingClientRect().y) < 7
    ])), [['필수', true, true], ['필수', true, true], ['선택', false, true]]);
    await page.locator('input[type=email]').fill('runner@example.invalid');
    const send = page.getByRole('button', { name: '인증 코드 보내기' });
    await checks.nth(0).check();
    assert.equal(await send.isEnabled(), false);
    await checks.nth(1).check();
    assert.ok(await send.isEnabled());
});

test('a profile shows one address with verification and a cancellable nickname change', options, async t => {
    const page = await open(t, '/mypage', 390, { auth_token: 'personal' });
    const profile = page.locator('.identity');
    assert.equal((await page.locator('main').innerText()).match(/test@example\.invalid/g)?.length, 1);
    assert.match(await profile.innerText(), /인증됨/);
    await profile.getByRole('button', { name: '닉네임 변경' }).click();
    await profile.locator('input').fill('취소할 이름');
    await profile.getByRole('button', { name: '취소' }).click();
    assert.match(await profile.innerText(), /도구 테스트/);
});

test('terms contents link all sections below the sticky header, privacy numbers use the readable accent', options, async t => {
    const page = await open(t, '/terms', 390);
    const contents = page.getByRole('navigation', { name: '목차' });
    const links = contents.locator('a');
    assert.equal(await links.count(), 11);
    assert.equal(await links.first().isVisible(), false);
    await contents.locator('summary').click();
    const target = await links.last().getAttribute('href');
    await links.last().click();
    await page.waitForFunction(id => {
        const rect = document.querySelector(id + ' h2').getBoundingClientRect();
        return rect.top >= document.querySelector('.eh-nav').getBoundingClientRect().bottom && rect.bottom < innerHeight - 64;
    }, target);
    await page.goto(server.baseUrl + '/privacy');
    const numbers = page.locator('.toc-num, .sec-num');
    assert.ok(await numbers.count() > 1);
    assert.ok(await numbers.evaluateAll(items => items.every(item => {
        const before = getComputedStyle(item).color;
        item.style.color = 'var(--text-accent)';
        return getComputedStyle(item).color === before;
    })));
});

test('archived event and about pages offer a clear next destination on narrow screens', options, async t => {
    const event = await open(t, '/coffee-coupon-event.html');
    assert.match(await event.locator('main').innerText(), /이벤트가 종료/);
    assert.equal(await event.getByRole('link', { name: '종료 공지 보기' }).getAttribute('href'), '/notice/coffee-coupon-event');
    const about = await open(t, '/about');
    assert.equal(await about.getByRole('link', { name: '월간 일정 보기' }).getAttribute('href'), '/calendar');
    assert.equal(await about.locator('h1 br').count(), 0);
});
