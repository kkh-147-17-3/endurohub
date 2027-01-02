import test from 'node:test';
import assert from 'node:assert/strict';
import { dsBadgeStatus, BADGE_LABELS } from '../src/lib/components/eh/meta.ts';

test('finished races have their own completed label', () => {
  assert.equal(dsBadgeStatus('finished'), 'finished');
  assert.equal(BADGE_LABELS.finished, '대회 종료');
});

test('sport labels and codes match the race categories', async () => {
  const { SPORT_META } = await import('../src/lib/components/eh/meta.ts');
  assert.deepEqual(Object.values(SPORT_META).map(({label, ko}) => [label, ko]), [
    ['RUN', '마라톤'], ['TRL', '트레일러닝'], ['CYC', '자전거'], ['SWIM', '수영'], ['TRI', '철인3종']
  ]);
});

test('fees use won with grouped digits and distinguish free', async () => {
  const { arenaFeeShort } = await import('../src/lib/arena.ts');
  assert.equal(arenaFeeShort(5000), '5,000원');
  assert.equal(arenaFeeShort(0), '무료');
});

test('setting the theme updates browser chrome color', async () => {
  const { setTheme } = await import('../src/lib/theme.ts');
  const meta = { content: '' };
  globalThis.document = { documentElement: { setAttribute() {} }, querySelector: () => meta };
  globalThis.localStorage = { setItem() {} };
  try { setTheme('dark'); assert.equal(meta.content, '#141817'); }
  finally { delete globalThis.document; delete globalThis.localStorage; }
});

test('upcoming registration uses the agreed label', () => {
  assert.equal(BADGE_LABELS.upcoming, '접수 예정');
});
