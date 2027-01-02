import type { LayoutServerLoad } from './$types';
import { isHttpError } from '@sveltejs/kit';
import {
	APP_NAME,
	APP_URL,
	KAKAO_JAVASCRIPT_KEY,
	NAVER_MAP_CLIENT_ID,
	GOOGLE_ANALYTICS_ID,
	FEEDBACK_FORM_URL,
} from '$lib/env';
import { apiFetch } from '$lib/api';
import { kstTodayStr } from '$lib/date';
import type { MeResponse, AuthUser } from '$lib/types';
import type { PopupActiveResponse, EventBanner } from '$lib/popup';

export const load: LayoutServerLoad = async ({ locals, depends }) => {
	depends('app:auth');
	const { isAdmin } = locals;
	const [currentYear, currentMonth] = kstTodayStr().split('-').map(Number);

	let userUnavailable = false;
	// 팝업은 백엔드에서 60초 캐시하고 관리자 저장 시 즉시 무효화된다.
	// 둘 중 무엇이 실패해도 페이지는 그대로 떠야 하므로 기록만 남긴다.
	const [user, popup] = await Promise.all([
		locals.authToken
			? apiFetch<MeResponse>('/auth/me/', { authToken: locals.authToken })
				.then((data): AuthUser | null => data.user)
				.catch((cause: unknown) => {
					// An invalid or expired token simply means signed out.
					if (!isHttpError(cause, 401) && !isHttpError(cause, 403)) {
						userUnavailable = true;
						console.error('[layout] /auth/me/ failed:', cause);
					}
					return null;
				})
			: null,
		apiFetch<PopupActiveResponse>('/popups/active/')
			.then((data): EventBanner | null => data.popup)
			.catch((cause: unknown) => {
				console.error('[layout] /popups/active/ failed:', cause);
				return null;
			})
	]);

	return {
		appName: APP_NAME,
		appUrl: APP_URL,
		currentYear,
		currentMonth,
		kakaoJsKey: KAKAO_JAVASCRIPT_KEY,
		naverMapClientId: NAVER_MAP_CLIENT_ID,
		googleAnalyticsId: GOOGLE_ANALYTICS_ID,
		feedbackFormUrl: FEEDBACK_FORM_URL,
		isAdmin,
		user,
		userUnavailable,
		popup
	};
};
