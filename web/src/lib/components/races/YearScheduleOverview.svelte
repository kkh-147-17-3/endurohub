<script lang="ts">
	import { sportLabels } from '$lib/race';
	import { calendarPath } from '$lib/seo/calendar-url';
	import type { summarizeYear } from '$lib/year-schedule';

	interface Props {
		year: number;
		referenceDate: string;
		overview: ReturnType<typeof summarizeYear>;
		selectedMonth: number;
		onselect: (month: number) => void;
	}

	let { year, referenceDate, overview, selectedMonth, onselect }: Props = $props();

	const omissions = $derived([
		overview.cancelled && `취소 ${overview.cancelled}개`,
		overview.underReview && `일정 확인 필요 ${overview.underReview}개`
	].filter(Boolean).join(', '));
</script>

<section class="year-overview" aria-labelledby="year-overview-title">
	<div class="summary">
		<h2 id="year-overview-title" class="sr-only">월별 달력</h2>
		<dl>
			{#each overview.sports as { sport, count } (sport)}
				<div><dt>{sportLabels[sport]}</dt><dd class="eh-data">{count.toLocaleString('ko-KR')}개</dd></div>
			{/each}
		</dl>
	</div>
	<nav class="eh-panel month-strip" aria-labelledby="year-overview-title">
		<div class="month-tile month-tile--all">
			<button type="button" aria-label="연간 전체 대회 목록 보기" aria-pressed={selectedMonth === 0} onclick={() => onselect(0)}>
				<span class="m-lbl">전체</span>
				<strong class="eh-data">{overview.total.toLocaleString('ko-KR')}</strong>
			</button>
		</div>
		{#each overview.months as { month, count, cancellations } (month)}
			<div class="month-tile" class:empty={!count && !cancellations}>
				<button type="button" aria-label={`${month}월 대회 목록 보기`} aria-pressed={selectedMonth === month} onclick={() => onselect(month)}>
					<span class="m-lbl">{month}월</span>
					<strong class="eh-data">{count ? `${count}개` : cancellations ? '취소' : '미등록'}</strong>
				</button>
				{#if count || cancellations}
					<a href={calendarPath(year, month, referenceDate)}
						aria-label={`${year}년 ${month}월 달력, ${count ? `대회 ${count}개` : '취소된 대회만 있음'}`}>
						달력 보기
					</a>
				{/if}
			</div>
		{/each}
	</nav>
	{#if omissions}
		<p class="omissions">{omissions}는 아래 ‘취소·일정 확인 필요’에서 확인할 수 있습니다.</p>
	{/if}
</section>

<style>
	.year-overview { margin-block: var(--sp-2) var(--sp-4); font-variant-numeric: tabular-nums; }
	.summary, dl, dl div { display: flex; flex-wrap: wrap; align-items: baseline; }
	.summary { justify-content: flex-end; gap: 6px var(--sp-4); margin-bottom: var(--sp-2); }
	dl { gap: var(--sp-1) var(--sp-3); font-size: var(--text-xs); color: var(--text-muted); }
	dl div { gap: 4px; }
	dd { font-weight: var(--w-strong); color: var(--text-strong); }
	.month-strip { display: grid; grid-template-columns: repeat(13, minmax(0, 1fr)); gap: 4px; padding: 6px; }
	.month-tile { display: grid; text-align: center; min-width: 0; color: var(--text-muted); font-size: var(--text-xs); }
	.month-tile button {
		display: grid; place-content: center; gap: 2px; min-height: 46px; padding: 4px 2px;
		border-radius: var(--r-2); cursor: pointer; transition: background-color var(--dur-fast) var(--ease-out);
	}
	.m-lbl { font-size: var(--text-xs); color: var(--text-muted); }
	.month-tile button:hover, .month-tile button:focus-visible { background: var(--paper-100); }
	.month-tile button[aria-pressed="true"] { background: var(--accent); color: #fff; }
	.month-tile button[aria-pressed="true"] .m-lbl,
	.month-tile button[aria-pressed="true"] strong { color: #fff; }
	.month-tile strong { color: var(--text-strong); font-size: 15px; font-weight: 700; }
	.month-tile.empty strong { color: var(--text-faint); font-size: var(--text-xs); font-weight: 500; }
	.month-strip a {
		padding: 4px 0; font-size: var(--text-xs); color: var(--text-faint); text-decoration: none;
	}
	.month-strip a:hover, .month-strip a:focus-visible { color: var(--text-accent); text-decoration: underline; }
	.omissions { margin-top: 6px; color: var(--text-muted); font-size: var(--text-xs); }
	@media (max-width: 900px) { .month-strip { grid-template-columns: repeat(7, minmax(0, 1fr)); } }
	@media (max-width: 520px) { .month-strip { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
</style>
