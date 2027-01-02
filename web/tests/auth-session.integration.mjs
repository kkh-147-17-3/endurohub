import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const hosts = {
    kakao: 'https://kauth.kakao.com/oauth/authorize?client_id=x',
    naver: 'https://nid.naver.com/oauth2.0/authorize?client_id=x&state=from-api',
    google: 'https://accounts.google.com/o/oauth2/v2/auth?client_id=x'
};
let server, calls;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        const [, provider, action] = /^\/api\/v1\/auth\/(\w+)\/(?:(\w+)\/)?$/.exec(path) ?? [];
        if (provider === 'logout') {
            calls.push({ path, auth: req.headers.authorization });
            res.statusCode = calls.fail ? 500 : 200;
            res.end('{"success":true}');
            return true;
        }
        if (!hosts[provider]) return false;
        if (action === 'login') { res.end(JSON.stringify({ authorizeUrl: hosts[provider] })); return true; }
        calls.push({ path });
        res.end(JSON.stringify({ pendingToken: 'pending', email: '' }));
        return true;
    } });
});
beforeEach(() => { calls = []; });
after(async () => { await server?.close(); });

const post = (path, body = {}, cookie = '') => fetch(server.baseUrl + path, {
    method: 'POST', redirect: 'manual', body: new URLSearchParams(body),
    headers: { origin: server.baseUrl, accept: 'text/html', cookie }
});
const setCookie = (response, name) => response.headers.getSetCookie().find(value => value.startsWith(name + '='));
const begin = async provider => {
    const response = await post('/auth/login', { provider });
    assert.equal(response.status, 303);
    const cookie = setCookie(response, 'eh_oauth_state');
    assert.ok(cookie, provider);
    return { state: new URL(response.headers.get('location')).searchParams.getAll('state'), cookie };
};
const finish = (provider, state, cookie = '') => fetch(
    `${server.baseUrl}/auth/${provider}/callback?code=c${state === null ? '' : '&state=' + encodeURIComponent(state)}`,
    { redirect: 'manual', headers: { cookie } }
);

test('every provider sign-in carries a fresh state tied to this browser', async () => {
    const seen = new Set();
    for (const provider of ['kakao', 'naver', 'google', 'google']) {
        const { state, cookie } = await begin(provider);
        assert.equal(state.length, 1, provider);
        assert.ok(state[0].length >= 32, provider);
        seen.add(state[0]);
        assert.match(cookie, /HttpOnly/i);
        assert.match(cookie, /SameSite=Lax/i);
        assert.match(cookie, /Path=\/auth(?:;|$)/i);
        assert.match(cookie, /Max-Age=600/i);
    }
    assert.equal(seen.size, 4);
});

test('a callback completes only in the browser that started it and only once', async () => {
    for (const provider of ['kakao', 'naver', 'google']) {
        const { state: [state], cookie } = await begin(provider);
        const pair = cookie.split(';')[0];
        const response = await finish(provider, state, pair);
        assert.equal(response.status, 303, provider);
        assert.equal(response.headers.get('location'), '/auth/onboarding');
        assert.match(setCookie(response, 'eh_oauth_state'), /Max-Age=0/i);
    }
    assert.equal(calls.length, 3);
});

test('a callback with a missing, different or other provider state never reaches the API', async () => {
    const { state: [state], cookie } = await begin('google');
    const pair = cookie.split(';')[0];
    for (const [provider, value, sent] of [
        ['google', state, ''], ['google', null, pair], ['google', '', pair], ['google', state + 'x', pair],
        ['google', null, 'eh_oauth_state='], ['google', '', 'eh_oauth_state='], ['kakao', state, pair]
    ]) {
        const response = await finish(provider, value, sent);
        const html = await response.text();
        assert.equal(response.status, 200);
        assert.match(html, /로그인 요청을 확인할 수 없습니다/);
        assert.match(html, /href="\/auth\/login"/);
        assert.equal(setCookie(response, 'auth_token'), undefined);
    }
    assert.deepEqual(calls, []);
});

test('signing out ends the session on the server and clears every sign-in cookie', async () => {
    for (const fail of [false, true]) {
        calls = []; calls.fail = fail;
        const response = await post('/auth/logout', {}, 'auth_token=session');
        assert.equal(response.status, 303);
        assert.equal(response.headers.get('location'), '/');
        assert.deepEqual(calls.map(call => call.auth), ['Bearer session']);
        for (const [name, path] of [
            ['auth_token', '/'], ['pending_social_token', '/'], ['pending_social_email', '/'],
            ['eh_evt', '/'], ['eh_auth_return', '/auth'], ['eh_oauth_state', '/auth']
        ]) {
            const cookie = setCookie(response, name) ?? '';
            assert.match(cookie, /Max-Age=0/i, name);
            assert.match(cookie, new RegExp(`Path=${path}(?:;|$)`, 'i'), name);
        }
    }
    calls = [];
    assert.equal((await post('/auth/logout')).status, 303);
    assert.deepEqual(calls, []);
});
