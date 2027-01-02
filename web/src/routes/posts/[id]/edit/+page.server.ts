import type { PageServerLoad, Actions } from './$types';
import { apiFetch, isApiError } from '$lib/api';
import { fail, redirect } from '@sveltejs/kit';
import type { PostUpdateResponse, PostRacesResponse, ApiErrors } from '$lib/types';

export const load: PageServerLoad = async ({ params, url }) => {
	const editToken = url.searchParams.get('token');
	if (!editToken) {
		redirect(303, `/posts/${encodeURIComponent(params.id)}`);
	}

	// Fetch post detail and available races in parallel
	const [postData, racesData] = await Promise.all([
		apiFetch<{ post: import('$lib/types').Post }>(`/posts/${encodeURIComponent(params.id)}/`),
		apiFetch<PostRacesResponse>('/posts/races/')
	]);

	// Keep existing tags visible even if the race is outside the suggestions.
	const options = new Map(racesData.races.map((race) => [race.id, race]));
	for (const race of postData.post.taggedRaces ?? []) {
		if (!options.has(race.id)) options.set(race.id, { ...race, raceDate: '' });
	}
	return {
		post: postData.post,
		races: [...options.values()],
		editToken
	};
};

export const actions: Actions = {
	default: async ({ params, request, locals }) => {
		const formData = await request.formData();
		const editToken = formData.get('edit_token') as string;

		// Build FormData to forward to Django API
		const apiFormData = new FormData();
		apiFormData.append('nickname', (formData.get('nickname') as string) || '');
		apiFormData.append('title', formData.get('title') as string);
		apiFormData.append('content', formData.get('content') as string);
		apiFormData.append('edit_token', editToken);
		const category = formData.get('category') as string;
		if (category) apiFormData.append('category', category);

		// Race IDs (repeated key for DRF ListField)
		const raceIds = formData.getAll('race_ids');
		raceIds.forEach((id) => {
			apiFormData.append('race_ids', id as string);
		});

		// An unchecked attachment is retained, including when no controls were sent.
		for (const path of formData.getAll('remove_images')) {
			if (typeof path === 'string') apiFormData.append('remove_images', path);
		}

		// New image files (repeated key for DRF getlist)
		const images = formData.getAll('images');
		images.forEach((file) => {
			if (file instanceof File && file.size > 0) {
				apiFormData.append('images', file);
			}
		});

		const result = await apiFetch<PostUpdateResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/`,
			{ method: 'PUT', body: apiFormData, authToken: locals.authToken }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });

		redirect(303, `/posts/${encodeURIComponent(params.id)}`);
	}
};
