const LIMIT = 10;

/** Concurrent beacons may arrive out of order. Keep one card's pending events in one DB write. */
export function eventBatches<T extends { eventType: string; properties: Record<string, unknown> }>(pending: T[]): T[][] {
	if (pending.length <= LIMIT) return pending.length ? [pending] : [];
	const groups: T[][] = [];
	const placements = new Map<string, T[]>();
	for (const event of pending) {
		const { list_id, item_id, position } = event.properties;
		if (!list_id || !event.eventType.startsWith('recommendation_')) {
			groups.push([event]);
			continue;
		}
		const key = [list_id, item_id, position].join(':');
		let group = placements.get(key);
		if (!group || group.length === LIMIT) {
			group = [];
			placements.set(key, group);
			groups.push(group);
		}
		group.push(event);
	}

	const batches: T[][] = [];
	for (const group of groups) {
		const last = batches.at(-1);
		if (last && last.length + group.length <= LIMIT) last.push(...group);
		else batches.push(group);
	}
	return batches;
}
