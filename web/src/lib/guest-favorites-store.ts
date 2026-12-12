import { writable } from 'svelte/store';
import { track } from './analytics';
import { editGuestIds, GUEST_FAVORITES_KEY, GUEST_LIMIT, readGuestIds } from './guest-favorites';

// The initial value is also used in SSR. Only the mounted browser writes to the store.
const state = writable<{ ids: number[]; ready: boolean; unavailable: boolean }>({
	ids: [], ready: false, unavailable: false
});
export const guestFavorites = { subscribe: state.subscribe };
const storageError = '이 브라우저에 저장할 수 없습니다. 사이트 데이터 설정을 확인해 주세요.';

export function watchGuestFavorites() {
	function refresh(event?: StorageEvent) {
		if (event?.key && event.key !== GUEST_FAVORITES_KEY) return;
		try {
			state.set({ ids: readGuestIds(localStorage), ready: true, unavailable: false });
		} catch {
			state.set({ ids: [], ready: true, unavailable: true });
		}
	}
	refresh();
	window.addEventListener('storage', refresh);
	return () => window.removeEventListener('storage', refresh);
}

export function updateGuestFavorites(change: Parameters<typeof editGuestIds>[1]): string {
	try {
		const ids = editGuestIds(localStorage, change);
		if (!ids) return '이 브라우저에는 최대 ' + GUEST_LIMIT + '개까지 저장할 수 있습니다.';
		state.set({ ids, ready: true, unavailable: false });
	} catch {
		return storageError;
	}
	if ('add' in change) track('guest_favorite_add');
	return '';
}
