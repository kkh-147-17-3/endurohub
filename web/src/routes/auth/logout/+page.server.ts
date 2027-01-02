import type { Actions } from './$types';
import { redirect } from '@sveltejs/kit';
import { apiFetch } from '$lib/api';
import { AUTH_RETURN_COOKIE, OAUTH_STATE_COOKIE } from '$lib/auth-return';

export const actions: Actions = {
	default: async ({ cookies }) => {
		const authToken = cookies.get('auth_token');
		if (authToken) {
			try {
				await apiFetch('/auth/logout/', { method: 'POST', authToken, signal: AbortSignal.timeout(3000) });
			} catch {
				// This browser signs out even when the server cannot be reached.
			}
		}
		for (const name of ['auth_token', 'pending_social_token', 'pending_social_email', 'eh_evt']) {
			cookies.delete(name, { path: '/' });
		}
		for (const name of [AUTH_RETURN_COOKIE, OAUTH_STATE_COOKIE]) {
			cookies.delete(name, { path: '/auth' });
		}
		redirect(303, '/');
	}
};
