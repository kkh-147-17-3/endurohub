import assert from 'node:assert/strict';
import test from 'node:test';
import { kstTodayStr } from '../src/lib/date.ts';
import { splitYearSchedule } from '../src/lib/year-schedule.ts';

test('the Korean calendar day is included and each group sorts nearest first', (context) => {
	context.mock.timers.enable({ apis: ['Date'], now: new Date('2026-12-02T15:00:00Z') });
	const referenceDate = kstTodayStr();
	const races = ['2026-12-12', '2026-12-01', '2026-12-03', '2026-12-02', '2026-12-05']
		.map((raceDate) => ({ raceDate }));
	const { upcoming, past } = splitYearSchedule(races, referenceDate);
	assert.equal(referenceDate, '2026-12-03');
	assert.deepEqual(upcoming.map((race) => race.raceDate), ['2026-12-03', '2026-12-05', '2026-12-12']);
	assert.deepEqual(past.map((race) => race.raceDate), ['2026-12-02', '2026-12-01']);
	assert.equal(races[0].raceDate, '2026-12-12');
});

test('ongoing races are upcoming until the last day and filters never select the only empty group', async () => {
	const { schedulePeriod } = await import('../src/lib/year-schedule.ts');
	const event = { raceDate: '2026-12-11', raceEndDate: '2026-12-13' };
	for (const ref of ['2026-12-12', '2026-12-13']) {
		const groups = splitYearSchedule([event], ref);
		assert.deepEqual(groups.upcoming, [event]);
		assert.equal(schedulePeriod(groups, 'past', false), 'upcoming');
	}
	const past = splitYearSchedule([event], '2026-12-14');
	assert.equal(schedulePeriod(past, 'upcoming', false), 'past');
	assert.equal(schedulePeriod({ ...past, upcoming: [event] }, 'past', false), 'past');
});
