import assert from 'node:assert/strict';
import { test } from 'node:test';
import { startToolsServer } from './support/tools-server.mjs';

const options = { skip: !process.env.PLAYWRIGHT_MODULE };
test('onboarding merges interests, preserves independent skips, and submits nationwide', options, async t => {
    let payload;
    const server = await startToolsServer({ respond(req, res, { path }) {
        if (path === '/api/v1/auth/me/') {
            res.end(JSON.stringify({ user: { id: 1, nickname: '달리기', email: 'test@example.invalid', emailVerified: true, onboardingCompleted: false, preferredSports: ['running'], preferredRegions: ['서울'] } }));
            return true;
        }
        if (path === '/api/v1/auth/onboarding/') {
            let body = ''; req.on('data', chunk => body += chunk); req.on('end', () => { payload = JSON.parse(body); res.end(JSON.stringify({ success: true, user: { preferredSports: ['running'], preferredRegions: [] } })); });
            return true;
        }
        return false;
    } });
    t.after(() => server.close());
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH });
    t.after(() => browser.close());
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.context().addCookies([{ name: 'auth_token', value: 'fixture', url: server.baseUrl }]);
    await page.goto(server.baseUrl + '/auth/onboarding', { waitUntil: 'networkidle' });
    await page.getByRole('heading', { name: '관심 설정' }).waitFor();
    assert.equal(await page.locator('.steps li').count(), 4);
    await page.getByRole('button', { name: '종목 건너뛰기' }).click();
    await page.getByRole('button', { name: '전국', exact: true }).click();
    await page.getByRole('button', { name: '다음 단계로' }).click();
    await page.getByRole('heading', { name: '완주 기록' }).waitFor();
    await page.getByRole('button', { name: '나중에 입력하고 가입 완료' }).click();
    await page.getByRole('heading', { name: '가입이 완료되었습니다' }).waitFor();
    assert.deepEqual(payload.preferred_sports, []);
    assert.deepEqual(payload.preferred_regions, []);
    assert.equal(payload.nationwide, true);
    // The summary is a two-column table, so its labels and values sit in separate boxes.
    assert.match(await page.locator('main').innerText(), /저장된 관심 종목:\s+마라톤/);
    assert.match(await page.locator('main').innerText(), /저장된 관심 지역:\s+지역 제한 없음/);
});

test('email code uses one accessible input and accepts pasted full-width digits', options, async t => {
    const server = await startToolsServer(); t.after(() => server.close());
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH }); t.after(() => browser.close());
    const page = await browser.newPage();
    await page.context().addCookies([{ name: 'pending_social_token', value: 'fixture', url: server.baseUrl }]);
    await page.goto(server.baseUrl + '/auth/onboarding', { waitUntil: 'networkidle' });
    await page.getByLabel('이메일', { exact: true }).fill('test@example.invalid');
    await page.locator('.consents input[required]').nth(0).check();
    await page.locator('.consents input[required]').nth(1).check();
    await page.getByRole('button', { name: '이미 받은 코드 입력' }).click();
    const otp = page.getByLabel('인증 코드', { exact: true });
    await otp.fill('１２ 34-567');
    assert.equal(await otp.inputValue(), '123456');
    assert.equal(await otp.getAttribute('autocomplete'), 'one-time-code');
    assert.equal(await page.locator('.code-slots span').count(), 6);
});
