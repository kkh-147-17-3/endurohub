import assert from 'node:assert/strict';
import test from 'node:test';
import { authReturnPath, loginHref } from '../src/lib/auth-return.ts';

test('a sign-in link preserves a local query and fragment', () => {
	const returnTo = '/races/winter-half?calendar=%2F#reviews';
	assert.equal(authReturnPath(returnTo), returnTo);
	assert.equal(new URL(loginHref(returnTo), 'https://endurohub.invalid').searchParams.get('next'), returnTo);
});

test('auth destinations and external destinations use the home return', () => {
	for (const path of [undefined, 'https://example.org', '//example.org', '/auth/login', '/auth/onboarding?next=/']) {
		assert.equal(authReturnPath(path), '/');
	}
});
