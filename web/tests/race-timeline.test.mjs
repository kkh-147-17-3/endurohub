import test from 'node:test';
import assert from 'node:assert/strict';
import { raceTimeline } from '../src/lib/race-timeline.ts';

test('general dates appear once and the next timed milestone uses Korean time', () => {
	const race = { raceDate: '2027-03-01', raceEndDate: '2027-03-02',
		registrationStart: '2027-01-01', registrationEnd: '2027-01-03' };
	const items = raceTimeline(race, [
		{ day: '2027-01-01', kind: 'open', label: '20K', at: '14:00' },
		{ day: '2027-01-01', kind: 'open', label: '접수 오픈', at: '10:00', general: true }
	], Date.parse('2027-01-01T03:00:00Z'));
	assert.deepEqual(items.map(i => i.label), ['접수 오픈', '20K', '접수 마감', '대회 시작', '대회 종료']);
	assert.equal(items[0].done, true);
	assert.equal(items[1].current, true);
});
