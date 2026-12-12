import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { kstTodayStr } from '../src/lib/date.ts';
import { startToolsServer } from './support/tools-server.mjs';

const year = Number(kstTodayStr().slice(0, 4));
const race = {
    id: 1, slug: 'river', title: '한강 수영 대회', sport: 'swimming', sportLabel: '수영',
    raceDate: (year - 1) + '-06-07', status: 'finished', isFavorited: true,
    region: '서울', location: '한강', distances: [{ name: '250m', distanceMeter: 250 }]
};
const future = { ...race, slug: 'future', title: '새해 대회', raceDate: (year + 1) + '-03-01', status: 'upcoming' };
const events = [race, future, { ...race, slug: 'cancelled', status: 'cancelled' },
    { ...race, slug: 'unverified', scheduleUnderReview: true }];
let server;

before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        const current = events.find((event) => path === '/api/v1/races/' + event.slug + '/');
        let payload;
        if (current) {
            payload = {
                race: current, relatedRaces: [], relatedPosts: [], reviews: [], reviewStats: { count: 0, average: 0 },
                hasReviewed: false, seasonRecords: current === race ? [
                    { id: 8, courseCode: '250M', courseLabel: '250m', time: '5:00', pace: '2′00″/100m', nickname: '회원' }
                ] : []
            };
        } else if (path === '/api/v1/me/season/') {
            payload = { races: [future], latestYear: year + 2 };
        } else if (path === '/api/v1/me/favorites/races/') {
            payload = { count: 1, results: [future] };
        } else if (path === '/api/v1/me/records/') {
            payload = { records: [
                { id: 2, isLinked: false, distance: '하프', time: '01:45:00', name: '직접 등록' },
                { id: 3, isLinked: true, distance: '10km', time: '00:45:00', name: '시즌 연결 기록' }
            ] };
        } else return false;
        res.end(JSON.stringify(payload));
        return true;
    }});
});
after(async () => { await server?.close(); });

async function memberPage(url) {
    const r = await fetch(server.baseUrl + url, { headers: { cookie: 'auth_token=member' } });
    assert.equal(r.status, 200, url);
    return (await r.text()).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
}

test('email links retain the exact destination through login, and profile shows only directly entered records', async () => {
    const guest = await fetch(server.baseUrl + '/mypage?section=email-settings', { redirect: 'manual' });
    assert.equal(guest.status, 303);
    const login = new URL(guest.headers.get('location'), server.baseUrl);
    assert.equal(login.pathname, '/auth/login');
    assert.equal(login.searchParams.get('next'), '/mypage#email-settings');
    const html = await memberPage('/mypage');
    assert.match(html, /닉네임 변경/);
    assert.match(html, /직접 등록/);
    assert.match(html, /기록 추가/);
    assert.doesNotMatch(html, /시즌 연결 기록/);
});

test('the next season opens directly with future races and no premature finish prompts', async () => {
    const path = '/timeline?year=' + (year + 1);
    assert.ok((await memberPage('/mypage/favorites')).includes('href="' + path + '"'));
    const html = await memberPage(path);
    assert.match(html, /새해 대회/);
    assert.match(html, /참가 예정으로/);
    assert.ok(html.includes((year + 2) + '년 시즌 보기'));
    assert.doesNotMatch(html, /기록 입력/);
});

test('only eligible races allow finishes, and swimming metrics keep the per-100m unit', async () => {
    for (const slug of ['cancelled', 'unverified', 'future']) {
        assert.doesNotMatch(await memberPage('/races/' + slug), /리뷰 작성하기|리뷰와 기록 남기기|시즌에서 기록 남기기/);
    }
    const html = await memberPage('/races/river');
    assert.match(html, /리뷰 작성하기/);
    assert.match(html, /2′00″\/100m/);
    assert.doesNotMatch(html, /100m\/km/);
});
