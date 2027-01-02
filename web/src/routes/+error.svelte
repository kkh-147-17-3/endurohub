<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import ErrorScreen from '$lib/components/ErrorScreen.svelte';
	import { errorScreen } from '$lib/error-screen';
	import { restoreHomeSchedule, restoreYearSchedule, restoreRaceDetail } from '$lib/year-recovery';

	const screen = $derived(errorScreen(page.status, page.url, page.route.id, !!page.data.user));

	onMount(() => {
		const { pathname, search } = page.url;
		if (page.status === 403 && /^\/admin(?:\/|$)/.test(pathname) && !/^\/admin\/login(?:\/|$)/.test(pathname)) {
			goto(`/admin/login?redirect=${encodeURIComponent(`${pathname}${search}`)}`, { replaceState: true });
		}
	});
</script>

<svelte:head>
	{#if !page.error?.homeSchedule && !page.error?.yearSchedule && !page.error?.raceDetail}
		<title>{page.status} {screen.title} - 엔듀로허브</title>
		<meta name="robots" content="noindex" />
	{/if}
</svelte:head>

{#if page.error?.homeSchedule}
	<div class="v-container eh-page" data-sveltekit-reload>
		<h1 class="eh-h1">전국 지구력 대회 일정</h1>
		<p role="status">달력과 필터를 사용하려면 <a href={page.url.href}>페이지를 새로고침하세요.</a></p>
		<div use:restoreHomeSchedule={page.error.homeSchedule}></div>
	</div>
{:else if page.error?.yearSchedule}
	<!-- The original server-rendered title and canonical are still in the head. -->
	<div data-sveltekit-reload>
		<p role="status" class="v-container">필터를 사용하려면 <a href={page.url.href}>페이지를 새로고침하세요.</a></p>
		<div use:restoreYearSchedule={page.error.yearSchedule}></div>
	</div>
{:else if page.error?.raceDetail}
	<div data-sveltekit-reload>
		<p role="status" class="v-container">대회 정보만 표시됩니다. 모든 기능을 사용하려면 <a href={page.url.pathname + page.url.search}>페이지를 새로고침하세요.</a></p>
		<div use:restoreRaceDetail={page.error.raceDetail}></div>
	</div>
{:else}
	<ErrorScreen status={page.status} {screen}
		onRetry={() => goto(page.url, { invalidateAll: true, replaceState: true, state: page.state })} />
{/if}
