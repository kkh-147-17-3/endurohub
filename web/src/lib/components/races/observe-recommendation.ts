import { trackRecommendation } from '$lib/analytics';

export function observeRecommendation(node: HTMLAnchorElement, placement: { id: number; position: number; strategy: Parameters<typeof trackRecommendation>[3] }) {
	let seen = false;
	let inView = false;
	function impression() {
		if (seen || document.hidden) return;
		seen = true;
		trackRecommendation('impression', placement.id, placement.position, placement.strategy);
	}
	function onVisibility() {
		if (inView) impression();
	}
	function onClick() {
		impression();
		trackRecommendation('click', placement.id, placement.position, placement.strategy);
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
