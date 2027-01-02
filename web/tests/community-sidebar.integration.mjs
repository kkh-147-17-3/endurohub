import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

test('community links open races by their canonical slug', async t => {
    const server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/posts/') return false;
        res.end(JSON.stringify({ count: 0, results: [], search: null, category: null, sort: 'latest', sidebar: { popularPosts: [], upcomingRaces: [{ id: 710, slug: 'spring-race', title: '봄 대회', raceDate: '2027.03.01' }] } }));
        return true;
    } });
    t.after(() => server.close());
    const html = await (await fetch(server.baseUrl + '/community')).text();
    assert.match(html, /href="\/races\/spring-race"/);
    assert.doesNotMatch(html, /href="\/races\/710"/);
});

test('post detail excludes self links, retains recent posts, and hides the decorative avatar', async t => {
    const server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/posts/37/') return false;
        res.end(JSON.stringify({ post: { id: 37, title: '현재 글', nickname: '러너', category: 'free', content: '본문', contentText: '본문', createdAt: '2027-01-01', viewCount: 1, likeCount: 0, commentCount: 0, comments: [], imageSrcs: [], taggedRaces: [] },
            prevPost: { id: 37, title: '현재 글' }, nextPost: null,
            sidebar: { upcomingRaces: [], popularPosts: [], recentPosts: [{ id: 37, title: '현재 글' }, { id: 38, title: '다른 글' }] } }));
        return true;
    } });
    t.after(() => server.close());
    const html = await (await fetch(server.baseUrl + '/posts/37')).text();
    const main = html.split('<main')[1].split('</main>')[0];
    assert.doesNotMatch(main, /href="\/posts\/37"/);
    assert.match(main, /href="\/posts\/38"/);
    assert.match(main, /다른 최근 글/);
    assert.match(main, /class="av[^\"]*" aria-hidden="true"/);
});
