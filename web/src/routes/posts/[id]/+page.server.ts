import type { PageServerLoad, Actions } from './$types';
import { apiFetch, isApiError } from '$lib/api';
import { fail, redirect } from '@sveltejs/kit';
import type {
	PostDetailResponse, ApiErrors,
	CommentCreateResponse, CommentUpdateResponse, CommentDeleteResponse,
	LikeToggleResponse, PostDeleteResponse, VerifyPasswordResponse
} from '$lib/types';

export const load: PageServerLoad = async ({ params, locals }) => {
	const data = await apiFetch<PostDetailResponse>(`/posts/${encodeURIComponent(params.id)}/`, {
		clientIp: locals.clientIp,
		authToken: locals.authToken || undefined,
		sessionId: locals.sessionId || undefined,
		userAgent: locals.userAgent || undefined,
	});

	// 01 같은 별칭 URL이 별도 문서로 색인되지 않도록 숫자 ID를 정규화한다.
	if (params.id !== String(data.post.id)) {
		redirect(301, `/posts/${data.post.id}`);
	}

	return data;
};

export const actions: Actions = {
	comment: async ({ params, request, locals }) => {
		const formData = await request.formData();
		const body = {
			nickname: (formData.get('nickname') as string) || '익명',
			content: formData.get('content') as string,
			password: (formData.get('password') as string) || '',
			parent_id: formData.get('parent_id') ? Number(formData.get('parent_id')) : null,
		};

		const result = await apiFetch<CommentCreateResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/comments/`,
			{ method: 'POST', body, clientIp: locals.clientIp, authToken: locals.authToken }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });
		return { success: true, comment: (result as CommentCreateResponse).comment };
	},

	updateComment: async ({ params, request, locals }) => {
		const formData = await request.formData();
		const commentId = formData.get('comment_id') as string;
		const body = {
			content: formData.get('content') as string,
			password: (formData.get('password') as string) || '',
		};

		const result = await apiFetch<CommentUpdateResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/comments/${encodeURIComponent(commentId)}/`,
			{ method: 'PUT', body, authToken: locals.authToken }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });
		return { success: true, comment: (result as CommentUpdateResponse).comment };
	},

	deleteComment: async ({ params, request, locals }) => {
		const formData = await request.formData();
		const commentId = formData.get('comment_id') as string;
		const body = { password: (formData.get('password') as string) || '' };

		const result = await apiFetch<CommentDeleteResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/comments/${encodeURIComponent(commentId)}/`,
			{ method: 'DELETE', body, authToken: locals.authToken }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });
		return { success: true };
	},

	like: async ({ params, locals }) => {
		const result = await apiFetch<LikeToggleResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/like/`,
			{ method: 'POST', clientIp: locals.clientIp }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });
		return result;
	},

	delete: async ({ params, request, locals }) => {
		const formData = await request.formData();
		const body = { password: (formData.get('password') as string) || '' };

		const result = await apiFetch<PostDeleteResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/`,
			{ method: 'DELETE', body, authToken: locals.authToken }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });
		redirect(303, '/community');
	},

	verifyEdit: async ({ params, request, locals }) => {
		const formData = await request.formData();
		const body = { password: (formData.get('password') as string) || '' };

		const result = await apiFetch<VerifyPasswordResponse | ApiErrors>(
			`/posts/${encodeURIComponent(params.id)}/verify-password/`,
			{ method: 'POST', body, authToken: locals.authToken }
		);

		if (isApiError(result)) return fail(400, { errors: result.errors });

		const verified = result as VerifyPasswordResponse;
		redirect(303, `/posts/${encodeURIComponent(params.id)}/edit?token=${verified.editToken}`);
	}
};
