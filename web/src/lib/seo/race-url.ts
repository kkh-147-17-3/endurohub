/** The stored, decoded slug is the identity shared by redirects and SEO metadata. */
export function raceCanonicalPath(slug: string): string {
	return `/races/${encodeURIComponent(slug)}`;
}

/** One API path segment. Legacy links encode the slug twice, so decode what is left first. */
export function raceApiSegment(slug: string): string {
	try {
		const decoded = decodeURIComponent(slug);
		// URL parsing would treat a bare dot segment as a parent directory.
		if (!/^\.{1,2}$/.test(decoded)) return encodeURIComponent(decoded);
	} catch { /* A literal percent sign is part of the slug. */ }
	return encodeURIComponent(slug);
}

export function raceCanonicalUrl(appUrl: string, slug: string): string {
	return new URL(raceCanonicalPath(slug), `${appUrl.replace(/\/$/, '')}/`).href;
}
