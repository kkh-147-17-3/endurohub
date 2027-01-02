import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const title = '</script><script>alert(1)</script>';
const post = {
    id: 1, title, nickname: title, content: '<p>본문</p>', contentText: `본문 ${title}`, category: 'free',
    viewCount: 1, commentCount: 0, likeCount: 0, comments: [], taggedRaces: [], imageSrcs: [],
    createdAt: '2027-01-01T00:00:00Z', updatedAt: '2027-01-01T00:00:00Z', createdAtFormatted: '2027.01.01 09:00',
};
const sidebar = { popularPosts: [], upcomingRaces: [], recentPosts: [], sameRacePosts: [] };
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/posts/1/') return false;
        res.end(JSON.stringify({ post, hasLiked: false, prevPost: null, nextPost: null, sidebar }));
        return true;
    } });
});
after(async () => { await server?.close(); });

test('a post title cannot close its JSON-LD block, and search engines still read the exact title', async () => {
    const response = await fetch(server.baseUrl + '/posts/1');
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.doesNotMatch(html, /<script>alert\(1\)/);
    const schemas = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
        .map(match => JSON.parse(match[1]));
    const article = schemas.find(schema => schema['@type'] === 'Article');
    assert.equal(article.headline, title);
    assert.equal(article.author.name, title);
    const breadcrumb = schemas.find(schema => schema['@type'] === 'BreadcrumbList');
    assert.equal(breadcrumb.itemListElement.at(-1).name, title);
});
