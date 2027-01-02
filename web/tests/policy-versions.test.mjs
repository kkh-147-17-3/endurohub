import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

const read = path => readFile(new URL(path, import.meta.url), 'utf8');

test('the recorded policy versions match the dates members actually read', async () => {
    const policies = await read('../../api/accounts/policies.py');
    for (const [name, page] of [['TERMS_VERSION', 'terms'], ['PRIVACY_VERSION', 'privacy']]) {
        const [, year, month, day] = policies.match(new RegExp(`${name} = '(\\d{4})-(\\d\\d)-(\\d\\d)'`)) ?? [];
        assert.ok(year, name);
        const source = await read(`../src/routes/${page}/+page.svelte`);
        assert.ok(source.includes(`${year}년 ${Number(month)}월 ${Number(day)}일부터`), page);
        assert.ok(source.includes(`${year}.${month}.${day}`), page);
    }
});
