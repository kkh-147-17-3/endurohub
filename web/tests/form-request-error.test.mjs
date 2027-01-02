import assert from 'node:assert/strict';
import test from 'node:test';
import { updateUnlessError } from '../src/lib/form-result.ts';
import { forgetGuestPasswords } from '../src/lib/guest-password.ts';

test('a request error keeps the form on screen and returns a message', async () => {
    let updates = 0;
    const update = async () => { updates++; };
    assert.match(await updateUnlessError({ type: 'error' }, update), /다시 시도해 주세요/);
    assert.equal(updates, 0);
    for (const type of ['success', 'failure', 'redirect']) assert.equal(await updateUnlessError({ type }, update), '');
    assert.equal(updates, 3);
});

test('passwords saved by earlier versions are removed and the nickname stays', (t) => {
    const saved = new Map([['postPassword', 'a'], ['commentPassword', 'b'], ['nickname', '러너']]);
    const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
    t.after(() => previous ? Object.defineProperty(globalThis, 'localStorage', previous) : delete globalThis.localStorage);
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: { removeItem: key => saved.delete(key) } });
    forgetGuestPasswords();
    assert.deepEqual([...saved], [['nickname', '러너']]);
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, get() { throw new Error('blocked'); } });
    assert.doesNotThrow(forgetGuestPasswords);
});
