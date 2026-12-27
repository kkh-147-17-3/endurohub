import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import assert from 'node:assert/strict';

const template = readFileSync(new URL('../api/templates/races/monthly_guide.html', import.meta.url), 'utf8');

test('월별 일정의 목차는 이전 해시와 관계없이 위아래 스크롤과 문서 끝을 따라간다', () => {
  const handlers = {};
  const window = { innerHeight: 800, scrollY: 0, location: { hash: '#schedule-2' } };
  const offsets = [480, 1300, 2200, 2900];
  const links = offsets.map((_, i) => ({
    getAttribute: () => '#schedule-' + (i + 1),
    setAttribute(key, value) { this[key] = value; },
    removeAttribute(key) { delete this[key]; },
  }));
  const document = {
    documentElement: { scrollHeight: 3400 },
    querySelectorAll: selector => selector.includes('.eh-index') ? links : [],
    getElementById: id => ({
      getBoundingClientRect: () => ({top: offsets[Number(id.split('-')[1]) - 1] - window.scrollY}),
    }),
  };
  const code = template.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? '';
  runInNewContext(code, {
    window, document, addEventListener: (event, fn) => { handlers[event] = fn; },
    requestAnimationFrame: fn => fn(),
  });
  const active = () => links.flatMap((link, i) => link['aria-current'] === 'location' ? [i+1] : []);
  assert.deepEqual(active(), [1]);
  for (const [top, current] of [[1240, 2], [2100, 3], [2600, 4], [1650, 2], [0, 1]]) {
    window.scrollY = top;
    handlers.scroll();
    assert.deepEqual(active(), [current]);
    assert.equal(window.location.hash, '#schedule-2');
  }
});
