import test from 'node:test';
import assert from 'node:assert/strict';
import { raceListReturn } from '../src/lib/race-return.ts';

test('race details retain a search or favorites history entry, preserving repeated filters and comparison', () => {
	for (const source of ['/races', '/races?region=서울&region=경기&page=3&compare=1', '/mypage/favorites?compare=1']) {
		assert.equal(raceListReturn(source), source);
	}
	for (const other of [null, undefined, '/', '/races/other', '/races#foo', '//outside.test', '/mypage/favorites/../', 'https://example.org/races']) {
		assert.equal(raceListReturn(other), null);
	}
});
