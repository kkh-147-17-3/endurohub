export const AUTH_RETURN_COOKIE = 'eh_auth_return';

export function authReturnPath(value: string | null | undefined): string {
	if (!value?.startsWith('/') || value.startsWith('//') || value.includes('\\') || /[\x00-\x1f\x7f]/.test(value)) return '/';
	const url = new URL(value, 'https://endurohub.invalid');
	if (url.origin !== 'https://endurohub.invalid' || url.pathname === '/auth' || url.pathname.startsWith('/auth/')) return '/';
	return url.pathname + url.search + url.hash;
}

export function loginHref(returnTo: string): string {
	return returnTo === '/' ? '/auth/login' : '/auth/login?' + new URLSearchParams({ next: returnTo });
}
