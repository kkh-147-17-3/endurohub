import * as Sentry from '@sentry/sveltekit';
import type { HandleClientError } from '@sveltejs/kit';
import { pendingHomeSchedule, pendingYearSchedule, pendingRaceDetail } from '$lib/year-recovery';
import { env } from '$env/dynamic/public';

if (env.PUBLIC_SENTRY_DSN) {
	Sentry.init({
		dsn: env.PUBLIC_SENTRY_DSN,
		tracesSampleRate: 0.1,
		replaysSessionSampleRate: 0,
		replaysOnErrorSampleRate: 1.0,
		integrations: [Sentry.replayIntegration()],
	});
}

const reportClientError: HandleClientError = ({ error, event, status, message }) => {
	console.error(error);
	const homeSchedule = pendingHomeSchedule(document, event.url, status);
	if (homeSchedule) return { message, homeSchedule };
	const yearSchedule = pendingYearSchedule(document, event.url, status);
	if (yearSchedule) return { message, yearSchedule };
	const raceDetail = pendingRaceDetail(document, event.url, status);
	return raceDetail ? { message, raceDetail } : { message };
};

export const handleError = env.PUBLIC_SENTRY_DSN
	? Sentry.handleErrorWithSentry(reportClientError)
	: reportClientError;
