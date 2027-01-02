import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

let server, calls, reply;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (!path.startsWith('/api/v1/auth/pending/email/') && !path.startsWith('/api/v1/auth/email/')) return false;
        let body = '';
        req.on('data', chunk => body += chunk);
        req.on('end', () => {
            calls.push({ path, body: JSON.parse(body), ip: req.headers['x-real-ip'] });
            res.statusCode = reply.status;
            res.end(JSON.stringify(reply.body));
        });
        return true;
    } });
});
beforeEach(() => { calls = []; reply = { status: 200, body: { success: true, message: '', token: 't', user: {} } }; });
after(async () => { await server?.close(); });

const submit = async (action, body, headers = {}) => {
    const response = await fetch(`${server.baseUrl}/auth/onboarding?/${action}`, {
        method: 'POST', body: new URLSearchParams(body), redirect: 'manual',
        headers: { origin: server.baseUrl, accept: 'application/json', 'x-sveltekit-action': 'true',
            cookie: 'pending_social_token=fixture', ...headers }
    });
    return response.json();
};

test('sign-up passes on exactly the agreements the visitor gave', async () => {
    await submit('verifyEmail', { code: '123456', terms_agreed: 'true', privacy_agreed: 'true' });
    await submit('verifyEmail', { code: '123456', terms_agreed: 'true', privacy_agreed: 'false' });
    await submit('verifyEmail', { code: '123456' });
    assert.deepEqual(calls.map(({ body }) => [body.terms_agreed, body.privacy_agreed]),
        [[true, true], [true, false], [false, false]]);
});

test('a refused agreement or staff address is explained on the code screen', async () => {
    for (const [status, key, text] of [[422, 'consent', '모두 동의해야'], [403, 'email', '연결할 수 없습니다']]) {
        reply = { status, body: { errors: { [key]: [text] } } };
        const result = await submit('verifyEmail', { code: '123456' });
        assert.equal(result.type, 'failure');
        assert.ok(result.data.includes(text));
    }
});

test('mail requests carry the address reported by our proxies, never a forged one', async () => {
    const forged = { 'x-forwarded-for': '198.51.100.1' };
    await submit('sendEmail', { email: 'a@example.com' }, { ...forged, 'cf-connecting-ip': '203.0.113.7', 'x-real-ip': '172.18.0.2' });
    await submit('sendEmail', { email: 'a@example.com' }, { ...forged, 'x-real-ip': '203.0.113.9' });
    await submit('sendEmail', { email: 'a@example.com' }, forged);
    await submit('sendEmail', { email: 'a@example.com' }, { cookie: 'auth_token=member', 'cf-connecting-ip': '203.0.113.8' });
    assert.deepEqual(calls.map(call => call.ip), ['203.0.113.7', '203.0.113.9', undefined, '203.0.113.8']);
});

test('the code screen cannot be opened before both agreements', async () => {
    const response = await fetch(server.baseUrl + '/auth/onboarding', { headers: { cookie: 'pending_social_token=fixture; pending_social_email=a%40example.com' } });
    const html = await response.text();
    const button = html.match(/<button[^>]*>\s*이미 받은 코드 입력/)?.[0] ?? '';
    assert.match(button, /\bdisabled\b/);
});
