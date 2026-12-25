import assert from 'node:assert/strict';
import { test } from 'node:test';
import { eventBatches } from '../src/lib/analytics-batches.ts';

const page = { eventType: 'page_view', properties: {} };
const card = (kind, position, list = 'all') => ({
    eventType: 'recommendation_' + kind,
    properties: { list_id: list, position, item_id: String(700 + position) }
});

test('concurrent beacons cannot reverse the ninth card funnel within a flush', () => {
    const views = [2, 3, 1, 6, 4, 7, 9, 8, 5].map(n => card('impression', n));
    const click = card('click', 9);
    const arrival = card('arrival', 9);
    const pending = Object.freeze([page, page, ...views, click, page, arrival]);
    const batches = eventBatches(pending);
    assert.ok(batches.every(batch => batch.length <= 10));
    assert.deepEqual(batches.find(batch => batch.includes(click)).filter(e => e.properties.position === 9),
        [views[6], click, arrival]);
    assert.equal(batches.flat().length, pending.length);
    for (const e of new Set(pending)) {
        assert.equal(batches.flat().filter(v => v === e).length, pending.filter(v => v === e).length);
    }
});

test('the same race in two lists has independent batches and small queues retain order', () => {
    const local = card('impression', 1, 'nearby');
    const view = card('impression', 1);
    const click = card('click', 1);
    const arrival = card('arrival', 1);
    const small = [view, local, page, click, arrival];
    assert.deepEqual(eventBatches(small), [small]);
    const initial = [...Array(9).fill(page), local];
    assert.deepEqual(eventBatches([...initial, view, click, arrival]), [initial, [view, click, arrival]]);
});

test('ordinary events and repeated use of one link respect the ten-event API limit', () => {
    for (const make of [() => page, () => card('click', 1)]) {
        const pending = Array.from({ length: 23 }, make);
        const batches = eventBatches(pending);
        assert.deepEqual(batches.map(b => b.length), [10, 10, 3]);
        assert.deepEqual(batches.flat(), pending);
    }
    assert.deepEqual(eventBatches([]), []);
});
