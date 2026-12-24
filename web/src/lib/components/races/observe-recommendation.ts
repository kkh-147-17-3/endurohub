import { goto } from '$app/navigation';
import { page } from '$app/state';
import { trackRaceAction, trackRecommendation } from '$lib/analytics';
import { isCalendarNavigation } from '$lib/calendar-filters';
import type { FirstCardContext } from '$lib/first-card';

// Count exposure once when at least half of the control is visible, or on first use.
export function observeExposure(node: HTMLElement, callbacks: { impression: () => void; click?: (event: MouseEvent) => void }) {
	let seen = false;
	let inView = false;
	function impression() {
		if (seen || document.hidden) return;
		seen = true;
		callbacks.impression();
	}
	function onVisibility() {
		if (inView) impression();
	}
	function onClick(event: MouseEvent) {
		impression();
		callbacks.click?.(event);
	}
	const observer = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver(([entry]) => {
		inView = entry.isIntersecting && entry.intersectionRatio >= 0.5;
		onVisibility();
	}, { threshold: 0.5 });
	observer?.observe(node);
	node.addEventListener('click', onClick);
	document.addEventListener('visibilitychange', onVisibility);
	return {
		destroy() {
			observer?.disconnect();
			node.removeEventListener('click', onClick);
			document.removeEventListener('visibilitychange', onVisibility);
		}
	};
}

export function observeRecommendation(node: HTMLAnchorElement, placement: {
	id: number;
	position: number;
	strategy: Parameters<typeof trackRecommendation>[3];
	context?: FirstCardContext;
}) {
	const { id, position, strategy, context } = placement;
	return observeExposure(node, {
		impression() {
			if (strategy === 'next_edition') trackRaceAction('edition_view');
			trackRecommendation('impression', id, position, strategy, context);
		},
		click(event) {
			if (strategy === 'next_edition') trackRaceAction('edition_click');
			const click = context && { ...context, click_id: crypto.randomUUID() };
			trackRecommendation('click', id, position, strategy, click);
			if (click?.scope !== 'all' || click.sort !== 'recommended' || !isCalendarNavigation(event)) return;

			// Keep the ID in this navigation only. Reloads and history never replay an arrival.
			event.preventDefault();
			void goto(node.href).then(() => {
				if (page.status === 200 && page.route.id === '/races/[slug]' && page.data.race?.id === id) {
					trackRecommendation('arrival', id, position, strategy, click);
				}
			});
		}
	});
}
