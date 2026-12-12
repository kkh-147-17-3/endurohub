import assert from 'node:assert/strict';
import test from 'node:test';
import { courseRows, numericField } from '../src/lib/components/admin/race-edit.ts';

test('editing only the fee keeps the distance, start, and additional course details', () => {
    const original = { name: '일반부', distanceMeter: 12500, fee: 20000, startTime: '08:15', cutoff: '2시간', waves: 2 };
    const rows = courseRows([original]);
    rows[0].fee = 25000;
    assert.deepEqual(rows, [{
        name: '일반부', distance_meter: 12500, fee: 25000, start_time: '08:15', cutoff: '2시간', waves: 2,
    }]);
    assert.equal(original.fee, 20000);
    assert.deepEqual(courseRows(rows), rows);
    assert.deepEqual(courseRows(['10km']), [{ name: '10km' }]);
});

test('coordinates allow decimal degrees, zero and clearing, and reject invalid ranges', () => {
    assert.equal(numericField('latitude', '37.5623'), 37.5623);
    assert.equal(numericField('longitude', '-180'), -180);
    assert.equal(numericField('latitude', '0'), 0);
    assert.equal(numericField('latitude', ''), null);
    assert.throws(() => numericField('latitude', '-91'));
    assert.throws(() => numericField('longitude', '180.0001'));
    assert.throws(() => numericField('longitude', 'NaN'));
});
