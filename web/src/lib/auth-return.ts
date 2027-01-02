export const AUTH_RETURN_COOKIE = 'eh_auth_return';
/** Ties a social sign-in to the browser that started it: `provider:state`. */
export const OAUTH_STATE_COOKIE = 'eh_oauth_state';

export function normalizeVerificationCode(raw: string): string {
	return raw.replace(/[０-９]/g, (character) => String.fromCharCode(character.charCodeAt(0) - 0xfee0))
		.replace(/[^0-9]/g, '').slice(0, 6);
}

export function raceContext(path: string): { title: string; action: string | null } | null {
	const match = /^\/races\/([^/?#]+)(?:\?[^#]*)?(?:#(reviews|edition-alert|registration-alert))?$/.exec(path);
	if (!match) return null;
	try {
		const title = decodeURIComponent(match[1]).replace(/-+/g, ' ').trim();
		if (!title || /[/\\#?\x00-\x1f]/.test(title)) return null;
		const action = match[2] === 'reviews' ? '리뷰와 기록 작성'
			: match[2] === 'edition-alert' ? '다음 회차 알림 신청'
			: match[2] === 'registration-alert' ? '접수 알림 설정' : null;
		return { title, action };
	} catch { return null; }
}

export function authReturnPath(value: string | null | undefined): string {
	if (!value?.startsWith('/') || value.startsWith('//') || value.includes('\\') || /[\x00-\x1f\x7f]/.test(value)) return '/';
	const url = new URL(value, 'https://endurohub.invalid');
	if (url.origin !== 'https://endurohub.invalid' || url.pathname === '/auth' || url.pathname.startsWith('/auth/')) return '/';
	return url.pathname + url.search + url.hash;
}

export function loginHref(returnTo: string): string {
	return returnTo === '/' ? '/auth/login' : `/auth/login?${new URLSearchParams({ next: returnTo })}`;
}
