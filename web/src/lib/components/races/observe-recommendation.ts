import { trackRaceAction, trackRecommendation } from '$lib/analytics';

// Count exposure once when at least half of the control is visible, or on first use.
export function observeExposure(node: HTMLElement, callbacks: { impression: () => void; click?: () => void }) {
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
	function onClick() {
		impression();
		callbacks.click?.();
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

export function observeRecommendation(node: HTMLAnchorElement, placement: { id: number; position: number; strategy: Parameters<typeof trackRecommendation>[3] }) {
	return observeExposure(node, {
		impression() {
			if (placement.strategy === 'next_edition') trackRaceAction('edition_view');
			trackRecommendation('impression', placement.id, placement.position, placement.strategy);
		},
		click() {
			if (placement.strategy === 'next_edition') trackRaceAction('edition_click');
			trackRecommendation('click', placement.id, placement.position, placement.strategy);
		}
	});
}
