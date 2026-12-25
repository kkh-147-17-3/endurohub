import assert from 'node:assert/strict';
import test from 'node:test';
import { arenaFeeRange } from '../src/lib/arena.ts';

test('일반 참가자 요금 범위에는 지역 할인이 섞이지 않는다', () => {
    const race = { distances: [{name: '5km', fee: 15000, feeOptions: [
        {name:'군민', price:15000, general:false},
        {name:'일반', price:25000, general:true},
        {name:'마라톤화', price:99000, general:true}
    ]}], entryFee: [{distance:'5km', fee:'15000'}]};
    assert.deepEqual(arenaFeeRange(race), {min:25000,max:99000});
    race.distances[0].feeOptions.splice(1);
    assert.deepEqual(arenaFeeRange(race), {min:null,max:null});
});
