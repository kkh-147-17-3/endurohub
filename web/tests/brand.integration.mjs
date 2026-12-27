import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

test('공용 헤더와 푸터, 인증 헤더는 테마에 맞는 엔듀로허브 홈 로고를 제공한다', async t => {
    const server = await startToolsServer();
    t.after(server.close);
    for (const [route, count] of [['/tools/pace-calculator', 2], ['/auth/login', 1]]) {
        const res = await fetch(server.baseUrl + route);
        assert.equal(res.status, 200);
        const html = await res.text();
        const links = [...html.matchAll(/<a [^>]*href="\/"[^>]*>[\s\S]*?<\/a>/g)]
            .map(m => m[0]).filter(link => link.includes('엔듀로허브 홈'));
        assert.equal(links.length, count, route);
        for (const link of links) {
            assert.match(link, /endurohub-logo-color\.svg/);
            assert.match(link, /endurohub-logo-reverse\.svg/);
        }
    }
});
