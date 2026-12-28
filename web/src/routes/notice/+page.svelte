<script lang="ts">
	import ShareMeta from '$lib/components/ShareMeta.svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import type { NoticeListItem } from './notices';
	import { formatDate, formatDateShort } from '$lib/date';
	import { CAT_LABEL, COFFEE_EVENT } from './notices';

	let { data } = $props();

	const categories = [
		{ id: 'all', label: '전체' },
		{ id: 'notice', label: '공지' },
		{ id: 'racenews', label: '대회소식' },
		{ id: 'event', label: '이벤트' }
	] as const;
	const tabItems = $derived(categories.map((item) => ({ ...item, count: data.counts[item.id] })));

	function setTab(id: string) {
		const params = new URLSearchParams(page.url.searchParams);
		if (id === 'all') {
			params.delete('tab');
		} else {
			params.set('tab', id);
		}
		const qs = params.toString();
		goto(`/notice${qs ? '?' + qs : ''}`, { replaceState: true, noScroll: true, keepFocus: true });
	}

	// Pinned notices (shown only on "all" tab)
	const pinned = $derived(
		data.activeTab === 'all' ? data.notices.filter((n: NoticeListItem) => n.pinned) : []
	);
	// Main list (pinned excluded when pinned block is shown)
	const list = $derived(
		data.activeTab === 'all'
			? data.notices.filter((n: NoticeListItem) => !n.pinned)
			: data.notices
	);
</script>

<svelte:head>
	<title>공지사항 · ENDUROHUB</title>
	<meta name="description" content="엔듀로허브 공지사항 — 운영 안내, 대회 소식, 이벤트를 확인하세요." />
</svelte:head>

<ShareMeta
	title="공지사항"
	description="엔듀로허브 운영 안내와 대회 소식, 이벤트 공지를 확인하세요."
	image="/images/og-notice.png"
/>

{#snippet noticeRow(notice: NoticeListItem)}
	{@const isCoffeeEvent = notice.href === COFFEE_EVENT.href}
	<a class="notice-row eh-row eh-row--wide" href={notice.href ?? '/notice/' + notice.id}>
		<div class="notice-copy">
			{#if notice.pinned}
				<span class="tag">고정 공지</span>
			{:else if data.activeTab === 'all' || isCoffeeEvent}
				<span class="tag tag--{notice.category}" class:ended={isCoffeeEvent && data.coffeePhase === '종료'}>
					{#if data.activeTab === 'all'}{CAT_LABEL[notice.category]}{/if}
					{#if isCoffeeEvent}{data.coffeePhase}{/if}
				</span>
			{/if}
			<h2>{notice.title}</h2>
		</div>
		<div class="notice-meta eh-data">
			{#if isCoffeeEvent}
				{#if notice.pinned}<span>이벤트 {data.coffeePhase}</span>{/if}
				<span>참여 기간 <time datetime={COFFEE_EVENT.start}>{formatDate(COFFEE_EVENT.start)}</time>–<time datetime={COFFEE_EVENT.end}>{formatDateShort(COFFEE_EVENT.end)}</time></span>
			{/if}
			<span>게시일 {notice.date.replace(/[-·]/g, '.')}</span>
		</div>
		<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6" /></svg>
	</a>
{/snippet}

<div class="v-container eh-page notices">
	<header class="eh-page-head">
		<h1 class="eh-h1">공지사항</h1>
		<p>엔듀로허브 운영 안내와 이벤트를 확인하세요.</p>
	</header>

	<div class="categories">
		<Tabs mode="group" label="공지 분류" items={tabItems} activeId={data.activeTab} onchange={setTab} />
	</div>

	{#if pinned.length || list.length}
		<div class="eh-panel notice-list">
			{#each pinned as notice (notice.id)}{@render noticeRow(notice)}{/each}
			{#each list as notice (notice.id)}{@render noticeRow(notice)}{/each}
		</div>
	{:else}
		<p class="eh-panel empty-state">등록된 공지사항이 없습니다.</p>
	{/if}
</div>

<style>
	.notices .eh-page-head, .categories { margin-block-end: var(--tab-section-gap); }
	@media (max-width: 359px) {
		.categories { --tab-inline-padding: 9px; --tab-count-gap: var(--sp-1); }
	}
	.notice-list { padding-inline: var(--sp-6); }
	.notice-row {
		display: grid; grid-template-columns: minmax(0, 1fr) auto 16px;
		gap: var(--sp-3); align-items: center; padding-block: var(--sp-5); color: var(--text-strong); text-decoration: none;
	}
	.notice-row + .notice-row { border-top: var(--border-hair); }
	@media (hover: hover) and (pointer: fine) {
		.notice-row:hover h2 { color: var(--text-accent); }
	}
	.notice-copy { display: grid; gap: var(--caption-gap); }
	.tag { justify-self: start; padding: 3px 8px; border-radius: var(--r-pill); background: var(--paper-100); color: var(--text-muted); font-size: 12px; font-weight: 600; }
	.tag--urgent { color: var(--danger); background: var(--danger-bg); }
	.tag--racenews { color: var(--info); background: var(--info-bg); }
	.tag--event:not(.ended) { color: var(--positive); background: var(--positive-bg); }
	.notice-row h2 { font-size: var(--text-h3); font-weight: 700; line-height: 1.35; overflow-wrap: anywhere; }
	.notice-meta { display: grid; gap: 4px; color: var(--text-muted); font-size: 13px; }
	.notice-row svg { color: var(--text-accent); }
	.empty-state { text-align: center; padding: var(--sp-8) var(--sp-3); color: var(--text-muted); font-size: 14px; }
	@media (max-width: 600px) {
		.notice-list { padding-inline: 14px; }
		.notice-row { grid-template-columns: minmax(0, 1fr); gap: 6px; padding-block: 14px; }
		.notice-meta { grid-column: 1; }
		.notice-row svg { display: none; }
	}
</style>
