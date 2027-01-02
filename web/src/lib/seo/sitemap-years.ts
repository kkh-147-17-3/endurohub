import type { SitemapResponse } from '$lib/types';

// The API records a year lastmod only for years with valid public races.
export function sitemapYears(data: Pick<SitemapResponse, 'calendarMonths' | 'calendarLastmod'>): number[] {
	const years = Object.keys(data.calendarLastmod ?? {})
		.filter((key) => /^[1-9]\d{3}$/.test(key))
		.map(Number);
	return [...new Set([...years, ...data.calendarMonths.map(({ year }) => year)])].sort((a, b) => a - b);
}
