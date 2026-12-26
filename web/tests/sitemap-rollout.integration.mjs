import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

test('nginx receives only the most recent complete sitemap across API outages', async (t) => {
    const sitemapDir = await mkdtemp(join(tmpdir(), 'enduro-sitemap-'));
    t.after(() => rm(sitemapDir, { recursive: true, force: true }));
    let slug = 'first';
    const server = await startToolsServer({ sitemapDir, respond(req, res, { path }) {
        if (path !== '/api/v1/sitemap/') return false;
        if (!slug) res.writeHead(500).end('unavailable');
        else res.end(JSON.stringify({ calendarMonths: [], races: [{ slug }], posts: [] }));
        return true;
    } });
    t.after(() => server.close());
    const get = () => fetch(server.baseUrl + '/sitemap.xml');
    const snapshot = () => readFile(join(sitemapDir, 'sitemap.xml'), 'utf8');
    const first = await get();
    assert.equal(first.status, 200);
    const xml = await first.text();
    assert.ok(xml.includes('/races/first</loc>'));
    assert.deepEqual(await readdir(sitemapDir), ['sitemap.xml']);
    assert.equal(await snapshot(), xml);
    slug = null;
    assert.ok((await get()).status >= 500);
    assert.equal(await snapshot(), xml);
    slug = 'second';
    const next = await (await get()).text();
    assert.ok(next.includes('/races/second</loc>'));
    assert.equal(await snapshot(), next);
    assert.deepEqual(await readdir(sitemapDir), ['sitemap.xml']);
});
