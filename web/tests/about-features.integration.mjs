import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

test('about describes currently available views and running tools', async t => {
    const server = await startToolsServer(); t.after(() => server.close());
    const html = await (await fetch(server.baseUrl + '/about')).text();
    assert.doesNotMatch(html, /리스트 · 지도로 전환|VO₂max/);
    assert.match(html, /VDOT 계산기/);
    assert.match(html, /구간표/);
});
