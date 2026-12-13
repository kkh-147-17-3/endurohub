import { apiFetch } from '$lib/api';
import { parseComparison, resolveComparison } from '$lib/race-compare';
import type { Race } from '$lib/types';
import type { PageServerLoad } from './$types';

type Preview = { results: Race[]; aliases: Record<string, number> };

export const load: PageServerLoad = async ({ params, locals, setHeaders }) => {
	// The link carries public choices only. Favorite status belongs to the viewer.
	setHeaders({ 'cache-control': 'private, no-store' });
	const picks = parseComparison(params.picks);
	if (!picks) return { items: [], missing: 0, problem: 'invalid' as const };
	try {
		const preview = await apiFetch<Preview>('/races/favorites/preview/', {
			method: 'POST', body: { ids: picks.map(pick => pick.id) },
			authToken: locals.authToken || undefined, userAgent: locals.userAgent || undefined,
		});
		if (!Array.isArray(preview.results)) throw new Error('Missing comparison results');
		const items = resolveComparison(picks, preview.results, preview.aliases ?? {});
		return { items, missing: picks.length - items.length, problem: null };
	} catch {
		return { items: [], missing: 0, problem: 'unavailable' as const };
	}
};
