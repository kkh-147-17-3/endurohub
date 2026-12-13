<script lang="ts">
	import { sportLabels } from '$lib/race';
	import { calendarPath } from '$lib/seo/calendar-url';
	import type { summarizeYear } from '$lib/year-schedule';

	let { year, referenceDate, overview }: {
		year: number;
		referenceDate: string;
		overview: ReturnType<typeof summarizeYear>;
	} = $props();

	const omissions = $derived([
		overview.cancelled && `취소 ${overview.cancelled}개`,
		overview.underReview && `일정 확인 중 ${overview.underReview}개`
	].filter(Boolean).join(', '));
</script>

<section class="year-overview" aria-labelledby="year-overview-title">
	<div class="summary">
		<h2 id="year-overview-title">월별 달력 <span>연간 {overview.total.toLocaleString('ko-KR')}개</span></h2>
		<dl>
			{#each overview.sports as { sport, count } (sport)}
				<div><dt>{sportLabels[sport]}</dt><dd>{count.toLocaleString('ko-KR')}개</dd></div>
			{/each}
		</dl>
	</div>
	<nav class="eh-panel" aria-labelledby="year-overview-title">
		{#each overview.months as { month, count, cancellations } (month)}
			{#if count || cancellations}
				<a href={calendarPath(year, month, referenceDate)}
					aria-label={`${year}년 ${month}월 달력, ${count ? '대회 ' + count + '개' : '취소된 대회만 있음'}`}>
					{month}월 <strong>{count ? count + '개' : '취소'}</strong>
				</a>
			{:else}
				<span class="empty">{month}월 <span>미등록</span></span>
			{/if}
		{/each}
	</nav>
	{#if omissions}
		<p>{omissions}는 아래 ‘다른 대회 보기’에서 확인할 수 있습니다.</p>
	{/if}
</section>

<style>
	.year-overview { margin-block: var(--sp-4); font-variant-numeric: tabular-nums; }
	.summary, dl, dl div { display: flex; flex-wrap: wrap; align-items: baseline; }
	.summary { justify-content: space-between; gap: 6px var(--sp-4); }
	h2 { font-size: var(--text-h3); font-weight: var(--w-heading); color: var(--text-strong); }
	h2 span { font-size: 14px; color: var(--text-accent); margin-left: var(--sp-1); }
	dl { gap: var(--sp-1) var(--sp-3); font-size: var(--text-caption); color: var(--text-muted); }
	dl div { gap: var(--sp-1); }
	dd { font-weight: var(--w-strong); color: var(--text-body); }
	nav { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: var(--sp-1); padding: var(--sp-1); margin-top: var(--sp-2); }
	nav > * { display: grid; place-content: center; text-align: center; min-height: 50px; font-size: 13px; color: var(--text-muted); border-radius: var(--r-2); }
	nav a { text-decoration: none; }
	nav a:hover, nav a:focus-visible { background: var(--accent-tint); }
	nav strong { color: var(--text-accent); font-size: 15px; }
	.empty { color: var(--text-faint); }
	p { margin-top: 6px; color: var(--text-muted); font-size: var(--text-caption); }
	@media (max-width: 760px) { nav { grid-template-columns: repeat(6, minmax(0, 1fr)); } }
	@media (max-width: 340px) { nav { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
</style>
