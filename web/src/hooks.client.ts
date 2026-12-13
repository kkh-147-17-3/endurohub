import * as Sentry from '@sentry/sveltekit';
import type { HandleClientError } from '@sveltejs/kit';
import { pendingYearSchedule } from '$lib/year-recovery';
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
	const yearSchedule = pendingYearSchedule(document, event.url, status);
	return yearSchedule ? { message, yearSchedule } : { message };
};

export const handleError = env.PUBLIC_SENTRY_DSN
	? Sentry.handleErrorWithSentry(reportClientError)
	: reportClientError;
