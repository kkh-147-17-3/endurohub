import { error, redirect, type Handle } from '@sveltejs/kit';
import crypto from 'node:crypto';
import * as Sentry from '@sentry/sveltekit';
import { env } from '$env/dynamic/private';
import { sequence } from '@sveltejs/kit/hooks';
import { ADMIN_SECRET } from '$lib/env';
import { djangoAdminNextUrl } from '$lib/server/admin-login';

if (env.SENTRY_DSN) {
	Sentry.init({
		dsn: env.SENTRY_DSN,
		tracesSampleRate: 0.1,
		profilesSampleRate: 0.1,
	});
}

const SESSION_COOKIE = 'ehub_sid';
const SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 365; // 1 year

function safeClientAddress(event: Parameters<Handle>[0]['event']): string {
	try {
		return event.getClientAddress();
	} catch {
		return '127.0.0.1';
	}
}

const appHandle: Handle = async ({ event, resolve }) => {
	// The XML is identical for all readers. A sitemap fetch must not issue a session cookie.
	if (event.route.id === '/sitemap.xml') return resolve(event);

	if (event.url.pathname.startsWith('/auth/')) {
		event.setHeaders({ 'x-robots-tag': 'noindex' });
	}

	// Extract client IP from request headers for forwarding to Django API
	const forwardedFor = event.request.headers.get('x-forwarded-for');
	const realIp = event.request.headers.get('x-real-ip');
	// Visitors can forge x-forwarded-for, and behind the Cloudflare tunnel x-real-ip is
	// the tunnel itself. Limits need the address Cloudflare reports.
	event.locals.proxyIp = event.request.headers.get('cf-connecting-ip') || realIp || '';
	event.locals.clientIp = forwardedFor?.split(',')[0]?.trim() || realIp || safeClientAddress(event);

	// Forward the original User-Agent to the API so server-side analytics can
	// distinguish crawlers (the API otherwise only sees the SSR fetch's UA).
	event.locals.userAgent = event.request.headers.get('user-agent') || '';

	// Extract auth token from cookie
	event.locals.authToken = event.cookies.get('auth_token') || '';

	const adminToken = event.cookies.get('admin_token') || '';
	event.locals.isAdmin = !!(ADMIN_SECRET && adminToken && adminToken === ADMIN_SECRET);

	// Layout loads can be skipped by the client and run alongside page loads, so
	// they cannot guard data. Stop here, before any load uses the admin token.
	const routeId = event.route.id ?? '';
	if (!event.locals.isAdmin && (routeId === '/admin' || routeId.startsWith('/admin/'))) {
		if (routeId.startsWith('/admin/api/')) error(403, 'Forbidden');
		redirect(303, `/dj-admin/login/?next=${encodeURIComponent(djangoAdminNextUrl(event.url))}`);
	}

	// Ensure anonymous session ID exists for analytics, and forward it to Django API
	// on the same request (Set-Cookie reaches the browser only after the response,
	// so we must populate locals.sessionId synchronously when minting a new ID).
	let sessionId = event.cookies.get(SESSION_COOKIE);
	if (!sessionId) {
		sessionId = crypto.randomUUID();
		event.cookies.set(SESSION_COOKIE, sessionId, {
			path: '/',
			httpOnly: false,
			secure: false,
			sameSite: 'lax',
			maxAge: SESSION_MAX_AGE_SECONDS,
		});
	}
	event.locals.sessionId = sessionId;

	// Preloading every shared JS chunk overflows nginx's 4 KiB response
	// header buffer. Let the entry modules import their dependencies.
	return resolve(event, {
		preload: ({ type, path }) =>
			type === 'css' || (type === 'js' && (path.includes('/immutable/entry/') || path.includes('/immutable/nodes/')))
	});
};

export const handle: Handle = env.SENTRY_DSN
	? sequence(Sentry.sentryHandle(), appHandle)
	: appHandle;

export const handleError = env.SENTRY_DSN
	? Sentry.handleErrorWithSentry()
	: undefined;
