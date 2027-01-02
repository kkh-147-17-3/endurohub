import * as Sentry from '@sentry/sveltekit';
import type { HandleClientError } from '@sveltejs/kit';
import { keepServerPage } from '$lib/server-page';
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

const reportClientError: HandleClientError = ({ error, message }) => {
	console.error(error);
	// Kit clears the page as soon as this hook settles, so never settle for a kept page.
	return keepServerPage(document) ? new Promise<never>(() => {}) : { message };
};

export const handleError = env.PUBLIC_SENTRY_DSN
	? Sentry.handleErrorWithSentry(reportClientError)
	: reportClientError;
