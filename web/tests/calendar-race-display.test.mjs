import assert from 'node:assert/strict';
import test from 'node:test';
import { arenaDday, arenaFeeRange, arenaFeeShort, raceListFee } from '../src/lib/arena.ts';

test('race lists distinguish a free course, mixed pricing and missing fees', () => {
	const race = { status: 'registration_open', distances: [{ fee: 0 }] };
	assert.equal(raceListFee(race), '무료');
	assert.deepEqual(arenaFeeRange(race), { min: 0, max: 0 });
	assert.equal(arenaFeeShort(0), '무료');
	assert.equal(raceListFee({ ...race, distances: [{ fee: 0 }, { fee: 50000 }] }), '무료~50,000원');
	assert.equal(raceListFee({ ...race, distances: [{ fee: null }] }), '');
	assert.equal(raceListFee({ ...race, scheduleUnderReview: true }), '');
	assert.equal(raceListFee({ ...race, status: 'cancelled' }), '');
});

test('a registration countdown never falls back to the event date', () => {
	const race = { status: 'registration_open', daysUntilRace: 12 };
	assert.deepEqual(arenaDday(race), { value: null, urgent: false });
	assert.deepEqual(arenaDday({ ...race, daysUntilRegistrationEnd: 0 }), { value: 0, urgent: true });
	assert.deepEqual(arenaDday({ ...race, daysUntilRegistrationEnd: 4 }), { value: 4, urgent: true });
	assert.equal(arenaDday({ ...race, daysUntilRegistrationEnd: -1 }).urgent, false);
	assert.equal(arenaDday({ ...race, daysUntilRegistrationEnd: 4, scheduleUnderReview: true }).value, null);
});


test('접수 검토 중에는 마감 카운트다운을 숨기고 확인한 일반 참가비는 남긴다', () => {
    const race = {
        status: 'upcoming', registrationReview: true, daysUntilRace: 20,
        daysUntilRegistrationEnd: 1, distances: [{ name: '5km', fee: 25000 }],
    };
    assert.deepEqual(arenaDday(race), { value: null, urgent: false });
    assert.equal(raceListFee(race, 'full'), '25,000원');
});
