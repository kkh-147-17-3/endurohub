import type { PageServerLoad } from './$types';
import { error, redirect } from '@sveltejs/kit';
import { kstTodayStr } from '$lib/date';
import { calendarRequest } from '$lib/seo/calendar-url';

export const load: PageServerLoad = ({ url }) => {
	const request = calendarRequest(url, kstTodayStr());
	if (!request) error(404, '유효하지 않은 연도 또는 월입니다.');
	redirect(request.status, request.redirectTo ?? request.canonical);
};
