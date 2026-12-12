import type { Actions, PageServerLoad } from './$types';
import { apiFetch, isApiError } from '$lib/api';
import { fail, isHttpError, redirect } from '@sveltejs/kit';
import type { ApiErrors, MeResponse, ProfileUpdateResponse } from '$lib/types';
import { emailOptions } from './email-settings';

function parseCheckboxValue(value: FormDataEntryValue | null): boolean {
	return value === 'on' || value === 'true' || value === '1';
}

export const load: PageServerLoad = async ({ locals }) => {
	if (!locals.authToken) {
		redirect(303, '/auth/login');
	}

	const result = await apiFetch<MeResponse>('/auth/me/', {
		authToken: locals.authToken
	}).catch((cause: unknown) => {
		if (isHttpError(cause, 401) || isHttpError(cause, 403)) redirect(303, '/auth/login');
		throw cause;
	});

	if (!result.user) {
		redirect(303, '/auth/login');
	}

	return {
		user: result.user
	};
};

export const actions: Actions = {
	default: async ({ request, locals }) => {
		if (!locals.authToken) {
			redirect(303, '/auth/login');
		}

		const formData = await request.formData();
		const fields = ['email_updates_opt_in', ...emailOptions.map(({ name }) => name)];
		const preferences = Object.fromEntries(
			fields.map((name) => [name, parseCheckboxValue(formData.get(name))])
		);

		const result = await apiFetch<ProfileUpdateResponse | ApiErrors>('/auth/preferences/', {
			method: 'POST',
			body: preferences,
			authToken: locals.authToken
		});

		if (isApiError(result)) {
			return fail(400, { errors: result.errors, preferences });
		}

		return {
			successMessage: result.message,
			user: result.user
		};
	}
};
