import assert from 'node:assert/strict';
import test from 'node:test';
import * as auth from '../src/lib/auth-return.ts';

test('race return context includes ordinary race paths and known actions', () => {
    assert.equal(typeof auth.raceContext, 'function');
    assert.deepEqual(auth.raceContext('/races/spring-run?source=calendar'), { title: 'spring run', action: null });
    assert.deepEqual(auth.raceContext('/races/spring-run#reviews'), { title: 'spring run', action: '리뷰와 기록 작성' });
    assert.equal(auth.raceContext('/races/spring-run/other'), null);
});
