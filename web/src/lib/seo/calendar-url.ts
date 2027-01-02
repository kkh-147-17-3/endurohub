// Only the home page owns the rolling current month. Archive URLs keep both
// date fields even across a change of year. "today" is a KST ISO date.
export function calendarPath(year: number, month: number, today: string): string {
	const [currentYear, currentMonth] = today.split('-').map(Number);
	if (year === currentYear && month === currentMonth) return '/';
	return `/calendar?month=${month}&year=${year}`;
}

// Preserve deep links, filters and campaign attribution when retiring old URLs.
// A dated URL can become an archive next month, so never cache its move to /
// permanently. Invalid dates must reach a 404, not the home page.
export function calendarRequest(url: URL, today: string) {
	const [currentYear, currentMonth] = today.split('-').map(Number);
	const params = new URLSearchParams(url.search);
	if (params.getAll('year').length > 1 || params.getAll('month').length > 1) return null;
	const original = params.toString();
	const rawYear = params.get('year') ?? String(currentYear);
	const rawMonth = params.get('month') ?? String(currentMonth);
	if (!/^[1-9]\d{3}$/.test(rawYear) || !/^(?:[1-9]|1[0-2])$/.test(rawMonth)) return null;

	const canonical = calendarPath(Number(rawYear), Number(rawMonth), today);
	const dated = params.has('month') || params.has('year');
	const complete = params.has('month') && params.has('year');
	params.delete('month');
	params.delete('year');
	if (url.pathname === '/calendar/map') params.delete('view');
	const target = canonical + (params.size ? (canonical === '/' ? '?' : '&') + params : '');
	const status: 301 | 302 = dated && (!complete || canonical === '/') ? 302 : 301;
	return {
		year: rawYear, month: rawMonth, canonical, status,
		redirectTo: target === `${url.pathname}${original ? `?${original}` : ''}` ? null : target
	};
}
