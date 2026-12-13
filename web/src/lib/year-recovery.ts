/**
 * A failed route import can send a valid SSR page through the root error
 * component. Kit clears the app container after the client error hook, so
 * hold the original element itself. Never reparse user content as HTML.
 */
export function pendingYearSchedule(doc: Document, url: URL, status: number): HTMLElement | undefined {
	if (status !== 500 || doc.URL !== url.href) return;
	const year = /^\/races\/year\/([1-9]\d{3})$/.exec(url.pathname)?.[1];
	if (!year || doc.head.querySelector('meta[name="robots"], meta[name="googlebot"]')) return;
	const canonical = doc.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
	if (!canonical?.href || !URL.canParse(canonical.href)) return;
	const target = new URL(canonical.href);
	if (target.pathname !== url.pathname || target.search || target.hash) return;
	const content = doc.querySelector<HTMLElement>('main > [data-ssr-year="' + year + '"]');
	if (!content?.querySelector('#year-results') || !content.querySelector('a.race-row, .archive a')) return;
	return content;
}

export function restoreYearSchedule(host: HTMLElement, content: HTMLElement) {
	content.removeAttribute('data-ssr-year');
	// Native links and details remain usable even without the route JS.
	for (const control of content.querySelectorAll('button, select, input')) {
		control.setAttribute('disabled', '');
	}
	host.replaceChildren(content);
}
