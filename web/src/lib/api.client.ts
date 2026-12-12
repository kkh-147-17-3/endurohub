import type { ApiErrors } from '$lib/types';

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

/**
 * Client-side API fetch wrapper.
 * Use this in Svelte components for client-side interactions (likes, etc.).
 * Routes through nginx proxy at /api.
 */
export class ClientApiError extends Error {}

export async function clientApiFetch<T>(
	path: string,
	options: {
		method?: string;
		signal?: AbortSignal;
		body?: unknown;
	} = {}
): Promise<T> {
	const headers: Record<string, string> = {
		'Accept': 'application/json'
	};

	const fetchOptions: RequestInit = {
		signal: options.signal,
		method: options.method || 'GET',
		headers
	};

	if (options.body !== undefined) {
		if (options.body instanceof FormData) {
			fetchOptions.body = options.body;
		} else {
			headers['Content-Type'] = 'application/json';
			fetchOptions.body = JSON.stringify(options.body);
		}
	}

	fetchOptions.credentials = 'include';

	const response = await fetch(`/api/v1${path}`, fetchOptions);
	const result = await response.json();
	// Structured validation errors are handled by the corresponding fields.
	if (!response.ok && !isApiError(result)) {
		const detail = result?.error || result?.detail || result?.message;
		throw new ClientApiError(
			typeof detail === 'string' && /[가-힣]/.test(detail) ? detail
			: response.status === 404 ? '요청한 글을 찾을 수 없습니다.'
			: '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.'
		);
	}
	return result as T;
}
