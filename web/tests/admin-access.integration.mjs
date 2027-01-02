import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const secret = 'fixture-admin-secret';
// SvelteKit skips the layout loads when the client marks only the page as stale.
const pageOnly = 'x-sveltekit-invalidated=001';
let server;
before(async () => {
    server = await startToolsServer({ adminSecret: secret, respond(req, res, { path }) {
        if (path === '/api/v1/admin/races/') {
            res.end(JSON.stringify({ races: [{ id: 1, slug: 'fixture', title: 'ADMIN-ONLY', sport: 'running' }], total: 1, page: 1, perPage: 50 }));
        } else if (path === '/api/v1/sitemap/') res.end(JSON.stringify({ races: [] }));
        else return false;
        return true;
    } });
});
beforeEach(() => { server.requests.length = 0; });
after(async () => { await server?.close(); });

const get = (path, admin = false) => fetch(server.baseUrl + path, {
    redirect: 'manual', headers: admin ? { cookie: `admin_token=${secret}` } : {},
});
const usedSecret = () => server.requests.filter(request => request.token === secret).map(request => request.path);

test('visitors never receive admin data or trigger an admin API call', async () => {
    for (const path of ['/admin/races', '/admin/races/__data.json', `/admin/races/__data.json?${pageOnly}`,
        `/admin/races/fixture/__data.json?${pageOnly}`, `/admin/races/..%2F..%2Fsitemap/__data.json?${pageOnly}`]) {
        const response = await get(path);
        const body = await response.text();
        assert.doesNotMatch(body, /ADMIN-ONLY/, path);
        assert.match(response.headers.get('location') ?? body, /\/dj-admin\/login\//, path);
        assert.deepEqual(usedSecret(), [], path);
    }
});

test('visitors get 403 from the admin write endpoints', async () => {
    const response = await fetch(server.baseUrl + '/admin/api/races/fixture', {
        method: 'PATCH', body: '{}', headers: { 'content-type': 'application/json' },
    });
    assert.equal(response.status, 403);
    assert.deepEqual(usedSecret(), []);
});

test('an administrator can still open the race list', async () => {
    const response = await get('/admin/races', true);
    assert.equal(response.status, 200);
    assert.match(await response.text(), /ADMIN-ONLY/);
});

test('an admin race slug cannot redirect the token to another API path', async () => {
    await get('/admin/races/..%2F..%2Fsitemap', true);
    await fetch(server.baseUrl + '/admin/api/races/..%2F..%2Fsitemap', {
        method: 'PATCH', body: '{}', headers: { cookie: `admin_token=${secret}`, 'content-type': 'application/json' },
    });
    await fetch(server.baseUrl + '/admin/api/races/..%2F..%2F..%2Fsitemap/images', {
        method: 'PUT', body: '{}', headers: { cookie: `admin_token=${secret}`, 'content-type': 'application/json' },
    });
    const paths = usedSecret();
    assert.equal(paths.length, 3);
    for (const path of paths) assert.match(path, /^\/api\/v1\/admin\/races\/[^/]+\/(images\/)?$/);
});
