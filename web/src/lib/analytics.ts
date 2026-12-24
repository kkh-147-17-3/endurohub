/**
 * 프론트엔드 이벤트 트래킹 — GA4 커스텀 이벤트 + 자체 API 동시 전송
 */

import { capturePostHogEvent } from '$lib/posthog';
import type { FirstCardContext } from '$lib/first-card';

type EventProperties = Record<string, string | number | boolean | null | undefined>;

function sendToGA(eventType: string, properties: EventProperties) {
	if (typeof gtag === 'function') {
		gtag('event', eventType, properties);
	}
}

function getCommonProperties(): EventProperties {
	if (typeof window === 'undefined') {
		return {};
	}

	return {
		page_path: window.location.pathname
	};
}

interface QueueItem {
	eventType: string;
	properties: EventProperties;
	retries: number;
}

const MAX_RETRIES = 2;
const queue: QueueItem[] = [];
let flushTimer: ReturnType<typeof setTimeout> | null = null;

function sendToAPI(eventType: string, properties: EventProperties) {
	queue.push({ eventType, properties, retries: 0 });

	if (flushTimer) return;
	flushTimer = setTimeout(flushQueue, 2000);
}

function requeueBatch(batch: QueueItem[]) {
	const retryable = batch.filter((e) => e.retries < MAX_RETRIES);
	if (retryable.length === 0) return;

	for (const item of retryable) {
		item.retries++;
		queue.push(item);
	}
	if (!flushTimer) {
		flushTimer = setTimeout(flushQueue, 5000);
	}
}

function flushQueue() {
	if (flushTimer) clearTimeout(flushTimer);
	flushTimer = null;
	// Django accepts at most ten events. Drain every pending batch, including
	// the tail when the tab is hidden, without consuming retries in this loop.
	const pending = queue.splice(0);
	for (let offset = 0; offset < pending.length; offset += 10) {
		sendBatch(pending.slice(offset, offset + 10));
	}
}

function sendBatch(batch: QueueItem[]) {
	const payload = JSON.stringify(
		batch.map((e) => ({ event_type: e.eventType, properties: e.properties }))
	);

	if (navigator.sendBeacon) {
		const sent = navigator.sendBeacon('/api/v1/events/', new Blob([payload], { type: 'application/json' }));
		if (!sent) {
			requeueBatch(batch);
		}
	} else {
		fetch('/api/v1/events/', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: payload,
			keepalive: true
		}).catch(() => {
			requeueBatch(batch);
		});
	}
}

/** GA and PostHog handle their own page views. Keep the local metric URL-free. */
export function recordBrowserVisit(route: string | null) {
	if (!route || /^\/(admin|auth)(\/|$)/.test(route)) return;
	sendToAPI('page_view', route === '/races/[slug]' ? { section: 'race_detail' } : {});
}

export function track(eventType: string, properties: EventProperties = {}) {
	const enrichedProperties = {
		...getCommonProperties(),
		...properties
	};

	sendToGA(eventType, enrichedProperties);
	sendToAPI(eventType, enrichedProperties);
	capturePostHogEvent(eventType, enrichedProperties);
}

/**
 * 외부 링크 클릭 추적
 */
export function trackOutboundClick(url: string, label?: string) {
	track('outbound_click', { url, label: label || '' });
}

/**
 * 페이지 이탈 시 큐에 남은 이벤트를 즉시 전송
 */
if (typeof window !== 'undefined') {
	document.addEventListener('visibilitychange', () => {
		if (document.visibilityState === 'hidden') {
			flushQueue();
		}
	});
}

/** Keep placement analytics first-party and separate from search/profile data. */
export function trackRecommendation(
	kind: 'impression' | 'click' | 'arrival', id: number, position: number,
	strategy: 'personalized' | 'popular' | 'related' | 'next_edition' | 'nearby',
	context?: FirstCardContext
) {
	sendToAPI('recommendation_' + kind, {
		...context,
		item_type: 'race', item_id: String(id), position, strategy,
		surface: strategy === 'popular' || strategy === 'personalized' ? 'home' : 'detail'
	});
}

/** Only send the action name to our API. No URL, race, personal time or account. */
export function trackRaceAction(action:
	| 'edition_view'
	| 'edition_click'
	| 'past_official'
	| 'past_recap'
	| 'plan_view'
	| 'plan_open'
	| 'plan_result'
	| 'plan_save'
	| 'plan_copy'
	| 'plan_share'
	| 'compare_open'
	| 'compare_copy'
	| 'compare_share'
	| 'compare_received'
) {
	sendToAPI(action, {});
}
