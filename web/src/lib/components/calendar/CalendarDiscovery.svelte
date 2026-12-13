<script lang="ts">
	import { raceSearchHref, type CalendarFilters } from '$lib/calendar-filters';

	let { month, filters, name = $bindable(), noMatches, onsearch, onopen }: {
		month: number;
		filters: CalendarFilters;
		name: string;
		noMatches: boolean;
		onsearch: (name: string) => void;
		onopen: () => void;
	} = $props();

	const filterCount = $derived(Number(filters.openOnly) + Number(!!filters.sports.length) + Number(!!filters.regions.length));
	const location = $derived(filters.regions.length > 1 ? filters.regions[0] + ' 외 ' + (filters.regions.length - 1) + '곳' : filters.regions[0] || '전국');
</script>

<form class="eh-search discovery" role="search" onsubmit={(event) => {
	event.preventDefault();
	onsearch(name.trim());
}}>
	<button type="submit" class="search-submit" aria-label="검색">
		<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7" /><path d="m16.5 16.5 4 4" /></svg>
	</button>
	<input type="search" name="name" enterkeyhint="search" aria-label={month + '월 대회명'}
		placeholder={location + ' · ' + month + '월 대회명 검색'} bind:value={name}
		oninput={(event) => {
			if (!event.currentTarget.value && filters.name) onsearch('');
		}} />
	<button type="button" class="conditions" aria-haspopup="dialog" onclick={onopen}>
		<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
			<path d="M3 7h4m5 0h9M3 17h9m5 0h4" /><circle cx="9.5" cy="7" r="2.5" /><circle cx="14.5" cy="17" r="2.5" />
		</svg>
		상세 조건{#if filterCount} <span class="eh-data">{filterCount}</span>{/if}
	</button>
</form>

{#if noMatches}
	<div class="expand-search" role="status">
		<p>{month}월에는 조건에 맞는 대회가 없습니다.</p>
		<a class="eh-btn eh-btn--md eh-btn--signal" href={raceSearchHref(filters, 'all')}>다른 달에서 찾기</a>
	</div>
{/if}

<style>
	.discovery { padding: 0; gap: 0; border-color: var(--line); border-radius: var(--r-panel); }
	.discovery:focus-within { border-color: var(--text-accent); }
	.discovery input:focus-visible { box-shadow: none; }
	.discovery:has(button:focus-visible) { box-shadow: none; border-color: var(--line); }
	.discovery button { display: inline-flex; align-items: center; justify-content: center; height: 44px; color: var(--text-accent); flex: none; }
	.discovery button:focus-visible { outline-offset: -3px; border-radius: var(--r-2); }
	.search-submit { width: 44px; }
	.conditions { padding-inline: var(--sp-4); gap: 5px; position: relative; font-size: 14px; font-weight: 700; }
	.conditions::before { content: ''; position: absolute; left: 0; height: 22px; border-left: var(--border-hair); }
	.discovery input::placeholder { color: var(--text-muted); font-size: 15px; }
	.discovery input { text-overflow: ellipsis; padding-inline-end: var(--sp-1); }
	.expand-search { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--sp-3); margin-top: var(--sp-4); }
	.expand-search p { font-size: 14px; color: var(--text-muted); }
	@media (max-width: 600px) {
		.discovery { height: 46px; }
		.conditions { padding-inline: var(--sp-3); }
		.expand-search a { width: 100%; }
	}
	@media (max-width: 374px) {
		.conditions { padding-inline: var(--sp-2); gap: 4px; font-size: 13px; }
		.discovery input::placeholder { font-size: 13px; }
	}
</style>
