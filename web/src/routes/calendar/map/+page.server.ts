import type { PageServerLoad } from './$types';
import { redirect } from '@sveltejs/kit';

export const load: PageServerLoad = ({ url }) => {
	const params = new URLSearchParams(url.search);
	params.delete('view');
	redirect(301, '/calendar' + (params.size ? '?' + params : ''));
};
