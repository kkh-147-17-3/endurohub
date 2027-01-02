import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { AUTH_RETURN_COOKIE } from '../src/lib/auth-return.ts';
import { startToolsServer } from './support/tools-server.mjs';

const tools = ['/tools', '/tools/pace-calculator', '/tools/vo2max', '/tools/training-plan', '/tools/race-predictor'];
const authorizeUrl = 'https://accounts.google.com/fixture';
let server;
before(async () => {
    server = await startToolsServer({ respond(req, res, { path }) {
        if (path !== '/api/v1/auth/google/login/') return false;
        res.end(JSON.stringify({ authorizeUrl }));
        return true;
    } });
});
after(async () => { await server?.close(); });

async function getPage(path) {
    const response = await fetch(server.baseUrl + path, { redirect: 'manual' });
    assert.equal(response.status, 200, path);
    const html = await response.text();
    const head = html.match(/<head\b[^>]*>([\s\S]*?)<\/head>/i)?.[1];
    assert.ok(head, path);
    return { html, head, headers: response.headers };
}

test('legacy login URLs stay available but carry a single noindex directive and no canonical', async () => {
    for (const path of ['/auth/login', ...tools.map(tool => '/auth/login?next=' + tool)]) {
        const { head, headers } = await getPage(path);
        const robots = head.match(/<meta\b[^>]*name="robots"[^>]*>/gi) ?? [];
        assert.equal(robots.length, 1, path);
        assert.match(robots[0], /content="[^"]*\bnoindex\b/i, path);
        assert.match(headers.get('x-robots-tag') ?? '', /\bnoindex\b/i, path);
        assert.doesNotMatch(head, /rel="canonical"/i, path);
    }
});

test('noindex policy pages omit canonical while retaining their robots directive', async () => {
    for (const path of ['/privacy', '/terms']) {
        const { head } = await getPage(path);
        assert.match(head, /<meta\b[^>]*name="robots"[^>]*content="noindex"/i, path);
        assert.doesNotMatch(head, /rel="canonical"/i, path);
    }
});

test('policy pages number their headings the same way', async () => {
    for (const path of ['/privacy', '/terms']) {
        const { html } = await getPage(path);
        const main = html.split('<main')[1].split('</main>')[0].replace(/<!--[\s\S]*?-->/g, '');
        const numbers = [...main.matchAll(/<span class="sec-num[^"]*">([^<]+)<\/span>/g)].map(m => m[1]);
        assert.equal(numbers.length, main.match(/<h2\b/g).length, path);
        assert.deepEqual(numbers, numbers.map((_, i) => String(i + 1).padStart(2, '0')), path);
        assert.doesNotMatch(main, /<h2[^>]*>\s*\d+\./, path);
    }
});

test('public tools keep their canonical URLs and submit return paths without crawlable login variants', async () => {
    for (const path of tools) {
        const { html, head, headers } = await getPage(path);
        assert.doesNotMatch(head, /<meta\b[^>]*\bnoindex\b/i, path);
        assert.doesNotMatch(headers.get('x-robots-tag') ?? '', /\bnoindex\b/i, path);
        const canonical = head.match(/<link\b(?=[^>]*rel="canonical")[^>]*href="([^"]+)"/i);
        assert.equal(canonical?.[1], 'https://www.endurohub.kr' + path, path);
        assert.doesNotMatch(html, /href="\/auth\/login\?next=/i, path);
        const forms = html.match(/<form\b(?=[^>]*action="\/auth\/login")[^>]*>[\s\S]*?<\/form>/gi) ?? [];
        assert.ok(forms.length >= (path === '/tools/training-plan' ? 2 : 1), path);
        for (const form of forms) {
            assert.match(form, /^<form\b[^>]*method="get"/i, path);
            const next = form.match(/<input\b(?=[^>]*name="next")(?=[^>]*type="hidden")[^>]*value="([^"]*)"/i);
            assert.equal(next?.[1], path, path);
        }
    }
});

test('a legacy login URL retains the tool return path through the OAuth handoff', async () => {
    const path = '/tools/training-plan';
    const response = await fetch(server.baseUrl + '/auth/login?next=' + path, {
        method: 'POST', headers: { origin: server.baseUrl, accept: 'text/html' },
        body: new URLSearchParams({ provider: 'google' }), redirect: 'manual'
    });
    assert.equal(response.status, 303);
    const location = new URL(response.headers.get('location'));
    assert.ok(location.searchParams.get('state'));
    location.search = '';
    assert.equal(location.href, authorizeUrl);
    const cookie = response.headers.getSetCookie().find(value => value.startsWith(AUTH_RETURN_COOKIE + '='));
    assert.equal(decodeURIComponent(cookie?.split(';')[0] ?? ''), AUTH_RETURN_COOKIE + '=' + path);
});

test('login from a public tool preserves its query with and without JavaScript', {
    skip: !process.env.PLAYWRIGHT_MODULE
}, async t => {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    for (const { javaScriptEnabled, mobile } of [
        { javaScriptEnabled: false }, { javaScriptEnabled: true }, { javaScriptEnabled: true, mobile: true }
    ]) {
        const page = await browser.newPage({ javaScriptEnabled, viewport: mobile ? { width: 390, height: 844 } : undefined });
        page.setDefaultTimeout(6500);
        await page.route('**/*', route => new URL(route.request().url()).origin === server.baseUrl
            ? route.continue() : route.abort());
        const path = '/tools?utm_source=test&utm_medium=web' + (mobile ? '#more' : '');
        await page.goto(server.baseUrl + path, { waitUntil: 'networkidle' });
        if (mobile) await page.getByRole('button', { name: '메뉴', exact: true }).click();
        await page.locator(mobile ? 'dialog' : 'header').locator('form[action="/auth/login"] button').click();
        await page.waitForURL(url => url.pathname === '/auth/login');
        assert.equal(new URL(page.url()).searchParams.get('next'), path);
        await page.getByRole('button', { name: 'Google 계정으로 로그인' }).waitFor();
        await page.close();
    }
});
