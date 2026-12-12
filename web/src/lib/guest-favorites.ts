/** Browser bookmarks contain public race IDs only, never a cached race or account. */
export const GUEST_FAVORITES_KEY = 'endurohub.guest-favorites.v1';
export const GUEST_LIMIT = 50;

export function readGuestIds(storage: Pick<Storage, 'getItem'>): number[] {
	const value: unknown = JSON.parse(storage.getItem(GUEST_FAVORITES_KEY) ?? '[]');
	if (!Array.isArray(value)) throw new Error('Invalid favorites');
	return [...new Set<number>(value.filter(id => Number.isSafeInteger(id) && id > 0))].slice(0, GUEST_LIMIT);
}

/** Read at mutation time so an async import never clears a later save in another tab. */
export function editGuestIds(storage: Storage, change: { add: number } | { remove: number[] }): number[] | null {
	const ids = readGuestIds(storage);
	if ('add' in change) {
		if (ids.includes(change.add)) return ids;
		if (ids.length >= GUEST_LIMIT || !Number.isSafeInteger(change.add) || change.add <= 0) return null;
		ids.unshift(change.add);
	}
	const next = 'remove' in change ? ids.filter(id => !change.remove.includes(id)) : ids;
	if (next.length) storage.setItem(GUEST_FAVORITES_KEY, JSON.stringify(next));
	else storage.removeItem(GUEST_FAVORITES_KEY);
	return next;
}
