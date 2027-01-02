import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

test('404 offers major destinations for recovery', async t => {
    const server = await startToolsServer(); t.after(() => server.close());
    const response = await fetch(server.baseUrl + '/missing-endurohub-page');
    assert.equal(response.status, 404);
    const html = await response.text();
    assert.match(html, /aria-label="주요 메뉴 바로가기"/);
    for (const href of ['/races', '/calendar', '/community', '/tools']) assert.ok(html.includes(`href="${href}"`));
});
