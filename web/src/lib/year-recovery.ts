/**
 * A failed route import can send a valid SSR page through the root error
 * component. Kit clears the app container after the client error hook, so
 * hold the original element itself. Never reparse user content as HTML.
 */
function initialPublicPage(doc: Document, url: URL, status: number): boolean {
	if (status !== 500 || doc.URL !== url.href) return false;
	if (doc.head.querySelector('meta[name="robots"], meta[name="googlebot"]')) return false;
	const canonical = doc.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
	if (!canonical?.href || !URL.canParse(canonical.href)) return false;
	const target = new URL(canonical.href);
	return target.pathname === url.pathname && !target.search && !target.hash;
}

export function pendingHomeSchedule(doc: Document, url: URL, status: number): HTMLElement | undefined {
	if (url.pathname !== '/' || !initialPublicPage(doc, url, status)) return;
	// Keep only the public month list. Saved races and account controls stay outside it.
	const list = doc.querySelector<HTMLDetailsElement>('main > [data-ssr-home] details#calendar-list');
	if (list?.querySelector('a[href^="/races/"]')) return list;
}

export function restoreHomeSchedule(host: HTMLElement, list: HTMLElement) {
	host.replaceChildren(list);
}

export function pendingYearSchedule(doc: Document, url: URL, status: number): HTMLElement | undefined {
	const year = /^\/races\/year\/([1-9]\d{3})$/.exec(url.pathname)?.[1];
	if (!year || !initialPublicPage(doc, url, status)) return;
	const content = doc.querySelector<HTMLElement>('main > [data-ssr-year="' + year + '"]');
	if (!content?.querySelector('#year-results') || !content.querySelector('a.race-row, .archive a')) return;
	return content;
}

export function restoreYearSchedule(host: HTMLElement, content: HTMLElement) {
	content.removeAttribute('data-ssr-year');
	disableControls(content);
	host.replaceChildren(content);
}

function disableControls(content: HTMLElement) {
	// Native links and details remain usable even without the route JS.
	for (const control of content.querySelectorAll('button, select, input')) {
		control.setAttribute('disabled', '');
	}
}

type RaceDetail = [hero: HTMLElement, overview: HTMLElement];

export function pendingRaceDetail(doc: Document, url: URL, status: number): RaceDetail | undefined {
	if (!/^\/races\/[^/]+$/.test(url.pathname) || !initialPublicPage(doc, url, status)) return;
	// Only take the public information grid. Reviews, personal records and dialogs are siblings.
	const overview = doc.querySelector<HTMLElement>('main > #race-info > .rd-grid');
	if (!overview?.querySelector('#overview') || overview.querySelector('form, .rd-admin-link')) return;
	const hero = overview.querySelector<HTMLElement>(':scope > #race-top[data-ssr-race]');
	if (hero?.dataset.ssrRace !== url.pathname || !hero.querySelector('h1')) return;
	return [hero, overview];
}

export function restoreRaceDetail(host: HTMLElement, [hero, overview]: RaceDetail) {
	hero.removeAttribute('data-ssr-race');
	for (const action of overview.querySelectorAll(
		'.rd-utilities, .rd-favorite, #guest-save-hint, .save-note, .plan:has(> #pace-plan), a[href="#records"]'
	)) action.remove();
	disableControls(overview);
	host.replaceChildren(overview);
}
