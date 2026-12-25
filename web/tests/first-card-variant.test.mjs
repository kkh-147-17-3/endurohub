import assert from 'node:assert/strict';
import test from 'node:test';
import { firstCardVariant } from '../src/lib/server/first-card.ts';

test('detail_first_v1 keeps each browser on the same side of the 50/50 split', () => {
	// First SHA-256 byte for detail_first_v1:<ehub_sid>, including both edges of the split.
	for (const [sid, arm] of [
		['browser-744', 'A'], // 0
		['browser-9', 'A'], // 127
		['browser-313', 'B'], // 128
		['browser-270', 'B'] // 255
	]) {
		assert.equal(firstCardVariant(sid, 'ab'), arm);
		assert.equal(firstCardVariant(sid, 'ab'), arm);
	}
});

test('off and unrecognized modes disable assignment for both groups', () => {
	for (const mode of ['off', '', 'A', 'B', 'unknown']) {
		assert.equal(firstCardVariant('browser-a', mode), null);
		assert.equal(firstCardVariant('browser-c', mode), null);
	}
});

test('an unset FIRST_CARD_MODE uses ab without changing the browser assignment', () => {
	assert.equal(firstCardVariant('browser-a', undefined), 'A');
	assert.equal(firstCardVariant('browser-c', undefined), 'B');
});
