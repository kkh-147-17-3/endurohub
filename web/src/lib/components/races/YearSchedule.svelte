<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { appSportToDs, SPORT_META } from '$lib/components/eh/meta';
	import Button from '$lib/components/eh/Button.svelte';
	import Select from '$lib/components/eh/Select.svelte';
	import IconButton from '$lib/components/eh/IconButton.svelte';
	import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
	import { splitYearSchedule } from '$lib/year-schedule';
	import type { Race } from '$lib/types';

	let { year, racesByMonth, referenceDate }: {
		year: number;
		racesByMonth: Record<string, Race[]>;
		referenceDate: string;
	} = $props();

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
			return { value: String(m), label: m + '월' + (m === currentMonth ? ' · 이번 달' : '') };
		})
	]);

	const SPORT_OPTIONS = Object.entries(appSportToDs).map(([value, key]) => ({ value, label: SPORT_META[key].ko }));
	const STATUS_OPTIONS = [
		{ value: 'registration_open', label: '접수 중' },
		{ value: 'upcoming', label: '접수 예정' },
		{ value: 'registration_closed', label: '접수 마감' },
		{ value: 'finished', label: '종료' },
		{ value: 'cancelled', label: '대회 취소' }
	];
	const allRaces = $derived(Object.values(racesByMonth).flat());
	const regionOptions = $derived([...new Set(allRaces.flatMap((race) => race.region ? [race.region] : []))].sort((a, b) => a.localeCompare(b, 'ko')));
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
		return (!values.sport || race.sport === values.sport)
			&& (!values.region || race.region === values.region)
			&& (!values.status || race.status === values.status);
	}
	const filteredRaces = $derived(monthRaces.filter((race) => matches(race, filters)));
	const groups = $derived(splitYearSchedule(filteredRaces, referenceDate));
	const period = $derived.by(() => {
		const value = page.url.searchParams.get('period');
		if (value === 'upcoming' || value === 'past') return value;
		return !groups.upcoming.length && (groups.past.length || year < reference[0]) ? 'past' : 'upcoming';
	});

	let draft = $state<Filters>({ ...empty });
	let filterDialog: HTMLDialogElement;
	let dialogOpen = $state(false);
	const draftCount = $derived(monthRaces.filter((race) => matches(race, draft)).length);

	function go(params: URLSearchParams) {
		return goto('/races/year/' + year + (params.size ? '?' + params : ''), { noScroll: true, keepFocus: true });
	}

	function setMonth(value: string) {
		const params = new URLSearchParams(page.url.searchParams);
		params.set('month', value);
		params.delete('period');
		return go(params);
	}

	function setPeriod(value: 'upcoming' | 'past') {
		const params = new URLSearchParams(page.url.searchParams);
		params.set('period', value);
		return go(params);
	}

	function apply(values: Filters) {
		const params = new URLSearchParams(page.url.searchParams);
		for (const { key } of fields) {
			if (values[key]) params.set(key, values[key]);
			else params.delete(key);
		}
		return go(params);
	}

	function openFilters() {
		draft = { ...filters };
		filterDialog.showModal();
		dialogOpen = true;
	}

	$effect(() => {
		if (!dialogOpen) return;
		const original = document.body.style.overflow;
		document.body.style.overflow = 'hidden';
		return () => { document.body.style.overflow = original; };
	});

	async function confirmFilters(event: SubmitEvent) {
		event.preventDefault();
		await apply(draft);
		filterDialog.close();
	}
</script>

<div class="v-container eh-page year-page">
	<header class="eh-page-head">
		<h1 class="eh-h1">{year} 대회 일정</h1>
		<p>기준일 <time datetime={referenceDate}>{reference[0]}년 {reference[1]}월 {reference[2]}일</time> <span>한국 시간</span></p>
	</header>

	<div class="eh-panel year-toolbar">
		<div class="month-tools">
			<Select ariaLabel="월 선택" options={monthOptions} value={month ? String(month) : 'all'} accent onchange={(event) => setMonth((event.target as HTMLSelectElement).value)} />
			{#each [-1, 1] as step (step)}
				<IconButton label={step < 0 ? '이전 달' : '다음 달'} size="sm" variant="outline" disabled={month === 0 || month + step < 1 || month + step > 12} onclick={() => setMonth(String(month + step))}>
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

	<dialog class="year-filter" bind:this={filterDialog} aria-labelledby="year-filter-title" onclose={() => (dialogOpen = false)}>
		<form onsubmit={confirmFilters}>
			<header>
				<h2 class="eh-h2" id="year-filter-title">대회 필터</h2>
				<button type="button" class="eh-iconbtn" aria-label="필터 닫기" onclick={() => filterDialog.close()}>
					<svg width="18" height="18" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18" /></svg>
				</button>
			</header>
			<div class="filter-fields">
				{#each fields as { key, label } (key)}
					<Select {label} options={options[key]} bind:value={draft[key]} />
				{/each}
			</div>
			<footer>
				<Button variant="secondary" onclick={() => (draft = { ...empty })}>초기화</Button>
				<Button type="submit" variant="signal">결과 {draftCount.toLocaleString()}개 보기</Button>
			</footer>
		</form>
	</dialog>

	<div class="results-heading">
		<div>
			<h2 class="eh-h2">{month ? month + '월 대회' : '연간 대회'}</h2>
			<p>전체 {filteredRaces.length.toLocaleString()}개</p>
		</div>
		<a href="/races">전체 대회 검색</a>
	</div>

	<div class="period-switch" role="group" aria-label="대회 기간">
		<button type="button" aria-pressed={period === 'upcoming'} aria-controls="year-results" onclick={() => setPeriod('upcoming')}>다가오는 대회 <strong>{groups.upcoming.length.toLocaleString()}개</strong></button>
		<button type="button" aria-pressed={period === 'past'} aria-controls="year-results" onclick={() => setPeriod('past')}>지난 대회 <strong>{groups.past.length.toLocaleString()}개</strong></button>
	</div>
	<p class="status-note">접수 상태는 수집 당시 기준입니다.</p>

	<section id="year-results" aria-labelledby="year-results-title">
		<div class="period-heading" aria-live="polite">
			<h3 id="year-results-title">{period === 'upcoming' ? '다가오는 대회' : '지난 대회'}</h3>
			<p>{period === 'upcoming' ? '기준일 포함, 가까운 날짜순' : '최근 날짜순'}</p>
		</div>
		{#if groups[period].length}
			<CalendarRaceList rows={groups[period]} groupByDate={false} showSport={!filters.sport} />
		{:else}
			<p class="eh-panel empty">{active.length ? '조건에 맞는 대회가 없습니다.' : (period === 'upcoming' ? '다가오는 대회가 없습니다.' : '지난 대회가 없습니다.')}</p>
		{/if}
	</section>
</div>

<style>
	.eh-page-head time + span { margin-left: var(--caption-gap); }
	.year-toolbar {
		display: flex; justify-content: space-between; align-items: center; gap: var(--sp-2);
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
		gap: 6px var(--sp-3); margin-block: var(--sp-5) var(--sp-3);
	}
	.results-heading p { margin-top: var(--value-gap); color: var(--text-muted); font-size: 13px; }
	.results-heading a { color: var(--text-accent); font-weight: 700; font-size: 13px; text-decoration: none; }
	.results-heading a:hover { text-decoration: underline; }
	.period-switch { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
	.period-switch button {
		min-height: 44px; padding: 0 12px; background: var(--surface-card); border: 1px solid var(--line-control);
		border-radius: var(--r-2); color: var(--text-strong); font-size: 14px; font-weight: 700;
	}
	.period-switch strong { margin-left: 4px; }
	.period-switch button[aria-pressed=true] { border-color: var(--accent-border); background: var(--accent-tint); color: var(--text-accent); }
	.status-note { margin: 8px 0 12px; color: var(--text-muted); font-size: 13px; }
	.period-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px var(--caption-gap); margin-bottom: var(--sp-3); }
	.period-heading h3 { color: var(--text-strong); font-size: 17px; font-weight: 700; }
	.period-heading p { color: var(--text-muted); font-size: 13px; }
	.empty { padding: var(--sp-6) var(--sp-3); text-align: center; color: var(--text-muted); font-size: 14px; }

	.year-filter {
		position: fixed; inset: 0; margin: auto; padding: 0;
		width: min(360px, calc(100vw - 32px)); max-height: calc(100dvh - 32px);
		border: var(--border-hair); border-radius: var(--r-panel); background: var(--surface-card); color: var(--text-strong);
		box-shadow: var(--shadow-pop); overscroll-behavior: contain;
	}
	.year-filter::backdrop { background: rgba(16, 19, 18, 0.24); }
	.year-filter form { display: flex; flex-direction: column; max-height: calc(100dvh - 34px); }
	.year-filter header {
		display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2);
		padding: var(--sp-3) var(--sp-4) var(--sp-2);
	}
	.filter-fields { display: grid; gap: var(--sp-3); overflow: auto; padding: 4px var(--sp-4); }
	.year-filter footer {
		display: flex; justify-content: flex-end; flex-wrap: wrap; gap: var(--sp-2);
		padding: var(--sp-3) var(--sp-4) var(--sp-4);
	}
	.year-filter footer :global(.eh-btn) { padding-inline: 14px; }
	@media (max-height: 440px) and (min-width: 560px) {
		.year-filter { width: min(560px, calc(100vw - 32px)); }
		.filter-fields { grid-template-columns: repeat(3, minmax(0, 1fr)); }
	}
	@media (max-width: 480px) {
		.year-toolbar { padding-inline: var(--sp-2); }
		.month-tools { gap: 4px; }
		.month-tools :global(.eh-select) { width: 132px; }
		.filter-button { padding-inline: 12px; font-size: 13px; }
	}
	@media (max-width: 360px) {
		.month-tools :global(.eh-select) { width: 115px; font-size: 14px; }
		.month-tools :global(.eh-iconbtn) { width: 28px; }
		.period-switch button { font-size: 13px; padding-inline: 9px; }
	}
</style>
