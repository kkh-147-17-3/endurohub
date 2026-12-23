import { afterNavigate } from '$app/navigation';

/** Retain the list's filters on same-tab visits. Direct links use the unfiltered list. */
export function listReturnHref(path: '/community' | '/notice' | '/admin/races') {
	let href = $state<string>(path);
	afterNavigate(({ from }) => {
		if (from?.url.pathname === path) href = path + from.url.search;
	});
	return () => href;
}
