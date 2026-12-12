/** Only same-tab list navigations get a return link. Keep canonical race URLs clean. */
export function raceListReturn(value: string | null | undefined): string | null {
	if (!value || /[#\\\x00-\x1f\x7f]/.test(value)) return null;
	const path = value.split('?', 1)[0];
	return path === '/races' || path === '/mypage/favorites' ? value : null;
}
