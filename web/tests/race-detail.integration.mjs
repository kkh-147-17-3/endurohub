import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const distances = [
    { name: '21.0975km', distanceMeter: 21098, fee: 50000 },
    { name: '10km', distanceMeter: 10000, fee: 50000 },
    { name: '5km', distanceMeter: 5000, fee: 50000 },
];
const archive = {
    id: 1, title: '제23회 한강시민마라톤', sport: 'running', sportLabel: '마라톤',
    raceDate: '2026-12-05', status: 'finished', region: '서울', startTime: '09:00:00',
    location: '여의도 물빛무대 앞 광장', address: '서울특별시 영등포구 여의서로 62',
    latitude: 37.5318647, longitude: 126.9232253, officialUrl: 'https://example.org/',
    registrationStart: '2026-08-01', registrationEnd: '2026-11-16',
    distances, entryFee: [{ fee: '50,000원' }], organizer: '(사)대한생활체육회',
    description: '제23회 한강시민마라톤대회가 여의도 한강공원 물빛무대 앞 광장에서 개최됩니다. 많은 참여 바랍니다.',
    giveaways: ['초경량 러닝 조끼', '배번호 안에 동봉되는 기념증지(기록증지)', '메달', '참가 한장 기념품', '모바일기록증'],
};
const cases = {
    archive,
    announced: {},
    narrow: { title: '제23회 한강시민마라톤 서울특별시 동호인 및 일반부 챌린지 대회' },
    sparse: { organizer: '', registrationStart: null, registrationEnd: null, description: '', officialUrl: null },
    spent: {},
    open: { status: 'registration_open', raceDate: '2099-02-12' },
    noLink: { status: 'registration_open', raceDate: '2099-02-12', officialUrl: null },
    closed: { status: 'registration_closed', raceDate: '2099-02-12' },
    cancelled: { status: 'cancelled' },
    review: { scheduleUnderReview: true },
    upcoming: { status: 'upcoming', raceDate: '2099-02-12', registrationStart: '2099-01-01', registrationEnd: '2099-01-30' },
    different: { distances: [distances[0], { ...distances[1], fee: 0 }, { ...distances[2], fee: null }], entryFee: [] },
    staggered: { distances: [distances[0], { ...distances[1], startTime: '09:30:00' }] },
    free: { distances: distances.map(d => ({ ...d, fee: 0 })), entryFee: [] },
};

let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path, token }) {
        if (path === '/api/v1/auth/me/' && token) {
            res.end(JSON.stringify({ user: {
                id: 1, nickname: '참가자', email: 'runner@example.invalid', emailVerified: true,
                emailUpdatesOptIn: token !== 'optout', emailRegistrationOpen: token === 'reminders', onboardingCompleted: true,
            } }));
            return true;
        }
        const slug = path.match(/^\/api\/v1\/races\/([\w-]+)\/$/)?.[1];
        if (!Object.hasOwn(cases, slug)) return false;
        const race = { ...archive, ...cases[slug], slug, isFavorited: token === 'reminders' };
        res.end(JSON.stringify({
            race, relatedRaces: [], nearbyRaces: [],
            nextEdition: slug === 'announced' ? {
                ...race, slug: 'next', id: 2, title: '제24회 한강시민마라톤', raceDate: '2099-12-05', status: 'upcoming',
                registrationStart: null, registrationEnd: null,
            } : null,
            editionAlertAvailable: slug !== 'spent' && token !== 'subscribed',
            editionAlertSubscribed: token === 'subscribed',
            reviews: [], reviewStats: { count: 0 }, hasReviewed: token === 'reviewed', seasonRecords: [],
        }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function render(slug, token) {
    const response = await fetch(server.baseUrl + '/races/' + slug, {
        headers: token ? { cookie: 'auth_token=' + token } : {},
    });
    assert.equal(response.status, 200);
    return (await response.text()).split('<main')[1].split('</main>')[0]
        .replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
}
const textOf = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
const hero = html => html.split('id="race-top"')[1].split('</section>')[0];

async function detailPage(t, width, height) {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width, height }, locale: 'ko-KR' });
    page.setDefaultTimeout(5000);
    await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
        ? route.continue() : route.abort());
    return page;
}

test('a long title leaves the review action above mobile navigation even at 320px', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await detailPage(t, 320, 568);
    await page.goto(server.baseUrl + '/races/narrow', { waitUntil: 'networkidle' });
    const review = page.locator('#race-top').getByRole('button', { name: '리뷰와 기록 남기기' });
    assert.ok(await review.evaluate(button => {
        const rect = button.getBoundingClientRect();
        return rect.bottom <= innerHeight && button.contains(document.elementFromPoint(
            rect.left + rect.width / 2, rect.bottom - 5,
        ));
    }), 'the bottom edge of the review action must be unobstructed');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
});

test('guest actions carry the displayed name, the purpose and the exact return anchor to login', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await detailPage(t, 390, 844);
    for (const [slug, label, section, purpose] of [
        ['archive', '리뷰와 기록 남기기', 'reviews', '리뷰와 기록 작성'],
        ['archive', '다음 회차 알림 받기', 'edition-alert', '다음 회차 알림 신청'],
        ['upcoming', '접수 알림 받기', 'registration-alert', '접수 알림 설정'],
    ]) {
        const path = '/races/' + slug;
        await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
        await page.locator('#race-top').getByText(label, { exact: true }).click();
        const back = page.getByRole('link', { name: '대회로 돌아가기' });
        await back.waitFor();
        const target = path + '#' + section;
        assert.equal(new URL(page.url()).searchParams.get('next'), target);
        assert.equal(await back.getAttribute('href'), target);
        assert.equal(await page.locator('main strong').first().textContent(), archive.title, label);
        assert.ok((await page.locator('main').innerText()).includes(purpose));
        await back.click();
        await page.waitForURL(server.baseUrl + target);
        assert.ok(await page.locator('#' + section).isVisible());
    }
});

test('a member can subscribe once, retry a failed cancellation and open the review form separately', {
    skip: !process.env.PLAYWRIGHT_MODULE,
}, async t => {
    const page = await detailPage(t, 390, 844);
    await page.context().addCookies([{ name: 'auth_token', value: 'member', url: server.baseUrl }]);
    const requests = [];
    await page.route('**/api/v1/races/archive/edition-alert/', async route => {
        const method = route.request().method();
        requests.push(method);
        if (requests.length === 2) return route.fulfill({ status: 503, json: { detail: '잠시 후 다시 시도해 주세요.' } });
        await route.fulfill({ json: { subscribed: method === 'PUT' } });
    });
    await page.goto(server.baseUrl + '/races/archive', { waitUntil: 'networkidle' });
    const panel = page.locator('#edition-alert');
    const join = panel.getByRole('button', { name: '다음 회차 알림 받기' });
    const leave = panel.getByRole('button', { name: '다음 회차 알림 해지' });
    await join.evaluate(button => { button.click(); button.click(); });
    await leave.waitFor();
    assert.deepEqual(requests, ['PUT']);
    assert.match(await panel.getByRole('status').innerText(), /신청 완료/);
    await leave.click();
    await panel.getByRole('alert').waitFor();
    assert.ok(await leave.isEnabled());
    await leave.click();
    await join.waitFor();
    assert.equal(await panel.getByRole('alert').count(), 0);
    assert.match(await panel.getByRole('status').innerText(), /해지했어요/);
    assert.deepEqual(requests, ['PUT', 'DELETE', 'DELETE']);
    await page.locator('#race-top').getByRole('button', { name: '리뷰와 기록 남기기' }).click();
    await page.getByRole('dialog').waitFor();
    assert.ok((await page.getByRole('dialog').innerText()).includes(archive.title));
});

test('a sparse archive hides the empty basics panel without dropping its recovery anchor', async () => {
    const html = await render('sparse');
    assert.match(html, /id="overview"[^>]*\bhidden\b/);
    assert.match(textOf(hero(html)), /전 코스 50,000원/);
    assert.doesNotMatch(await render('archive'), /id="overview"[^>]*\bhidden\b/);
});

test('login preserves race context and intent without borrowing unrelated return URLs', async () => {
    const login = async next => {
        const res = await fetch(server.baseUrl + '/auth/login?' + new URLSearchParams({ next }));
        assert.equal(res.status, 200);
        return (await res.text()).split('<body')[1].split('</body>')[0].replace(/<!--[\s\S]*?-->/g, '');
    };
    const path = '/races/' + encodeURIComponent('제23회-한강시민마라톤');
    for (const [section, action] of [['reviews', '리뷰와 기록 작성'], ['edition-alert', '다음 회차 알림 신청'], ['registration-alert', '접수 알림 설정']]) {
        const html = await login(path + '#' + section);
        assert.match(textOf(html), /제23회 한강시민마라톤/);
        assert.ok(textOf(html).includes(action), action);
        assert.ok(html.includes('href="' + path + '#' + section + '"'));
    }
    for (const next of ['/races/%zz#reviews', '/mypage#reviews', '//other.example/races/bad#reviews']) {
        assert.doesNotMatch(await login(next), /대회로 돌아가기/);
    }
});

test('the per-race alert offers login, consent settings, opt-in or cancellation according to the member', async () => {
    const guest = hero(await render('archive'));
    assert.match(guest, /href="\/auth\/login\?next=%2Fraces%2Farchive%23edition-alert"[^>]*>다음 회차 알림 받기/);
    const consent = hero(await render('archive', 'optout'));
    assert.match(consent, /href="\/mypage#email-settings"[^>]*>이메일 수신 설정/);
    assert.doesNotMatch(consent, /<button[^>]*>다음 회차 알림 받기/);
    const member = hero(await render('archive', 'member'));
    assert.match(member, /<button[^>]*>다음 회차 알림 받기/);
    assert.match(member, /오전 9시.*한 번/);
    const active = hero(await render('archive', 'subscribed'));
    assert.match(active, /<button[^>]*>다음 회차 알림 해지/);
    assert.doesNotMatch(active, /알림 받기/);
    for (const slug of ['open', 'closed', 'review', 'cancelled', 'upcoming', 'spent']) {
        assert.doesNotMatch(hero(await render(slug)), /다음 회차 알림/);
    }
});

test('an existing subscriber can cancel while awaiting delivery without seeing an outdated promise', async () => {
    const announced = hero(await render('announced', 'subscribed'));
    assert.match(announced, /다음 회차 알림 해지/);
    assert.match(announced, /다음 회차가 확인됐어요.*오전 9시/);
    assert.doesNotMatch(announced, /확인되면|알림 받기/);
    assert.match(announced, /href="\/races\/next"/);
});

test('a paused race keeps cancellation available and does not promise a delivery', async () => {
    for (const slug of ['cancelled', 'review']) {
        const top = hero(await render(slug, 'subscribed'));
        assert.match(top, /다음 회차 알림 해지/);
        assert.match(top, /알림 발송이 중단됐어요/);
        assert.doesNotMatch(top, /오전 9시|알림 받기/);
    }
});

test('the registration reminder reflects saved preferences without telling opted-in members to enable them again', async () => {
    const ready = hero(await render('upcoming', 'reminders'));
    assert.match(ready, /접수 시작 알림이 켜져 있어요/);
    assert.match(ready, /관심 대회로 저장했습니다/);
    assert.doesNotMatch(ready, /알림을 켜세요|관심 대회로 저장<\/button>/);
    assert.match(hero(await render('upcoming', 'optout')), /전체 이메일 수신과 접수 시작 알림을 켜세요/);
    assert.match(hero(await render('upcoming', 'member')), /이메일 설정에서 접수 시작 알림을 켜세요/);
});

test('the registration reminder explains the existing bookmark and opt-in rules', async () => {
    const guest = hero(await render('upcoming'));
    assert.match(guest, /href="\/auth\/login\?next=%2Fraces%2Fupcoming%23registration-alert"[^>]*>접수 알림 받기/);
    assert.match(guest, /관심 대회 저장/);
    const member = hero(await render('upcoming', 'member'));
    assert.match(member, /접수 알림 받기/);
    assert.match(member, /관심 대회.*접수 시작.*오전 9시/s);
    assert.match(member, /href="\/mypage#email-settings"/);
    for (const slug of ['open', 'closed', 'archive', 'review', 'cancelled']) {
        assert.doesNotMatch(hero(await render(slug)), /접수 알림 받기/);
    }
});

test('registration actions distinguish open entry, closed alternatives, and uncertain or missing links', async () => {
    const open = hero(await render('open'));
    assert.match(open, /eh-btn--signal[^>]+href="https:\/\/example\.org\/"[^>]*>참가 신청하기 ↗/);
    const closed = hero(await render('closed'));
    assert.match(closed, /eh-btn--signal[^>]+href="\/running"[^>]*>비슷한 대회 찾기/);
    assert.match(closed, /href="https:\/\/example\.org\/".*공식 홈페이지/s);
    for (const slug of ['noLink', 'review', 'cancelled', 'closed']) {
        assert.doesNotMatch(hero(await render(slug)), /참가 신청하기/);
    }
});

test('the archive primary action accepts eligible reviews and routes existing reviewers to their season', async () => {
    const top = hero(await render('archive'));
    assert.match(top, /eh-btn--signal[^>]*>리뷰와 기록 남기기/);
    assert.match(top, /로그인 후 작성/);
    const done = hero(await render('archive', 'reviewed'));
    assert.doesNotMatch(done, /리뷰와 기록 남기기/);
    assert.match(done, /href="\/timeline\?year=2026#season-archive".*내 시즌 기록 보기/s);
    for (const slug of ['cancelled', 'review', 'upcoming']) {
        assert.doesNotMatch(hero(await render(slug)), /리뷰와 기록 남기기/);
    }
});

test('empty review and finish lists share one invitation, keeping both deep links', async () => {
    const community = (await render('archive')).split('id="reviews"')[1].split('id="related"')[0];
    assert.match(community, /참가자 리뷰 및 완주 기록/);
    assert.match(community, /id="records"/);
    assert.match(community, /첫 리뷰.*로그인 후 작성/s);
    assert.equal(community.match(/리뷰와 기록 남기기/g)?.length, 1);
    assert.doesNotMatch(community, /아직 공개된 리뷰|아직 등록된 완주 기록|리뷰 작성하기/);
    const future = await render('upcoming');
    assert.match(future, /대회 마지막 날부터/);
    assert.doesNotMatch(future, /첫 리뷰|리뷰와 기록 남기기/);
});

test('giveaways form one compact accessible list and preserve all item names', async () => {
    const section = (await render('archive')).split('id="includes"')[1].split('</section>')[0];
    assert.match(section, /<ul\b/);
    const items = [...section.matchAll(/<li\b[^>]*>(.*?)<\/li>/gs)].map(([, item]) => textOf(item));
    assert.deepEqual(items, archive.giveaways.map(item => '✓ ' + item));
    assert.equal(section.match(/aria-hidden="true"/g)?.length, archive.giveaways.length);
});

test('the archive labels the old participation notice as historical organizer copy', async () => {
    const html = await render('archive');
    assert.match(textOf(html), /당시 주최 측 안내 제23회 한강시민마라톤대회가.*많은 참여 바랍니다/);
});

test('distinct or partial prices keep the course table and a summary link, including mixed starts', async () => {
    const html = await render('different');
    assert.match(textOf(hero(html)), /종목 하프 \(21\.0975km\) · 10km · 5km.*종목별 참가비 보기/);
    assert.match(hero(html), /href="#courses"/);
    assert.match(textOf(html), /하프 \(21\.0975km\).*50,000원.*10km.*무료.*5km.*미확인/);
    assert.doesNotMatch(textOf(html), /전 코스/);
    const staggered = await render('staggered');
    assert.match(textOf(hero(staggered)), /종목별 출발 시간 보기.*전 코스 50,000원/);
    assert.match(staggered, /id="start-time".*09:30/s);
    assert.equal(textOf(staggered).match(/50,000원/g)?.length, 1);
});

test('equal course fees appear once in the summary and retain the published half distance', async () => {
    const html = await render('archive');
    const summary = textOf(hero(html));
    assert.match(summary, /종목 하프 \(21\.0975km\) · 10km · 5km/);
    assert.match(summary, /참가비 전 코스 50,000원/);
    assert.equal(textOf(html).match(/50,000원/g)?.length, 1);
    assert.doesNotMatch(html, /종목별 참가 안내/);
    assert.equal(html.match(/id="courses"/g)?.length, 1);
    assert.match(textOf(hero(await render('free'))), /전 코스 무료/);
});

test('the first screen identifies a finished race with its date, start, and venue', async () => {
    const html = await render('archive');
    const summary = textOf(hero(html));
    assert.match(summary, /제23회 한강시민마라톤 대회 종료/);
    assert.match(summary, /대회일 2026\.12\.05 \(토\).*09:00.*여의도 물빛무대 앞 광장/);
    assert.doesNotMatch(summary, /지난 대회일/);
    assert.equal(textOf(html).match(/09:00/g)?.length, 1);
    assert.match(html, /id="location".*서울특별시 영등포구 여의서로 62/s);
});
