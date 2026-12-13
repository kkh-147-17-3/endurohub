import assert from 'node:assert/strict';
import { test } from 'node:test';
import { pendingYearSchedule, restoreYearSchedule } from '../src/lib/year-recovery.ts';

const url = new URL('https://www.endurohub.kr/races/year/2026?month=12');

function documentFixture() {
    const control = { setAttribute(name) { this[name] = true; } };
    const original = {
        year: 2026,
        removeAttribute(key) { if (key === 'data-ssr-year') delete this.year; },
        querySelector: (selector) => selector === '#year-results' || selector.includes('a.race-row'),
        querySelectorAll: () => [control],
    };
    const doc = {
        URL: url.href,
        head: { querySelector: selector => selector.includes('canonical') ? new URL(url.pathname, url) : null },
        querySelector: selector => selector === 'main > [data-ssr-year="' + original.year + '"]' ? original : null
    };
    return { doc, original, control };
}

test('initial route failure keeps the native schedule, not a re-parsed copy', () => {
    const { doc, original, control } = documentFixture();
    const preserved = pendingYearSchedule(doc, url, 500);
    assert.equal(preserved, original);
    const host = { replaceChildren(child) { this.child = child; } };
    restoreYearSchedule(host, preserved);
    assert.equal(host.child, original);
    assert.equal(control.disabled, true);
    assert.equal(pendingYearSchedule(doc, url, 500), undefined);
});

test('real errors, changed URLs and already mounted schedules never use the fallback', () => {
    const { doc, original } = documentFixture();
    for (const status of [401, 403, 404, 429, 502, 503]) {
        assert.equal(pendingYearSchedule(doc, url, status), undefined);
    }
    assert.equal(pendingYearSchedule(doc, new URL('?month=1', url), 500), undefined);
    for (const path of ['/races/year/2027', '/races/year/2026foo', '/races/2026', '/']) {
        const next = new URL(path, url);
        assert.equal(pendingYearSchedule({ ...doc, URL: next.href }, next, 500), undefined);
    }
    delete original.year;
    assert.equal(pendingYearSchedule(doc, url, 500), undefined);
});

test('missing content, robots exclusions and absent or mismatched canonical fail closed', () => {
    for (const head of [{ querySelector: () => null }, { querySelector: () => ({ content: 'noindex' }) },
        { querySelector: key => key.includes('canonical') ? new URL('/other' + url.pathname, url) : null }]) {
        const { doc } = documentFixture();
        assert.equal(pendingYearSchedule({ ...doc, head }, url, 500), undefined);
    }
    const { doc, original } = documentFixture();
    original.querySelector = () => null;
    assert.equal(pendingYearSchedule(doc, url, 500), undefined);
});
