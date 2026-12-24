import test from 'node:test';
import assert from 'node:assert/strict';
import { SPORT_LANDINGS } from '../src/lib/seo/sport-landing.ts';
import { raceListLabel, raceListReturn } from '../src/lib/race-return.ts';

test('race details retain a search or favorites history entry, preserving repeated filters and comparison', () => {
	for (const source of ['/races', '/races?region=서울&region=경기&page=3&compare=1', '/mypage/favorites?compare=1']) {
		assert.equal(raceListReturn(source), source);
	}
	for (const other of [null, undefined, '/', '/races/other', '/races#foo', '//outside.test', '/mypage/favorites/../', 'https://example.org/races']) {
		assert.equal(raceListReturn(other), null);
	}
});

test('annual schedule restores the same year, month and conditions', () => {
	const url = '/races/year/2026?month=10&period=past';
	assert.equal(raceListReturn(url), url);
	assert.equal(raceListLabel(url), '2026년 일정으로');
	assert.equal(raceListLabel('/mypage/favorites?compare=1'), '관심 대회로');
	assert.equal(raceListLabel('/races?compare=1'), '검색 결과로');
	assert.equal(raceListReturn('/races/year/2026a'), null);
	assert.equal(raceListReturn('/races/year/2026/other'), null);
});

test('only known sport landing routes restore race navigation, including query parameters', () => {
	for (const { path, label } of SPORT_LANDINGS) {
		const source = path + '?ref=calendar';
		assert.equal(raceListReturn(source), source);
		assert.equal(raceListLabel(source), label + ' 대회로');
	}
	for (const path of ['/unknown', '/running/', '/running/other', '//running', '/running#foo', '/running%2F..']) {
		assert.equal(raceListReturn(path), null);
	}
});
