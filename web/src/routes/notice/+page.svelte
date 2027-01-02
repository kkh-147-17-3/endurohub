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
		goto(`/notice${qs ? `?${qs}` : ''}`, { replaceState: true, noScroll: true, keepFocus: true });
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
	<title>공지사항 - 엔듀로허브</title>
	<meta name="description" content="엔듀로허브 공지사항 — 운영 안내, 대회 소식, 이벤트를 확인하세요." />
</svelte:head>

<ShareMeta
	title="공지사항"
	description="엔듀로허브 운영 안내와 대회 소식, 이벤트 공지를 확인하세요."
	image="/images/og-notice.png"
/>

{#snippet noticeRow(notice: NoticeListItem)}
	{@const isCoffeeEvent = notice.href === COFFEE_EVENT.href}
	<a class="notice-row eh-row eh-row--wide" href={notice.href ?? `/notice/${notice.id}`}>
		<div class="notice-copy">
			{#if notice.pinned}
				<span class="tag">고정 공지</span>
			{:else if data.activeTab === 'all' || isCoffeeEvent}
				<div class="notice-tags">{#if data.activeTab === 'all' || isCoffeeEvent}<span class="tag tag--{notice.category}">{CAT_LABEL[notice.category]}</span>{/if}
				{#if isCoffeeEvent}<span class="tag">{data.coffeePhase}</span>{/if}</div>
			{/if}
			<h2>{notice.title}</h2>
		</div>
		<div class="notice-meta eh-data">
			{#if isCoffeeEvent}
				{#if notice.pinned}<span>이벤트 {data.coffeePhase}</span>{/if}
				<span>참여 기간 <time datetime={COFFEE_EVENT.start}>{formatDate(COFFEE_EVENT.start)}</time> ~ <time datetime={COFFEE_EVENT.end}>{formatDateShort(COFFEE_EVENT.end)}</time></span>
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

	<div class="categories" class:notice-empty={data.counts.notice === 0} class:news-empty={data.counts.racenews === 0} class:event-empty={data.counts.event === 0}>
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
	<div class="notice-help">
		<section class="eh-panel"><h2>운영 공지</h2><p>서비스 변경과 운영 소식을 이곳에 먼저 안내합니다.</p><a href="/about">서비스 소개 보기</a></section>
		<section class="eh-panel"><h2>대회 정보 제보</h2><p>확인이 필요한 대회 일정이나 정보 수정 요청을 알려 주세요.</p><a href="mailto:contact@endurohub.kr">제보하기</a></section>
		<section class="eh-panel"><h2>문의</h2><p>서비스 이용 중 궁금한 점이나 이벤트 문의를 보내 주세요.</p><a href="mailto:contact@endurohub.kr">문의하기</a></section>
	</div>
</div>

<style>
	.notices .eh-page-head, .categories { margin-block-end: var(--tab-section-gap); }
	.categories.notice-empty :global(.eh-tab:nth-child(2):not(.eh-tab--on)),
	.categories.news-empty :global(.eh-tab:nth-child(3):not(.eh-tab--on)),
	.categories.event-empty :global(.eh-tab:nth-child(4):not(.eh-tab--on)) { color: var(--text-muted); }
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
	.notice-tags { display: flex; flex-wrap: wrap; gap: var(--sp-1); }
	.tag { justify-self: start; padding: 3px 8px; border-radius: var(--r-pill); background: var(--paper-100); color: var(--text-muted); font-size: 12px; font-weight: 600; }
	.tag--urgent { color: var(--danger); background: var(--danger-bg); }
	.tag--racenews { color: var(--info); background: var(--info-bg); }
	.tag--event:not(.ended) { color: var(--positive); background: var(--positive-bg); }
	.notice-row h2 { font-size: var(--text-h3); font-weight: 700; line-height: 1.35; overflow-wrap: anywhere; }
	.notice-meta { display: grid; gap: 4px; color: var(--text-muted); font-size: 13px; text-align: right; justify-items: end; }
	.notice-row svg { color: var(--text-accent); }
	.empty-state { text-align: center; padding: var(--sp-8) var(--sp-3); color: var(--text-muted); font-size: 14px; }
	.notice-help { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-4); margin-top: var(--sp-5); }
	.notice-help section { padding: var(--sp-5); display: flex; flex-direction: column; gap: var(--sp-2); }
	.notice-help h2 { font-size: var(--text-h3); color: var(--text-strong); }
	.notice-help p { margin: 0; font-size: var(--text-body-sm); line-height: 1.55; color: var(--text-muted); }
	.notice-help a { margin-top: auto; padding-top: var(--sp-2); width: fit-content; font-size: var(--text-caption); font-weight: 600; color: var(--text-accent); text-decoration: none; }
	.notice-help a:hover { text-decoration: underline; text-underline-offset: 3px; }
	@media (max-width: 768px) {
		.notice-help { grid-template-columns: 1fr; }
		.notice-list { padding-inline: 14px; }
		.notice-row { grid-template-columns: minmax(0, 1fr); gap: 6px; padding-block: 14px; }
		.notice-meta { grid-column: 1; text-align: left; justify-items: start; }
		.notice-row svg { display: none; }
	}
</style>
