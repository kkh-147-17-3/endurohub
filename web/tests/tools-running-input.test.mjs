import test from 'node:test';
import assert from 'node:assert/strict';
import {
	STD_DISTANCES, fmtTime, fmtPace, paceTarget, parseTime, readRunningTime, riegel, runningTimeParts,
} from '../src/lib/tools.ts';

test('an ambiguous 1:45 requires explicit confirmation for every road distance', () => {
	for (const { km } of STD_DISTANCES) {
		const input = readRunningTime(' 1:45 ', km);
		assert.ok(Number.isNaN(input.seconds));
		assert.match(input.error, /1분 45초/);
		assert.deepEqual(input.suggestion, { value: '1:45:00', label: '1시간 45분' });
		assert.deepEqual(readRunningTime(input.suggestion.value, km), { seconds: 6300 });
	}
	assert.equal(fmtPace(6300 / 21.0975), '4\'59"');
	assert.equal(parseTime('1:45'), 105);
	assert.deepEqual(readRunningTime('1:45', 0.4), { seconds: 105 });
});

test('clock and minute inputs stay compatible and malformed values do not get corrections', () => {
	for (const value of ['50:00', '50', '0:50:00']) {
		assert.deepEqual(readRunningTime(value, 10), { seconds: 3000 });
	}
	assert.deepEqual(readRunningTime('120:00', 21.0975), { seconds: 7200 });
	for (const value of ['', '0', '0:00', '1:60', '1:45:99', '1:4', '1:2:3:4', '9'.repeat(20)]) {
		const input = readRunningTime(value, 21.0975);
		assert.ok(Number.isNaN(input.seconds), value);
		assert.ok(input.error);
		assert.equal(input.suggestion, undefined);
	}
});

test('time errors identify the incorrect field and keep it visible across input modes', () => {
	for (const [value, unit] of [['50:75', '초'], ['1:45:60', '초'], ['1:60:00', '분']]) {
		const result = readRunningTime(value, 10);
		assert.equal(result.invalidUnit, unit);
		assert.ok(result.error.startsWith(unit));
		assert.ok(Number.isNaN(result.seconds));
	}
	assert.deepEqual(runningTimeParts('50:75'), ['0', '50', '75']);
	assert.deepEqual(runningTimeParts('120:75'), ['2', '00', '75']);
	assert.deepEqual(readRunningTime('120:59', 10), { seconds: 7259 });
});

test('each prediction opens the exact displayed target and preserves its source', () => {
	for (const { km } of STD_DISTANCES) {
		const target = paceTarget(10, 3000, km);
		assert.equal(target.sourceSeconds, 3000);
		assert.equal(target.sourceKm, 10);
		assert.equal(target.km, km);
		assert.equal(target.seconds, parseTime(fmtTime(riegel(3000, 10, km))));
		assert.deepEqual(readRunningTime(fmtTime(target.seconds), target.km), { seconds: target.seconds });
	}
	const half = paceTarget(10, 3000, 21.0975);
	assert.equal(fmtTime(half.seconds), '1:50:19');
	assert.equal(fmtTime(half.seconds / half.km * 10), '52:17');
});

test('segmented fields preserve seconds, long minute records, pasted errors and leading zeroes', () => {
	for (const value of ['50', '50:00', '0:50:00']) assert.deepEqual(runningTimeParts(value), ['0', '50', '00']);
	assert.deepEqual(runningTimeParts('1:50:19'), ['1', '50', '19']);
	assert.deepEqual(runningTimeParts('1:45'), ['0', '01', '45']);
	assert.deepEqual(runningTimeParts('120:00'), ['2', '00', '00']);
	assert.deepEqual(runningTimeParts('0:60:99'), ['0', '60', '99']);
	assert.deepEqual(runningTimeParts(''), ['', '', '']);
});
