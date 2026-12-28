<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { canRegister, isRegion } from '$lib/calendar-filters';
	import { sportLabels } from '$lib/race';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import Modal from '$lib/components/eh/Modal.svelte';
	import Button from '$lib/components/eh/Button.svelte';
	import Select from '$lib/components/eh/Select.svelte';
	import IconButton from '$lib/components/eh/IconButton.svelte';
	import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
	import YearScheduleArchive from './YearScheduleArchive.svelte';
	import ScheduleYears from '$lib/components/calendar/ScheduleYears.svelte';
	import { calendarPath } from '$lib/seo/calendar-url';
	import YearScheduleOverview from './YearScheduleOverview.svelte';
	import { schedulePeriod, splitYearSchedule, type summarizeYear } from '$lib/year-schedule';
	import type { Race } from '$lib/types';

	let { year, racesByMonth, referenceDate, overview, publicMonths = [] }: {
		publicMonths?: string[];
		year: number;
		overview: ReturnType<typeof summarizeYear>;
		racesByMonth: Record<string, Race[]>;
		referenceDate: string;
	} = $props();

	// Only the first hydration may recover this document. Once mounted, a
	// later failed navigation must never reuse results from the previous URL.
	let pending = $state(true);
	onMount(() => { pending = false; });

	const reference = $derived(referenceDate.split('-').map(Number));
	const currentMonth = $derived(year === reference[0] ? reference[1] : 0);
	const month = $derived.by(() => {
		const value = page.url.searchParams.get('month');
		if (value === 'all') return 0;
		if (value && /^(?:[1-9]|1[0-2])$/.test(value)) return Number(value);
		return currentMonth;
	});
	const monthOptions = $derived([
		{ value: 'all', label: '1년 전체' },
		...Array.from({ length: 12 }, (_, i) => {
			const m = i + 1;
			return { value: String(m), label: m + '월' };
		})
	]);

	const SPORT_OPTIONS = Object.entries(sportLabels).map(([value, label]) => ({ value, label }));
	const STATUS_OPTIONS = [
		{ value: 'registration_open', label: '접수 중' },
		{ value: 'upcoming', label: '접수 예정' },
		{ value: 'registration_closed', label: '접수 마감' },
		{ value: 'finished', label: '종료' },
		{ value: 'cancelled', label: '대회 취소' }
	];
	const allRaces = $derived(Object.values(racesByMonth).flat());
	const regionOptions = $derived([...new Set(allRaces.map((race) => race.region).filter(isRegion))].sort((a, b) => a.localeCompare(b, 'ko')));
	const options = $derived({
		sport: [{ value: '', label: '전체 종목' }, ...SPORT_OPTIONS],
		region: [{ value: '', label: '전국' }, ...regionOptions.map((region) => ({ value: region, label: region }))],
		status: [{ value: '', label: '전체 상태' }, ...STATUS_OPTIONS]
	});
	const fields = [
		{ key: 'sport', label: '종목' },
		{ key: 'region', label: '지역' },
		{ key: 'status', label: '접수 상태' }
	] as const;
	type Filters = Record<(typeof fields)[number]['key'], string>;
	const empty: Filters = { sport: '', region: '', status: '' };

	function readField(key: keyof Filters): string {
		const value = page.url.searchParams.get(key) ?? '';
		return options[key].some((option) => option.value === value) ? value : '';
	}

	const filters = $derived({ sport: readField('sport'), region: readField('region'), status: readField('status') });
	const active = $derived(fields.flatMap(({ key }) => {
		const option = options[key].find((option) => option.value && option.value === filters[key]);
		return option ? [{ key, label: option.label }] : [];
	}));
	const monthRaces = $derived(month ? (racesByMonth[month] ?? []) : allRaces);
	function matches(race: Race, values: Filters): boolean {
		// Keep unverified and cancelled entries in the archive. An explicit
		// filter still lets users look up cancellations and disputed entries.
		if (!values.status && !values.sport && !values.region &&
			(race.status === 'cancelled' || race.scheduleUnderReview)) return false;
		return (!values.sport || race.sport === values.sport)
			&& (!values.region || race.region === values.region)
			&& (values.status === 'registration_open' ? canRegister(race) : !values.status || race.status === values.status);
	}
	const filteredRaces = $derived(monthRaces.filter((race) => matches(race, filters)));
	const groups = $derived(splitYearSchedule(filteredRaces, referenceDate));
	const showPeriodCounts = $derived(groups.upcoming.length > 0 && groups.past.length > 0);
	const period = $derived(schedulePeriod(groups, page.url.searchParams.get('period'), year < reference[0]));

	let draft = $state<Filters>({ ...empty });
	const filterId = $props.id();
	let dialogOpen = $state(false);
	function matchingGroups(values: Filters) {
		return splitYearSchedule(monthRaces.filter((race) => matches(race, values)), referenceDate);
	}
	const draftGroups = $derived(matchingGroups(draft));
	const draftPeriod = $derived(schedulePeriod(draftGroups, page.url.searchParams.get('period'), year < reference[0]));
	const draftCount = $derived(draftGroups[draftPeriod].length);

	function go(params: URLSearchParams) {
		return goto('/races/year/' + year + (params.size ? '?' + params : ''), { noScroll: true, keepFocus: true });
	}

	function setMonth(value: string) {
		const params = new URLSearchParams(page.url.searchParams);
		params.set('month', value);
		params.delete('period');
		return go(params);
	}

	// Keep filters and missing months usable through search. Known, unfiltered months have a direct calendar URL.
	function adjacentYearHref(step: number) {
		const date = (year + step) + (step > 0 ? '-01' : '-12');
		if (!active.length && publicMonths.includes(date)) {
			return calendarPath(year + step, step > 0 ? 1 : 12, referenceDate);
		}
		const params = new URLSearchParams({ month_from: date, month_to: date });
		for (const { key } of fields) {
			if (filters[key]) params.set(key, filters[key]);
		}
		return '/races?' + params;
	}

	function setPeriod(value: 'upcoming' | 'past') {
		const params = new URLSearchParams(page.url.searchParams);
		params.set('period', value);
		return go(params);
	}

	function apply(values: Filters) {
		const params = new URLSearchParams(page.url.searchParams);
		if (params.has('period')) params.set('period', schedulePeriod(matchingGroups(values), params.get('period'), year < reference[0]));
		for (const { key } of fields) {
			if (values[key]) params.set(key, values[key]);
			else params.delete(key);
		}
		return go(params);
	}

	function openFilters() {
		draft = { ...filters };
		dialogOpen = true;
	}

	async function confirmFilters(event: SubmitEvent) {
		event.preventDefault();
		await apply(draft);
		dialogOpen = false;
	}
</script>

<div class="v-container eh-page year-page" data-ssr-year={pending ? year : undefined}>
	<header class="eh-page-head">
		<div class="year-title">
			<h1 class="eh-h1">{year}년 대회 일정</h1>
			<span>연간 {overview.total.toLocaleString('ko-KR')}개</span>
		</div>
		<p>기준일 <time datetime={referenceDate}>{reference[0]}년 {reference[1]}월 {reference[2]}일</time> <span>한국 시간</span></p>
		{#if !active.length}
			<ScheduleYears months={publicMonths} currentYear={year} />
		{/if}
	</header>

	{#if !active.length && allRaces.length}
		<YearScheduleOverview {year} {referenceDate} {overview} />
	{/if}

	<div class="eh-panel year-toolbar">
		<div class="month-tools">
			<Select ariaLabel="월 선택" options={monthOptions} value={month ? String(month) : 'all'} accent onchange={(event) => setMonth((event.target as HTMLSelectElement).value)} />
			{#each month ? [-1, 1] : [] as step (step)}
				{@const boundary = (month === 1 && step < 0) || (month === 12 && step > 0)}
				<IconButton label={boundary ? (year + step) + '년 ' + (step > 0 ? '1월' : '12월') + ' 대회 보기' : step < 0 ? '이전 달' : '다음 달'}
					size="sm" variant="outline"
					href={boundary ? adjacentYearHref(step) : undefined} onclick={() => setMonth(String(month + step))}>
					<svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d={step < 0 ? 'm15 6-6 6 6 6' : 'm9 6 6 6-6 6'} /></svg>
				</IconButton>
			{/each}
		</div>
		<button type="button" class="filter-button eh-btn eh-btn--secondary eh-btn--md" aria-haspopup="dialog" aria-expanded={dialogOpen} onclick={openFilters}>
			필터 {#if active.length}<span>{active.length}</span>{/if}
		</button>
	</div>

	{#if active.length}
		<div class="active-filters" aria-label="적용한 필터">
			{#each active as item (item.key)}
				<button type="button" aria-label={item.label + ' 필터 해제'} onclick={() => apply({ ...filters, [item.key]: '' })}>{item.label} <span aria-hidden="true">×</span></button>
			{/each}
		</div>
	{/if}

	<Modal bind:open={dialogOpen} title="대회 필터" closeLabel="필터 닫기" maxWidth="var(--filter-dialog-width, 380px)">
		<form id={filterId} class="filter-fields" onsubmit={confirmFilters}>
			{#each fields as { key, label } (key)}
				<Select {label} options={options[key]} bind:value={draft[key]} />
			{/each}
			<p aria-live="polite">다가오는 대회 {draftGroups.upcoming.length}개, 지난 대회 {draftGroups.past.length}개
				{#if draftCount && draftPeriod !== period}<br />{draftPeriod === 'past' ? '지난 대회' : '다가오는 대회'}로 이동합니다.{/if}
			</p>
		</form>
		{#snippet footer()}
			<Button variant="secondary" onclick={() => (draft = { ...empty })}>초기화</Button>
			<Button type="submit" form={filterId} variant="signal">결과 {draftCount.toLocaleString()}개 보기</Button>
		{/snippet}
	</Modal>

	<div class="results-heading">
		<div>
			<h2 class="eh-h2">{month ? month + '월 대회' : '연간 대회'}</h2>
			{#if filteredRaces.length !== overview.total}
				<p>결과 {filteredRaces.length.toLocaleString('ko-KR')}개</p>
			{/if}
		</div>
		<div class="result-links">
			{#if month === 12}
				<a href={adjacentYearHref(1)}>{year + 1}년 1월 보기</a>
			{/if}
			<a href="/races">전체 대회 검색</a>
		</div>
	</div>

	<Tabs mode="group" label="대회 기간" controls="year-results" activeId={period} onchange={setPeriod}
		items={[
			{ id: 'upcoming', label: '다가오는 대회', disabled: !groups.upcoming.length && period !== 'upcoming', count: showPeriodCounts ? groups.upcoming.length.toLocaleString('ko-KR') + '개' : null },
			{ id: 'past', label: '지난 대회', disabled: !groups.past.length && period !== 'past', count: showPeriodCounts ? groups.past.length.toLocaleString('ko-KR') + '개' : null }
		]} />
	<p class="status-note">접수 상태는 수집 당시 기준입니다.</p>

	<section id="year-results" aria-labelledby="year-results-title">
		<div class="period-heading" aria-live="polite">
			<h3 id="year-results-title" class="sr-only">{period === 'upcoming' ? '다가오는 대회' : '지난 대회'}</h3>
			<p>{period === 'upcoming' ? '기준일 포함, 가까운 날짜순' : '최근 날짜순'}</p>
		</div>
		{#if groups[period].length}
			<CalendarRaceList rows={groups[period]} groupByDate={false} showSport={!filters.sport} />
		{:else}
			<p class="eh-panel empty">{active.length ? '조건에 맞는 대회가 없습니다.' : (period === 'upcoming' ? '다가오는 대회가 없습니다.' : '지난 대회가 없습니다.')}</p>
		{/if}
	</section>

	{#if !active.length && allRaces.length}
		<YearScheduleArchive {racesByMonth} visible={groups[period]} />
	{/if}
</div>

<style>
	.eh-page-head time + span { margin-left: var(--caption-gap); }
	.year-title { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--sp-2) var(--sp-3); }
	.year-title span { color: var(--text-accent); font-size: 15px; font-weight: var(--w-strong); }
	.year-toolbar {
		display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--sp-2);
		padding: 10px 12px;
	}
	.month-tools { display: flex; align-items: center; gap: 6px; min-width: 0; }
	.month-tools :global(.eh-select) { width: 152px; }
	.month-tools :global(.eh-iconbtn) { flex: none; min-height: 36px; }
	.filter-button { flex: none; gap: 6px; color: var(--text-accent); }
	.filter-button span { font-size: 12px; color: var(--text-accent); background: var(--accent-tint); border-radius: var(--r-1); padding-inline: 4px; }
	.active-filters { display: flex; flex-wrap: wrap; gap: 6px; margin-top: var(--sp-3); }
	.active-filters button { padding: 5px 10px; color: var(--text-accent); background: var(--accent-tint); border-radius: var(--r-pill); font-size: 13px; }
	.results-heading {
		display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
		gap: 6px var(--sp-3); margin-block: var(--sp-5) var(--sp-4);
	}
	.results-heading p { margin-top: var(--value-gap); color: var(--text-muted); font-size: 13px; }
	.result-links { display: flex; flex-wrap: wrap; gap: 4px var(--sp-4); }
	.results-heading a { display: inline-flex; align-items: center; min-height: 40px; color: var(--text-accent); font-weight: 700; font-size: 13px; text-decoration: none; }
	.results-heading a:hover { text-decoration: underline; }
	.status-note { margin: var(--sp-3) 0; color: var(--text-muted); font-size: 13px; }
	.period-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 4px var(--caption-gap); margin-bottom: var(--sp-3); }
	.period-heading p { color: var(--text-muted); font-size: 13px; }
	.empty { padding: var(--sp-6) var(--sp-3); text-align: center; color: var(--text-muted); font-size: 14px; }

	.filter-fields { display: grid; gap: 14px; }
	@media (max-height: 440px) and (min-width: 560px) {
		.year-page { --filter-dialog-width: 560px; }
		.filter-fields { grid-template-columns: repeat(3, minmax(0, 1fr)); }
	}
	@media (max-width: 480px) {
		.year-toolbar { padding-inline: var(--sp-2); }
		.month-tools { gap: 4px; }
		.month-tools :global(.eh-iconbtn) { width: 40px; height: 40px; }
		.month-tools :global(.eh-select) { width: 132px; }
		.filter-button { padding-inline: 12px; font-size: 13px; }
	}
	@media (max-width: 360px) {
		.month-tools :global(.eh-select) { width: 115px; font-size: 14px; }
	}
</style>
