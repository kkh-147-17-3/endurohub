<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import ErrorScreen from '$lib/components/ErrorScreen.svelte';
	import { errorScreen } from '$lib/error-screen';

	const screen = $derived(errorScreen(page.status, page.url, page.route.id, !!page.data.user));

	onMount(() => {
		const { pathname, search } = page.url;
		if (page.status === 403 && /^\/admin(?:\/|$)/.test(pathname) && !/^\/admin\/login(?:\/|$)/.test(pathname)) {
			goto(`/admin/login?redirect=${encodeURIComponent(`${pathname}${search}`)}`, { replaceState: true });
		}
	});
</script>

<svelte:head>
	<title>{page.status} {screen.title} - 엔듀로허브</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<ErrorScreen status={page.status} {screen}
	onRetry={() => goto(page.url, { invalidateAll: true, replaceState: true, state: page.state })} />
