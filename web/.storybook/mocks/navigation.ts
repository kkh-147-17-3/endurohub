import { page } from './app-state.svelte';

/** Keep filter navigation inside the isolated fixture, without contacting a server. */
export async function goto(url: string | URL) {
    page.url = new URL(url, page.url);
}
export async function invalidate() {}
export async function invalidateAll() {}
export function beforeNavigate() {}
export function afterNavigate() {}
export function disableScrollHandling() {}
export function pushState(url: string | URL) { page.url = new URL(url, page.url); }
export function replaceState(url: string | URL, state: App.PageState = {}) {
    page.url = new URL(url, page.url);
    page.state = state;
}
/** Unavailable in the standalone preview, so the calendar shows its retry state. */
export async function preloadData(_url: string | URL) {
    return { type: 'loaded' as const, status: 503, data: {} };
}
