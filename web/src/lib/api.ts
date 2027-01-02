import { API_URL_INTERNAL } from '$lib/env';
import { error } from '@sveltejs/kit';
import type { ApiErrors } from '$lib/types';

const READ_TIMEOUT_MS = 10_000;
// A write may upload images or send mail. Giving up early would invite a second submission.
const WRITE_TIMEOUT_MS = 60_000;

/**
 * Build the full API URL for server-side fetches.
 * Always uses the internal Docker network URL (e.g. http://api:8000).
 */
function buildUrl(path: string, params?: Record<string, string | string[] | number | null | undefined>): string {
	const base = API_URL_INTERNAL.replace(/\/$/, '');
	const url = new URL(`${base}/api/v1${path}`);

	if (params) {
		for (const [key, value] of Object.entries(params)) {
			if (value === null || value === undefined || value === '') continue;
			if (Array.isArray(value)) {
				for (const v of value) {
					url.searchParams.append(key, v);
				}
			} else {
				url.searchParams.set(key, String(value));
			}
		}
	}

	return url.toString();
}

/** Give every rejected write an `errors` field, so no caller can mistake it for success. */
function writeErrors(body: unknown, status: number): ApiErrors {
	if (isApiError(body) && body.errors && Object.keys(body.errors).length) return body;
	const { error: reason, message, detail } = (body ?? {}) as Record<string, unknown>;
	const text = [reason, message, detail].find((value) => typeof value === 'string' && /[가-힣]/.test(value));
	return { errors: { request: [
		status === 401 ? '로그인이 만료되었습니다. 다시 로그인해 주세요.'
			: (text as string | undefined) ?? '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.'
	] } };
}

export interface FetchOptions {
	signal?: AbortSignal;
	method?: string;
	body?: unknown;
	headers?: Record<string, string>;
	clientIp?: string;
	authToken?: string;
	sessionId?: string;
	userAgent?: string;
}

/**
 * Server-side API fetch wrapper.
 * Use this in +page.server.ts load() functions and form actions.
 *
 * - Automatically uses the internal API URL
 * - Forwards X-Forwarded-For header for IP-based features
 * - Gives up after 10 seconds (60 for writes), or earlier when the caller's signal aborts
 * - Returns a rejected write as `{ errors }`; check it with isApiError()
 */
export async function apiFetch<T>(
	path: string,
	options: FetchOptions = {},
	params?: Record<string, string | string[] | number | null | undefined>
): Promise<T> {
	const url = buildUrl(path, params);
	const headers: Record<string, string> = {
		'Accept': 'application/json',
		...options.headers
	};

	if (options.clientIp) {
		headers['X-Forwarded-For'] = options.clientIp;
	}

	if (options.authToken) {
		headers['Authorization'] = `Bearer ${options.authToken}`;
	}

	if (options.sessionId) {
		headers['X-Session-Id'] = options.sessionId;
	}

	if (options.userAgent) {
		headers['X-Forwarded-User-Agent'] = options.userAgent;
	}

	const reading = (options.method || 'GET').toUpperCase() === 'GET';
	const timeout = AbortSignal.timeout(reading ? READ_TIMEOUT_MS : WRITE_TIMEOUT_MS);
	const fetchOptions: RequestInit = {
		method: options.method || 'GET',
		signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
		headers
	};

	if (options.body !== undefined) {
		if (options.body instanceof FormData) {
			// Let the browser set Content-Type with boundary for multipart
			fetchOptions.body = options.body;
		} else {
			headers['Content-Type'] = 'application/json';
			fetchOptions.body = JSON.stringify(options.body);
		}
	}

	let response: Response;
	try {
		response = await fetch(url, fetchOptions);
	} catch (err) {
		console.error(`[apiFetch] FETCH ERROR for ${fetchOptions.method} ${path}:`, err);
		if (err instanceof Error && 'cause' in err) {
			console.error(`[apiFetch] cause:`, (err as { cause: unknown }).cause);
		}
		throw err;
	}

	if (!response.ok) {
		// A failed read has no page data. Form actions still use JSON error
		// bodies to render field validation and the API's own message.
		if (fetchOptions.method?.toUpperCase() === 'GET' || response.status === 404) {
			await response.body?.cancel();
			error(response.status, { message: response.status === 404 ? 'Not found.' : `API error: ${response.status}` });
		}

		// Try to parse error response body
		try {
			return writeErrors(await response.json(), response.status) as T;
		} catch {
			console.error(`[apiFetch] HTTP ${response.status} for ${fetchOptions.method} ${path}`);
			error(response.status, { message: `API error: ${response.status}` });
		}
	}

	return response.json() as Promise<T>;
}

/**
 * Check if a response is an API error (has errors field).
 */
export function isApiError(response: unknown): response is ApiErrors {
	return (
		typeof response === 'object' &&
		response !== null &&
		'errors' in response &&
		typeof (response as ApiErrors).errors === 'object'
	);
}

