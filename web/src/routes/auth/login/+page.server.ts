import { fail, redirect } from '@sveltejs/kit';
import type { Actions, PageServerLoad } from './$types';
import { apiFetch } from '$lib/api';
import { APP_URL } from '$lib/env';
import { AUTH_RETURN_COOKIE, authReturnPath } from '$lib/auth-return';
import type { OAuthLoginResponse } from '$lib/types';

const providerHosts: Record<string, string> = {
	kakao: 'kauth.kakao.com',
	naver: 'nid.naver.com',
	google: 'accounts.google.com'
};

function returnFrom(url: URL) {
	return authReturnPath(url.searchParams.get('next') ?? url.searchParams.get('redirect'));
}

function raceContext(path: string) {
	const match = /^\/races\/([^/?#]+)#(reviews|edition-alert|registration-alert)$/.exec(path);
	if (!match) return null;
	try {
		const title = decodeURIComponent(match[1]).replace(/-+/g, ' ').trim();
		if (!title || /[/\\#?\x00-\x1f]/.test(title)) return null;
		const action = match[2] === 'reviews' ? '리뷰와 기록 작성'
			: match[2] === 'edition-alert' ? '다음 회차 알림 신청' : '접수 알림 설정';
		return { title, action };
	} catch {
		return null;
	}
}

export const load: PageServerLoad = ({ url }) => {
	const returnTo = returnFrom(url);
	return { returnTo, race: raceContext(returnTo) };
};

export const actions: Actions = {
	default: async ({ request, url, cookies }) => {
		const form = await request.formData();
		const provider = String(form.get('provider') ?? '');
		if (!Object.hasOwn(providerHosts, provider)) {
			return fail(400, { error: '로그인할 소셜 계정을 선택해 주세요.' });
		}

		let target: URL;
		try {
			const redirectUri = (APP_URL.replace(/\/$/, '') || url.origin) + '/auth/' + provider + '/callback';
			const result = await apiFetch<OAuthLoginResponse>('/auth/' + provider + '/login/', {
				method: 'POST',
				body: { redirect_uri: redirectUri }
			});
			target = new URL(result.authorizeUrl);
			if (target.protocol !== 'https:' || target.host !== providerHosts[provider]) {
				return fail(502, { error: '소셜 계정에 연결할 수 없습니다. 다시 시도해 주세요.' });
			}
		} catch {
			return fail(502, { error: '소셜 계정에 연결할 수 없습니다. 다시 시도해 주세요.' });
		}

		const path = returnFrom(url);
		const returnTo = path === '/mypage' && form.get('section') === 'email-settings'
			? '/mypage#email-settings' : path;
		if (returnTo === '/') {
			cookies.delete(AUTH_RETURN_COOKIE, { path: '/auth' });
		} else {
			cookies.set(AUTH_RETURN_COOKIE, returnTo, {
				path: '/auth',
				httpOnly: true,
				secure: url.protocol === 'https:',
				sameSite: 'lax',
				maxAge: 60 * 30
			});
		}
		redirect(303, target.href);
	}
};
