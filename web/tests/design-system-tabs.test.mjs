import test from 'node:test';
import assert from 'node:assert/strict';
import { nextEnabledTab } from '../src/lib/components/eh/tabKeys.ts';

test('arrow keys wrap and skip disabled tabs', () => {
  const items = [{disabled:false}, {disabled:true}, {disabled:false}];
  assert.equal(nextEnabledTab(items, 0, 'ArrowRight'), 2);
  assert.equal(nextEnabledTab(items, 0, 'ArrowLeft'), 2);
  assert.equal(nextEnabledTab(items, 0, 'End'), 2);
  assert.equal(nextEnabledTab([{disabled:true}], 0, 'Home'), null);
});
