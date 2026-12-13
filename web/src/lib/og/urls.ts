// Keep a stable cache key for repeat shares and bump it when artwork changes.
export function shareImageUrl(appUrl: string, path: string, revision?: string): string {
	const url = new URL(path, appUrl);
	if (!url.searchParams.has('v')) url.searchParams.set('v', revision ? revision + '-3' : '3');
	return url.href;
}
