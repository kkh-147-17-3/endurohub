import type { PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import { coffeeEventPhase } from '../notices';
import type { NoticeDetailResponse } from '../notices';

export interface EventCondition {
	completed: boolean;
	count: number;
}

export interface CoffeeEventStatus {
	period: { startsAt: string; endsAt: string };
	review: EventCondition;
	record: EventCondition;
	completed: boolean;
}

export const load: PageServerLoad = async ({ locals }) => {
	// This custom page still belongs to the notice system, so loading it records
	// a view just like the numeric /notice/[id] detail route does.
	const noticeResponse = await apiFetch<NoticeDetailResponse>(
		'/notices/by-slug/coffee-coupon-event/',
		{ authToken: locals.authToken }
	);

	const event = { notice: noticeResponse.notice, phase: coffeeEventPhase(kstTodayStr()) };
	if (!locals.authToken) return { ...event, participation: null, statusUnavailable: false };

	try {
		const participation = await apiFetch<CoffeeEventStatus>(
			'/rewards/coffee-coupon-event/status/',
			{ authToken: locals.authToken }
		);
		return { ...event, participation, statusUnavailable: false };
	} catch {
		return { ...event, participation: null, statusUnavailable: true };
	}
};
