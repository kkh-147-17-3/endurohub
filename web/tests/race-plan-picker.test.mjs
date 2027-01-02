import test from 'node:test';
import assert from 'node:assert/strict';
import { filterPlanRaces, planPage } from '../src/lib/tools/race-plan-picker.ts';
const races = [
  { title:'서울 마라톤', region:'서울', date:'2027-04-01', courses:['10km', '풀코스'] },
  { title:'부산 대회', region:'부산', date:'2027-05-01', courses:['하프'] },
];
test('race-plan filters combine query, region, course and month', () => {
  assert.deepEqual(filterPlanRaces(races, {query:'서울마라톤', region:'서울', course:'10km', month:'04'}), [races[0]]);
  assert.deepEqual(filterPlanRaces(races, {query:'', region:'서울', course:'하프', month:''}), []);
});
test('pagination clamps after a result set shrinks', () => {
  assert.deepEqual(planPage(races, 3, 1), {items:[races[1]], page:2, pages:2});
  assert.deepEqual(planPage([], 1, 1), {items:[], page:1, pages:1});
});
