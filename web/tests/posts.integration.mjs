import assert from 'node:assert/strict';
import { after, before, beforeEach, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const post = {
    id: 1, title: '저장된 제목', nickname: '글쓴이', content: '<p>저장된 본문</p>', contentText: '저장된 본문', category: 'gear',
    viewCount: 1, commentCount: 0, likeCount: 37, comments: [], images: [], imageSrcs: [],
    taggedRaces: [{ id: 5, slug: 'river', title: '한강 대회', sport: 'running' }],
    createdAt: '2027-01-01T00:00:00Z', updatedAt: '2027-01-01T00:00:00Z', createdAtFormatted: '2027.01.01 09:00',
};
const requests = [];
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        requests.push({ method: req.method, url: req.url, headers: req.headers });
        const end = (body, status = 200) => { res.writeHead(status).end(JSON.stringify(body)); return true; };
        if (path === '/api/v1/posts/races/') return end({ races: [] });
        if (path === '/api/v1/posts/' && req.method === 'POST') {
            req.resume();
            return end({ errors: { password: ['비밀번호를 입력해주세요.'], nickname: ['사용할 수 없는 닉네임입니다.'] } }, 422);
        }
        if (path === '/api/v1/posts/1/') {
            if (req.method === 'PUT') { req.resume(); return end({ errors: { nickname: ['사용할 수 없는 닉네임입니다.'] } }, 422); }
            return end({ post, hasLiked: true, prevPost: null, nextPost: null,
                sidebar: { popularPosts: [], upcomingRaces: [], recentPosts: [], sameRacePosts: [] } });
        }
        return false;
    } });
});
beforeEach(() => { requests.length = 0; });
after(async () => { await server?.close(); });

const plain = html => html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '');
const page = async path => plain(await (await fetch(server.baseUrl + path)).text());
const post_ = (path, fields, headers) => fetch(server.baseUrl + path, {
    method: 'POST', body: new URLSearchParams(fields), redirect: 'manual',
    headers: { origin: server.baseUrl, accept: 'text/html', ...headers },
});

test('the first HTML shows the stored like count and state', async () => {
    const html = await page('/posts/1');
    assert.match(html, /aria-pressed="true"[^>]*aria-label="추천 37"/);
    assert.match(html, /<strong class="eh-data[^"]*">37<\/strong>/);
});

test('the first HTML of the edit form holds the stored post', async () => {
    const html = await page('/posts/1/edit?token=edit');
    assert.match(html, /<input(?=[^>]*name="nickname")[^>]*value="글쓴이"/);
    assert.match(html, /name="title"[^>]*value="저장된 제목"|value="저장된 제목"[^>]*name="title"|<textarea[^>]*name="title"[^>]*>저장된 제목/);
    assert.match(html, /name="content" value="(?:&lt;|<)p(?:&gt;|>)저장된 본문/);
    assert.match(html, /name="race_ids" value="5"/);
});

test('the post view is recorded for the visiting browser', async () => {
    await fetch(server.baseUrl + '/posts/1', {
        headers: { 'user-agent': 'FixtureBrowser/1', cookie: 'ehub_sid=visitor-1', 'x-real-ip': '203.0.113.9' },
    });
    const { headers } = requests.find(request => request.url === '/api/v1/posts/1/');
    assert.equal(headers['x-forwarded-user-agent'], 'FixtureBrowser/1');
    assert.equal(headers['x-session-id'], 'visitor-1');
    assert.equal(headers['x-forwarded-for'], '203.0.113.9');
});

test('post writes use the same client address as the rest of the site', async () => {
    const headers = { 'x-real-ip': '203.0.113.9' };
    await post_('/posts/create', { title: '제목' }, headers);
    await post_('/posts/1?/comment', { content: '댓글' }, headers);
    await post_('/posts/1?/like', {}, headers);
    const writes = requests.filter(request => request.method === 'POST');
    assert.equal(writes.length, 3);
    for (const request of writes) assert.equal(request.headers['x-forwarded-for'], '203.0.113.9', request.url);
});

test('path parameters cannot select another API endpoint', async () => {
    const id = '..%2Fpopups%2Factive%3Fx=';
    for (const path of [`/posts/${id}`, `/posts/${id}/edit?token=edit`, `/races/${id}`]) await fetch(server.baseUrl + path);
    for (const action of ['comment', 'updateComment', 'deleteComment', 'like', 'delete', 'verifyEdit']) {
        await post_(`/posts/${id}?/${action}`, { comment_id: '../2' });
    }
    await post_(`/posts/${id}/edit`, { edit_token: 'edit' });
    await post_('/posts/1?/updateComment', { comment_id: '../../2?x=' });
    await post_(`/races/${id}?/review`, {}, { cookie: 'auth_token=member' });
    const paths = requests.map(request => request.url)
        .filter(url => !['/api/v1/popups/active/', '/api/v1/auth/me/', '/api/v1/posts/races/', '/api/v1/posts/1/'].includes(url));
    assert.equal(paths.length, 12);
    for (const path of paths) assert.match(path, /^\/api\/v1\/(posts|races)\/(\.\.%2Fpopups%2Factive%3Fx%3D|1)\/([^?]*)$/, path);
});

test('errors without a visible field appear above the writing form', async () => {
    const html = plain(await (await post_('/posts/create', { title: '제목' }, { cookie: 'auth_token=member' })).text());
    const top = html.split('id="post-form"')[1].split('name="category"')[0];
    assert.match(top, /role="alert"/);
    assert.match(top, /비밀번호를 입력해주세요/);
    assert.match(top, /사용할 수 없는 닉네임입니다/);

    const guest = plain(await (await post_('/posts/create', { title: '제목' })).text());
    assert.equal(guest.match(/비밀번호를 입력해주세요/g).length, 1, 'the password field already shows its own error');
});

test('the edit form shows errors that belong to no field', async () => {
    const html = plain(await (await post_('/posts/1/edit?token=edit', { title: '제목', edit_token: 'edit' })).text());
    assert.match(html, /role="alert"[^>]*>\s*(?:<p[^>]*>)?사용할 수 없는 닉네임입니다/);
});
