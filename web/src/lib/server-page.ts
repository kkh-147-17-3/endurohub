/**
 * Kit replaces the whole page with an error screen when the first route script
 * cannot be loaded. Keep the page the server already rendered instead. The root
 * layout marks it until the app has mounted, and tells public pages apart.
 */
export function keepServerPage(doc: Document): boolean {
	const main = doc.querySelector<HTMLElement>('main[data-ssr]');
	if (!main) return false;

	// Other pages get the error screen first. Kit opens the same address again if it cannot
	// draw that either. Stop once that has failed too, or it would never end.
	const url = doc.URL.split('#')[0];
	if (main.dataset.ssr !== 'public' && doc.referrer !== url) return false;

	const race = main.querySelector('#race-top[data-ssr-race]');
	if (race?.parentElement) {
		// Only keep the public information grid. Reviews, personal records and dialogs are siblings.
		race.removeAttribute('data-ssr-race');
		main.replaceChildren(race.parentElement);
		for (const action of main.querySelectorAll(
			'.rd-utilities, .rd-favorite, #guest-save-hint, .save-note, .plan:has(> #pace-plan), a[href="#records"]'
		)) action.remove();
	}

	// Native links and details remain usable. Other controls would do nothing or lose what was typed.
	for (const control of doc.querySelectorAll('main :is(button, input, select, textarea), button[type="button"]')) {
		control.setAttribute('disabled', '');
	}

	const notice = doc.createElement('p');
	notice.className = 'v-container pt-3';
	notice.setAttribute('role', 'status');
	const reload = doc.createElement('a');
	reload.className = 'underline';
	reload.href = url;
	reload.textContent = '페이지를 새로고침하세요.';
	notice.append(race ? '대회 정보만 표시됩니다. ' : '', '모든 기능을 사용하려면 ', reload);
	main.prepend(notice);
	return true;
}
