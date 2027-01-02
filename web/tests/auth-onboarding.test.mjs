import assert from 'node:assert/strict';
import test from 'node:test';
import * as auth from '../src/lib/auth-return.ts';

test('verification codes normalize pasted digits and are limited to six', () => {
    assert.equal(typeof auth.normalizeVerificationCode, 'function');
    assert.equal(auth.normalizeVerificationCode('１２ 34-567'), '123456');
});
