import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const secret = 'fixture-admin-secret';
const user = { id: 1, nickname: '', email: 'user@example.invalid', emailVerified: true, onboardingCompleted: false };
const favorite = { id: 7, slug: 'saved', title: '저장한 대회', raceDate: '2099-05-01', sport: 'running', status: 'upcoming', distances: [] };
const failures = [
    [401, { detail: 'Authentication credentials were not provided.' }, /다시 로그인해 주세요/],
    [403, { detail: 'You do not have permission.' }, /요청을 처리하지 못했습니다/],
    [429, { success: false, message: '횟수 제한에 도달했습니다.' }, /횟수 제한에 도달했습니다/],
    [500, { error: '서버 점검 중입니다.' }, /서버 점검 중입니다/],
];
let failWrites;
let slowWrite;
let popupSeen;
let popupRequested;
let server;
before(async () => {
    server = await startToolsServer({ adminSecret: secret, respond(req, res, { path, token }) {
        const end = (body, status = 200) => { res.writeHead(status).end(JSON.stringify(body)); return true; };
        if (req.method !== 'GET' && failWrites) { req.resume(); return end(failWrites[1], failWrites[0]); }
        if (req.method === 'POST' && slowWrite) {
            req.resume();
            setTimeout(() => end({ post: { id: 1 } }, 201), 11000);
            return true;
        }
        if (path === '/api/v1/popups/active/') {
            popupSeen = true;
            popupRequested?.();
            return token === '' && server?.popupDown ? end({}, 503) : false;
        }
        if (path === '/api/v1/auth/me/') {
            if (token === 'expired') return end({}, 401);
            if (token === 'outage') return end({}, 503);
            if (token === 'parallel') {
                // Answer only once the popup request arrives, or report that it never did.
                const answer = nickname => { clearTimeout(late); popupRequested = undefined; return end({ user: { ...user, nickname } }); };
                const late = setTimeout(() => answer('순차요청'), 1500);
                if (popupSeen) return answer('동시요청');
                popupRequested = () => answer('동시요청');
                return true;
            }
            return end({ user });
        }
        if (path === '/api/v1/me/favorites/races/') return end({ count: 1, next: null, previous: null, results: [favorite] });
        if (path === '/api/v1/races/') {
            if (req.url.includes('hang')) return true;
            if (req.url.includes('private-query')) { req.socket.destroy(); return true; }
            return end({ count: 0, results: [], applied: {}, filters: { distanceCategories: [] } });
        }
        if (path === '/api/v1/admin/races/missing/') return end({}, 404);
        if (path === '/api/v1/admin/races/broken/') return end({}, 503);
        return false;
    } });
});
beforeEach(() => { failWrites = undefined; slowWrite = false; popupSeen = false; popupRequested = undefined; server.popupDown = false; server.requests.length = 0; });
after(async () => { await server?.close(); });

const submit = (path, fields, json = true) => fetch(server.baseUrl + path, {
    method: 'POST', redirect: 'manual', body: new URLSearchParams(fields),
    headers: { cookie: 'auth_token=member', origin: server.baseUrl, accept: json ? 'application/json' : 'text/html', ...(json && { 'x-sveltekit-action': 'true' }) },
});
const get = (path, cookie = '') => fetch(server.baseUrl + path, { redirect: 'manual', headers: { cookie } });

test('every rejected write is reported as a failure with a readable message', async () => {
    for (const [path, fields] of [
        ['/mypage', { email_updates_opt_in: 'on' }],
        ['/auth/onboarding?/sendEmail', { email: 'a@example.invalid' }],
        ['/auth/onboarding?/verifyEmail', { code: '123456' }],
        ['/auth/onboarding?/setNickname', { nickname: '러너' }],
        ['/auth/onboarding?/complete', { preferred_sports: 'running' }],
        ['/races/river?/review', { rating: '5', comment: '좋은 대회' }],
        ['/posts/create', { title: '제목', content: '본문' }],
        ['/posts/1/edit?token=edit', { title: '제목', content: '본문', edit_token: 'edit' }],
        ['/posts/1?/comment', { content: '댓글' }],
        ['/posts/1?/updateComment', { content: '댓글', comment_id: '2' }],
        ['/posts/1?/deleteComment', { comment_id: '2' }],
        ['/posts/1?/like', {}],
        ['/posts/1?/delete', { password: '1234' }],
        ['/posts/1?/verifyEdit', { password: '1234' }],
    ]) {
        for (const failure of failures) {
            failWrites = failure;
            const result = await (await submit(path, fields)).json();
            assert.equal(result.type, 'failure', `${path} ${failure[0]}`);
            assert.match(result.data, failure[2], `${path} ${failure[0]}`);
        }
    }
});

test('a rejected notification or nickname change is visible without JavaScript', async () => {
    for (const [path, fields] of [['/mypage', { email_updates_opt_in: 'on' }], ['/auth/onboarding?/setNickname', { nickname: '러너' }]]) {
        for (const failure of failures) {
            failWrites = failure;
            const alert = (await (await submit(path, fields, false)).text()).match(/role="alert"[^>]*>([^<]*)/)?.[1];
            assert.match(alert ?? '', failure[2], `${path} ${failure[0]}`);
        }
    }
});

test('an unanswered API request ends with an error page after ten seconds', { timeout: 30000 }, async () => {
    const started = Date.now();
    const response = await fetch(server.baseUrl + '/races?name=hang', { signal: AbortSignal.timeout(15000) });
    assert.equal(response.status, 500);
    assert.ok(Date.now() - started >= 9000);
});

test('a slow upload is not reported as failed while the API is still saving it', { timeout: 30000 }, async () => {
    slowWrite = true;
    const result = await (await submit('/posts/create', { title: '제목', content: '본문' })).json();
    assert.equal(result.type, 'redirect');
});

test('API logs never contain the query string', async () => {
    await get('/races?name=visible-query');
    assert.equal((await get('/races?name=private-query')).status, 500);
    assert.match(server.getLogs(), /\[apiFetch\] FETCH ERROR for GET \/races\//);
    assert.doesNotMatch(server.getLogs(), /(?:visible|private)-query/);
});

test('the layout asks for the account and the popup at the same time', async () => {
    const html = await (await get('/tools/pace-calculator', 'auth_token=parallel')).text();
    assert.match(html, /동시요청/);
});

test('an expired login stays quiet while an outage is logged and the page still renders', async () => {
    const before = server.getLogs();
    assert.equal((await get('/tools/pace-calculator', 'auth_token=expired')).status, 200);
    assert.equal(server.getLogs(), before);
    assert.equal((await get('/tools/pace-calculator', 'auth_token=outage')).status, 200);
    assert.match(server.getLogs(), /\[layout\] \/auth\/me\//);
    server.popupDown = true;
    assert.equal((await get('/tools/pace-calculator')).status, 200);
    assert.match(server.getLogs(), /\[layout\] \/popups\/active\//);
});

test('saved races report an outage instead of an empty list', async () => {
    assert.equal((await get('/mypage/favorites', 'auth_token=outage')).status, 503);
    assert.equal((await get('/mypage/favorites', 'auth_token=expired')).status, 200);
    assert.equal((await get('/mypage/favorites')).status, 200);
    assert.match(await (await get('/mypage/favorites', 'auth_token=member')).text(), /저장한 대회/);
});

test('only a missing admin race is a 404', async () => {
    const cookie = `admin_token=${secret}`;
    const missing = await get('/admin/races/missing', cookie);
    assert.equal(missing.status, 404);
    assert.equal((await get('/admin/races/broken', cookie)).status, 503);
});
