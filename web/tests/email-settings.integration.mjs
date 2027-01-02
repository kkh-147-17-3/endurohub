import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

let server;
const posted = [];
const user = {
    id: 1, email: 'user@example.invalid', nickname: '참가자', emailVerified: true,
    onboardingCompleted: true, emailUpdatesOptIn: true, emailRaceChanges: true
};
const fields = [
    'email_updates_opt_in', 'email_registration_open', 'email_registration_closing',
    'email_race_changes', 'email_race_eve', 'email_record_reminder', 'email_season_recap'
];

before(async () => {
    server = await startToolsServer({
        respond(req, res, { path, token }) {
            if (path === '/api/v1/auth/me/') {
                res.end(JSON.stringify({ user }));
                return true;
            }
            if (path !== '/api/v1/auth/preferences/' || req.method !== 'POST') return false;
            let body = '';
            req.on('data', (chunk) => { body += chunk; });
            req.on('end', () => {
                const values = JSON.parse(body);
                posted.push(values);
                if (token === 'invalid') {
                    res.writeHead(400).end(JSON.stringify({ errors: { email_race_eve: ['저장 오류'] } }));
                    return;
                }
                const saved = Object.fromEntries(Object.entries(values).map(([key, value]) =>
                    [key.replace(/_([a-z])/g, (_, c) => c.toUpperCase()), value]
                ));
                res.end(JSON.stringify({ success: true, message: '저장했습니다.', user: { ...user, ...saved } }));
            });
            return true;
        }
    });
});
after(async () => { await server?.close(); });

async function settings(selected, token = 'member') {
    const response = await fetch(server.baseUrl + '/mypage', {
        headers: { cookie: 'auth_token=' + token, origin: server.baseUrl, accept: 'text/html' },
        method: selected ? 'POST' : 'GET',
        body: selected ? new URLSearchParams(selected.map((name) => [name, 'on'])) : undefined
    });
    assert.equal(response.status, token === 'invalid' ? 400 : 200);
    return response.text();
}

function assertSettings(html, selected) {
    assert.match(html, /id="email-settings"/);
    const inputs = html.match(/<input\b[^>]*name="email_[^"]+"[^>]*>/g) ?? [];
    assert.equal(inputs.length, fields.length);
    for (const field of fields) {
        const input = inputs.find((tag) => tag.includes('name="' + field + '"'));
        assert.ok(input, field);
        assert.equal(/\bchecked\b/.test(input), selected.includes(field), field);
    }
}

test('existing account settings render server-side with missing optional choices off', async () => {
    assertSettings(await settings(), ['email_updates_opt_in', 'email_race_changes']);
});

test('profile shortcuts are plain links without an order or an external-link arrow', async () => {
    const shortcuts = (await settings()).split('class="shortcuts')[1].split('</section>')[0];
    assert.doesNotMatch(shortcuts, /↗|>\s*0[1-4]\s*</);
    assert.deepEqual([...shortcuts.matchAll(/href="([^"]+)"/g)].map(m => m[1]),
        ['/mypage/favorites', '/', '/tools/pace-calculator', '/community']);
});

test('saving all, paused and basic-only notifications sends explicit booleans and preserves choices', async () => {
    for (const selected of [fields, fields.slice(1), [fields[0]], []]) {
        const html = await settings(selected);
        assert.deepEqual(posted.at(-1), Object.fromEntries(fields.map((key) => [key, selected.includes(key)])));
        assertSettings(html, selected);
        assert.match(html, /저장했습니다/);
        assert.equal(/class="notif-options[^"]*" inert/.test(html), !selected.includes(fields[0]));
    }
});

test('a failed submission keeps the user’s choices and displays the field error', async () => {
    const selected = ['email_updates_opt_in', 'email_race_eve'];
    const html = await settings(selected, 'invalid');
    assertSettings(html, selected);
    assert.match(html, /role="alert"[^>]*>저장 오류/);
});
