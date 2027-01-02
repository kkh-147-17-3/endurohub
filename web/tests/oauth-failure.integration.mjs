import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

let answer;
let server;
before(async () => {
    server = await startToolsServer({ respond(_req, res, { path }) {
        if (path !== '/api/v1/auth/google/callback/') return false;
        answer(res);
        return true;
    } });
});
after(async () => { await server?.close(); });

test('an API failure during the callback keeps the login error page instead of a generic error', async () => {
    for (const fail of [
        res => res.writeHead(500).end('<h1>Server Error</h1>'),
        res => res.writeHead(404).end('{}'),
        res => res.writeHead(403).end(JSON.stringify({ detail: 'Forbidden' })),
    ]) {
        answer = fail;
        const response = await fetch(server.baseUrl + '/auth/google/callback?code=code&state=state', {
            redirect: 'manual', headers: { cookie: 'eh_oauth_state=google%3Astate' },
        });
        assert.equal(response.status, 200);
        assert.match(await response.text(), /Google 로그인이 중단되었습니다/);
        assert.ok(!response.headers.getSetCookie().some(value => value.startsWith('auth_token=')));
    }
});
