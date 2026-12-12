import test from 'node:test';
import assert from 'node:assert/strict';
import { editGuestIds, readGuestIds, GUEST_LIMIT } from '../src/lib/guest-favorites.ts';

function storage(raw = null) {
	return {
		getItem: () => raw,
		setItem: (_, value) => { raw = value; },
		removeItem: () => { raw = null; }
	};
}
test('guest saves store valid IDs only, are idempotent and survive reloads', () => {
	const device = storage('[12,12,-1,0,true,"5",1.2,null,3]');
	assert.deepEqual(readGuestIds(device), [12, 3]);
	assert.deepEqual(editGuestIds(device, { add: 5 }), [5, 12, 3]);
	assert.deepEqual(editGuestIds(device, { add: 5 }), [5, 12, 3]);
	assert.equal(device.getItem(), '[5,12,3]');
});
test('removing acknowledged IDs keeps missing races and new saves from a second tab', () => {
	const device = storage('[1,2]');
	editGuestIds(device, { add: 3 });
	assert.deepEqual(editGuestIds(device, { remove: [1] }), [3, 2]);
	editGuestIds(device, { remove: [2, 3] });
	assert.equal(device.getItem(), null);
});
test('a full or unreadable storage area does not silently discard saved races', () => {
	const device = storage(JSON.stringify(Array.from({ length: GUEST_LIMIT }, (_, i) => i + 1)));
	assert.equal(editGuestIds(device, { add: 100 }), null);
	assert.equal(readGuestIds(device).length, GUEST_LIMIT);
	assert.throws(() => editGuestIds(storage('invalid'), { add: 1 }));
	assert.throws(() => editGuestIds({ ...storage(), setItem() { throw new Error('quota'); } }, { add: 3 }));
});
