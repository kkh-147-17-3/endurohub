<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/stores';
	import FilterChip from '$lib/components/eh/FilterChip.svelte';
	import type { NoticeListItem, NoticeCategory } from './notices';
	import { CAT_LABEL } from './notices';

	let { data } = $props();

	// Tabs definition
	// Tabs mirror the design: 전체 / 공지 / 대회소식 / 이벤트 (urgent items surface
	// in the pinned block and under 전체, so no separate 긴급 tab).
	const tabDefs: { id: string; label: string }[] = [
		{ id: 'all',      label: '전체' },
		{ id: 'notice',   label: '공지' },
		{ id: 'racenews', label: '대회소식' },
		{ id: 'event',    label: '이벤트' },
	];

	function setTab(id: string) {
		const params = new URLSearchParams($page.url.searchParams);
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

{#snippet noticeRow(notice: NoticeListItem, pinned = false)}
	<a class="notice-row" href={notice.href ?? '/notice/' + notice.id}>
		<div class="notice-copy">
			<div class="notice-tags">
				<span class="tag tag--{notice.category}">{CAT_LABEL[notice.category]}</span>
				{#if pinned}<span class="tag">고정 공지</span>{/if}
			</div>
			<h2>{notice.title}</h2>
		</div>
		<div class="notice-meta eh-data"><span>게시일 {notice.date.replaceAll('-', '.')}</span></div>
		<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6" /></svg>
	</a>
{/snippet}

<div class="v-container eh-page">
	<header class="eh-page-head">
		<h1 class="eh-h1">공지사항</h1>
		<p>엔듀로허브 운영 안내와 이벤트를 확인하세요.</p>
	</header>

	<div class="categories" role="group" aria-label="공지 분류">
		{#each tabDefs as tab (tab.id)}
			<FilterChip selected={data.activeTab === tab.id} count={data.counts[tab.id as keyof typeof data.counts]} onclick={() => setTab(tab.id)}>{tab.label}</FilterChip>
		{/each}
	</div>

	{#if pinned.length || list.length}
		<div class="eh-panel notice-list">
			{#each pinned as notice (notice.id)}{@render noticeRow(notice, true)}{/each}
			{#each list as notice (notice.id)}{@render noticeRow(notice)}{/each}
		</div>
	{:else}
		<p class="eh-panel empty-state">등록된 공지사항이 없습니다.</p>
	{/if}
</div>

<style>
	.categories { display: flex; gap: var(--sp-2); flex-wrap: wrap; margin-bottom: var(--sp-4); }
	.categories :global(.eh-chip) { height: 38px; }
	.notice-list { padding-inline: var(--sp-6); }
	.notice-row {
		display: grid; grid-template-columns: minmax(0, 1fr) auto 16px;
		gap: var(--sp-3); align-items: center; padding-block: var(--sp-5); color: var(--text-strong); text-decoration: none;
	}
	.notice-row + .notice-row { border-top: var(--border-hair); }
	.notice-row:hover h2 { color: var(--text-accent); }
	.notice-copy { display: grid; gap: var(--caption-gap); }
	.notice-tags { display: flex; flex-wrap: wrap; gap: 6px; }
	.tag { padding: 3px 8px; border-radius: var(--r-pill); background: var(--paper-100); color: var(--text-muted); font-size: 12px; font-weight: 600; }
	.tag--urgent { color: var(--danger); background: var(--danger-bg); }
	.tag--racenews { color: var(--info); background: var(--info-bg); }
	.tag--event { color: var(--positive); background: var(--positive-bg); }
	.notice-row h2 { font-size: var(--text-h3); font-weight: 700; line-height: 1.35; overflow-wrap: anywhere; }
	.notice-meta { color: var(--text-muted); font-size: 13px; }
	.notice-row svg { color: var(--text-accent); }
	.empty-state { text-align: center; padding: var(--sp-8) var(--sp-3); color: var(--text-muted); font-size: 14px; }
	@media (max-width: 600px) {
		.categories { gap: 5px; }
		.categories :global(.eh-chip) { height: 34px; padding-inline: 9px; }
		.notice-list { padding-inline: 14px; }
		.notice-row { grid-template-columns: minmax(0, 1fr) 16px; gap: 6px 8px; padding-block: 14px; }
		.notice-meta { grid-column: 1; }
		.notice-row svg { grid-area: 1 / 2 / 3 / 3; }
	}
</style>
