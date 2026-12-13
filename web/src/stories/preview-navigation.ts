import { SPORT_LANDINGS } from '$lib/seo/sport-landing';
import { page } from '$app/state';
import type { AuthUser } from '$lib/types';
import { tick } from 'svelte';
import { layoutData, referenceDate } from './capsule-fixtures';

const toolPaths = '^/(?:tools(?:/(?:pace-calculator|vo2max|race-predictor|training-plan))?|running-terms)/?(?:[?#].*)?$';

function routeId(path: string) {
	if (SPORT_LANDINGS.some(sport => sport.path === path)) return '/(sports)' + path;
	if (path.startsWith('/races/year/')) return '/races/year/[year]';
	if (path.startsWith('/races/')) return '/races/[slug]';
	return path;
}

export function scrollToPreviewAnchor(url: URL) {
	if (url.hash) document.getElementById(url.hash.slice(1))?.scrollIntoView();
}

async function setPreviewUrl(target: string | URL) {
	const url = new URL(target, page.url);
	if (url.pathname !== page.url.pathname) {
		document.querySelector<HTMLDialogElement>('dialog.eh-sheet[open]')?.close();
		window.scrollTo(0, 0);
	}
	Object.assign(page, { url, route: { id: routeId(url.pathname) } });
	if (url.hash) {
		await tick();
		scrollToPreviewAnchor(url);
	}
}

export function previewRoute(path: string, user: AuthUser | null = null, date = referenceDate) {
	const url = new URL(path, 'https://storybook.invalid');
	const snapshot = {
		url, status: 200, error: null, params: {}, route: { id: routeId(url.pathname) },
		state: {}, form: null, data: layoutData(user, date)
	};
	return {
		sveltekit_experimental: {
			stores: { page: snapshot, navigating: null, updated: false },
			state: { page: snapshot },
			navigation: { goto: setPreviewUrl, afterNavigate: { from: null, type: 'enter' } },
			hrefs: {
				...Object.fromEntries(SPORT_LANDINGS.map(({ path }) => [path, { callback: setPreviewUrl }])),
				'#distances': { callback: setPreviewUrl },
				[toolPaths]: { asRegex: true, callback: setPreviewUrl },
				'^/(?:calendar|notice|timeline|auth/login|community|races|races/year/[0-9]{4}|races/[a-z0-9-]+)?(?:[?#].*)?$': { asRegex: true, callback: setPreviewUrl }
			}
		}
	};
}
