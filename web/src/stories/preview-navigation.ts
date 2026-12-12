import { page } from '$app/state';
import type { AuthUser } from '$lib/types';
import { layoutData, referenceDate } from './capsule-fixtures';

const toolPaths = '^/(?:tools(?:/(?:pace-calculator|vo2max|race-predictor|training-plan))?|running-terms)/?(?:[?#].*)?$';

function setPreviewUrl(target: string | URL) {
	Object.assign(page, { url: new URL(target, page.url) });
}

export function previewRoute(path: string, user: AuthUser | null = null, date = referenceDate) {
	const url = new URL(path, 'https://storybook.invalid');
	const snapshot = {
		url, status: 200, error: null, params: {}, route: { id: url.pathname },
		state: {}, form: null, data: layoutData(user, date)
	};
	return {
		sveltekit_experimental: {
			stores: { page: snapshot, navigating: null, updated: false },
			state: { page: snapshot },
			navigation: { goto: setPreviewUrl, afterNavigate: { from: null, type: 'enter' } },
			hrefs: {
				[toolPaths]: { asRegex: true, callback: setPreviewUrl },
				'^/(?:calendar|notice|races/year/2026|races/[a-z0-9-]+)(?:[?#].*)?$': { asRegex: true, callback: setPreviewUrl }
			}
		}
	};
}
