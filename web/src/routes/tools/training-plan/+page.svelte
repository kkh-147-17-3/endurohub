<script lang="ts">
	import SignInForm from '$lib/components/SignInForm.svelte';
	import { page } from '$app/state';
	import Button from '$lib/components/eh/Button.svelte';
	import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
	import StatBlock from '$lib/components/eh/StatBlock.svelte';
	import Select from '$lib/components/eh/Select.svelte';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import FilterChip from '$lib/components/eh/FilterChip.svelte';
	import { buildPlan, vdot, PHASE_DEFS, type PlanZone, type RunDays } from '$lib/tools';
	import {
		MIN_TRAINING_PLAN_WEEKS,
		referencePlanWeeks,
		trainingPlanTiming,
	} from '$lib/tools/public-training-example';

	let { data } = $props();
	const publicExample = $derived(data.publicExample);
	const goalRaces = $derived(data.goalRaces);
	const hasGoals = $derived(goalRaces.length > 0);
	let chosenMode = $state<'example' | 'personal' | null>(null);
	const isExample = $derived(!hasGoals || chosenMode === 'example');
	const personalVdot = $derived(data.prefill ? vdot(data.prefill.distKm, data.prefill.timeSec) : NaN);
	const usesSampleRecord = $derived(isExample || !data.prefill || !Number.isFinite(personalVdot) || personalVdot <= 0);
	const basis = $derived(usesSampleRecord ? publicExample.record : data.prefill!);

	let raceId = $state('');
	let days = $state<RunDays>(5);
	let lenChoice = $state<number | null>(null);
	let focus = $state(0);
	const race = $derived(isExample ? publicExample.goal : (goalRaces.find((r) => r.id === raceId) ?? goalRaces[0]));
	const raceOptions = $derived(goalRaces.map((r) => ({
		value: r.id,
		label: r.name,
	})));
	const timing = $derived(trainingPlanTiming(race?.date ?? '', publicExample.referenceDateKst));
	const weeks = $derived(!timing.canPlan ? 0
		: lenChoice != null && timing.lengths.includes(lenChoice) ? lenChoice
		: isExample ? publicExample.weeks
		: (timing.lengths.find((w) => w >= 12 && w <= 16) ?? timing.lengths[timing.lengths.length - 1]));

	const modelVdot = $derived(vdot(basis.distKm, basis.timeSec));
	const built = $derived(timing.canPlan && race ? buildPlan(weeks, modelVdot, days, race.date, race.name) : null);
	const plan = $derived(built && race ? referencePlanWeeks(built.plan, race.date) : []);
	const focusIndex = $derived(Math.min(focus, Math.max(0, plan.length - 1)));
	const focusedWeek = $derived(plan[focusIndex]);
	const peakLoad = $derived(built?.peak.weekKm ?? 1);
	const loadIndex = (weekKm: number) => Math.round(weekKm / peakLoad * 100);
	const baseRunDays = $derived(days === 5 ? 4 : 5);
	const weekRunDays = $derived(focusedWeek?.days.filter((day) => day.zone !== 'REST').length ?? 0);

	const DAY_LABELS: Record<string, string> = { MON: '월', TUE: '화', WED: '수', THU: '목', FRI: '금', SAT: '토', SUN: '일' };
	const ZONE_LABELS: Record<PlanZone, string> = {
		E: '가벼운 러닝', LONG: '긴 거리 러닝', T: '템포 러닝', I: '인터벌 러닝', M: '마라톤 페이스 구간', REST: '휴식', RACE: '목표 대회',
	};
	const PHASE_LABELS: Record<string, string> = { BASE: '기초', BUILD: '빌드', PEAK: '피크', TAPER: '테이퍼' };
	const PHASE_DESCRIPTIONS: Record<string, string> = {
		BASE: '유산소 적응과 러닝 습관 형성',
		BUILD: '주간 부하와 템포 구간 확대',
		PEAK: '최대 상대 부하 유지 구간',
		TAPER: '대회 직전 피로 회복과 컨디션 조정',
	};

	function chooseMode(mode: 'example' | 'personal') {
		chosenMode = mode;
		lenChoice = null;
		focus = 0;
	}
</script>

<ToolsShell currentPath={page.url.pathname}>
	<div class="v-container tool-page training">
		<section class="eh-panel tool-panel plan-context" class:with-tabs={hasGoals} aria-labelledby="plan-context-title">
			<div class="tool-stack">
				<h2 class="eh-h2" id="plan-context-title">{isExample ? `가상 풀코스 ${weeks}주 공개 예시` : '내 관심 대회로 훈련 플랜 보기'}</h2>
				<p class="tool-note">{isExample ? '가상의 목표 대회와 예시 완주 기록으로 주차별 구성을 확인할 수 있습니다.' : '선택한 풀코스 도로 마라톤의 날짜에 맞춰 주차를 배치합니다.'}</p>
			</div>
			{#if data.unavailable}
				<p class="tool-note" role="status">관심 대회를 불러오지 못해 공개 예시를 표시합니다. 잠시 후 다시 시도해 주세요.</p>
			{:else if data.underReview}
				<p class="tool-note">일정 확인이 필요한 관심 대회는 목표에서 제외했습니다.</p>
			{/if}
			{#if hasGoals}
				<Tabs mode="group" label="플랜 보기 선택" activeId={isExample ? 'example' : 'personal'} onchange={chooseMode}
					items={[{ id: 'personal', label: '내 관심 대회' }, { id: 'example', label: '공개 예시' }]} />
			{/if}
			<dl class="basis-note">
				<dt>{usesSampleRecord ? '예시 기록 기준' : '내 최근 기록 기준'}</dt>
				<dd>{basis.label}</dd>
			</dl>
			{#if !isExample && usesSampleRecord}<p class="tool-note">사용할 수 있는 러닝 기록이 없어 예시 기록을 적용했습니다.</p>{/if}
			{#if !hasGoals}
				<div class="tool-options">
					{#if data.signedIn}
						<Button variant="secondary" href="/races">대회 검색</Button>
					{:else}
						<SignInForm returnTo="/tools/training-plan">
							<Button variant="secondary" type="submit">로그인 후 내 대회로 보기</Button>
						</SignInForm>
					{/if}
				</div>
			{/if}
		</section>

		<div class="tool-layout">
			<div class="tool-stack">
			<section class="eh-panel tool-panel" aria-labelledby="plan-input-title">
				<h2 class="eh-h2" id="plan-input-title">플랜 구성</h2>
				{#if isExample}
					<div class="sample-target"><strong>가상 풀코스 마라톤</strong><p class="tool-note">42.195km, 기준일로부터 16주 후</p></div>
				{:else}
					<div class="sample-target">
						<Select label="목표 대회" options={raceOptions} value={race.id} onchange={(event) => { raceId = (event.target as HTMLSelectElement).value; focus = 0; }} />
						<time class="tool-note eh-data" datetime={race.date}>{race.date.replaceAll('-', '.')}</time>
					</div>
				{/if}

				{#if timing.canPlan}
					<fieldset>
						<legend class="eh-field__label">살펴볼 기간</legend>
						<div class="tool-options">
							{#each timing.lengths as length (length)}
								<FilterChip selected={weeks === length} onclick={() => { lenChoice = length; focus = 0; }}>{length}주</FilterChip>
							{/each}
						</div>
					</fieldset>
					<fieldset>
						<legend class="eh-field__label">기본 러닝 횟수</legend>
						<div class="tool-options">
							{#each [5, 6] as pattern (pattern)}
								<FilterChip selected={days === pattern} onclick={() => (days = pattern as RunDays)}>주 {pattern === 5 ? 4 : 5}회</FilterChip>
							{/each}
						</div>
						<p class="tool-note input-note">테이퍼와 대회 주간에는 활동 횟수가 줄어들 수 있습니다.</p>
					</fieldset>
				{/if}
				<div class="goal-bar">
					<span class="goal-bar__label">{isExample ? '가상 목표까지' : '목표 대회까지'}</span>
					<strong class="goal-bar__val eh-data">{timing.daysOut}<small>일</small></strong>
				</div>
			</section>
			{#if built}<section class="eh-panel tool-panel" aria-labelledby="phase-guide-title">
				<h2 class="eh-h2" id="phase-guide-title">단계 구성</h2>
				<div class="phase-guide">
					{#each PHASE_DEFS as phase, index (phase.name)}
						<div class="phase-row">
							<strong>{PHASE_LABELS[phase.name]}</strong>
							<span class="phase-weeks eh-data">{built.alloc[index]}주</span>
							<span class="tool-note">{PHASE_DESCRIPTIONS[phase.name] ?? ''}</span>
						</div>
					{/each}
				</div>
			</section>{/if}
			</div>

			<div class="tool-stack">
				{#if built && focusedWeek}
					<section class="eh-panel tool-panel" aria-labelledby="phase-title">
						<div class="tool-stack">
							<h2 class="eh-h2" id="phase-title">주차별 단계와 상대 부하</h2>
							<div class="summary"><span>{weeks}주 플랜</span><span>4단계</span><span>기본 러닝 주 {baseRunDays}회</span></div>
						</div>
						<div class="phases">
							{#each PHASE_DEFS as phase, index (phase.name)}
								<span>{PHASE_LABELS[phase.name]} <strong>{built.alloc[index]}주</strong></span>
							{/each}
						</div>
						<div class="loadchart" role="group" aria-label="주간 부하 지수">
							{#each plan as week, index (week.wk)}
								<button type="button" class="week-bar" aria-pressed={index === focusIndex}
									onclick={() => (focus = index)}>
									<span class="bar-fill" style:height={`${Math.max(6, loadIndex(week.weekKm))}px`}></span>
									<span class="bar-label eh-data">{week.wk}<span class="sr-only">주차, {PHASE_LABELS[week.phase]}, 부하 지수 {loadIndex(week.weekKm)}</span></span>
								</button>
							{/each}
						</div>
						<p class="tool-note">부하 지수 100은 선택한 예시에서 가장 높은 주를 뜻합니다. 막대나 주차 선택에서 요일별 활동을 확인하세요.</p>
					</section>

					<section class="eh-panel tool-panel" aria-labelledby="week-detail-title">
						<div class="week-head">
							<div class="summary"><h2 class="eh-h2" id="week-detail-title">{focusedWeek.wk}주차</h2><span class="eh-badge eh-badge--upcoming">{PHASE_LABELS[focusedWeek.phase]}</span></div>
							<Select ariaLabel="주차 선택" options={plan.map((week, index) => ({ value: String(index), label: `${week.wk}주차` }))}
								value={String(focusIndex)} onchange={(event) => (focus = Number((event.target as HTMLSelectElement).value))} />
						</div>
						<div class="week-meta">
							<StatBlock label="상대 부하 지수" value={String(loadIndex(focusedWeek.weekKm))} size="md" accent />
							<StatBlock label="이번 주 활동" value={String(weekRunDays)} unit="회" size="md" />
						</div>
						<ul class="day-list">
							{#each focusedWeek.days as day (day.dow)}
								<li class:race-day={day.zone === 'RACE'} data-zone={day.zone}>
									<span class="day-dow">{DAY_LABELS[day.dow]}</span>
									<strong>{ZONE_LABELS[day.zone]}</strong>
									{#if day.zone === 'RACE'}<span class="tool-note">{isExample ? '가상 풀코스 목표' : race.name}</span>{/if}
								</li>
							{/each}
						</ul>
						<p class="tool-note">요일별 활동은 이 모형으로 계산한 참고 패턴입니다.</p>
					</section>
				{:else}
					<section class="eh-panel tool-panel" aria-labelledby="too-soon-title">
						<h2 class="eh-h2" id="too-soon-title">훈련 기간이 부족합니다</h2>
						<p class="tool-empty">네 단계를 배치하려면 최소 {MIN_TRAINING_PLAN_WEEKS}주가 필요합니다. 다른 관심 대회나 공개 예시를 선택하세요.</p>
						<div class="tool-options"><Button variant="secondary" onclick={() => chooseMode('example')}>16주 공개 예시 보기</Button></div>
					</section>
				{/if}
			</div>
		</div>
	</div>
</ToolsShell>

<style>
	.training { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-4); }
	.with-tabs :global(.eh-tabs) { margin-block: calc(var(--tab-section-gap) - var(--sp-4)); }
	fieldset { min-width: 0; }
	legend { margin-bottom: var(--field-gap); }
	.input-note { margin-top: var(--value-gap); }
	.sample-target, .basis-note { display: grid; gap: var(--value-gap); }
	.basis-note { width: fit-content; max-width: 100%; padding: var(--sp-3); background: var(--bg-section); border-radius: var(--r-2); }
	.basis-note dt, .summary { color: var(--text-muted); font-size: var(--text-caption); }
	.basis-note dd { font-size: var(--text-body-sm); color: var(--text-strong); }
	.summary, .week-head, .week-meta { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--caption-gap) var(--sp-4); }
	.week-head { justify-content: space-between; align-items: center; }
	.week-meta { gap: var(--sp-4) var(--sp-6); }
	.goal-bar {
		display: flex; align-items: baseline; justify-content: space-between; gap: var(--sp-3);
		padding-top: var(--sp-3); border-top: var(--border-hair);
	}
	.goal-bar__label { color: var(--text-muted); font-size: var(--text-caption); font-weight: var(--w-strong); }
	.goal-bar__val { font-family: var(--font-figures); font-size: 30px; line-height: 1; font-weight: 700; color: var(--text-accent); }
	.goal-bar__val small { font-family: var(--font-sans); font-size: var(--text-caption); font-weight: var(--w-strong); color: var(--text-muted); margin-left: 2px; }
	.phase-guide { display: grid; }
	.phase-row {
		display: grid; grid-template-columns: 44px 36px minmax(0, 1fr); align-items: baseline; gap: var(--sp-2);
		padding-block: 10px; border-bottom: var(--border-hair); font-size: var(--text-body-sm);
	}
	.phase-row:last-child { padding-bottom: 0; border-bottom: 0; }
	.phase-row strong { color: var(--text-strong); font-weight: var(--w-heading); }
	.phase-weeks { color: var(--text-accent); font-weight: var(--w-heading); font-size: var(--text-caption); }
	.phases { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--sp-2); }
	.phases span { min-width: 0; padding: var(--sp-2); background: var(--bg-section); border-radius: var(--r-2); text-align: center; font-size: var(--text-caption); }
	.loadchart {
		display: flex; align-items: stretch; min-width: 0; gap: 2px; padding: var(--sp-2); overflow-x: auto;
		background: var(--bg-section); border-radius: var(--r-2);
	}
	.week-bar {
		/* Keep the absolutely positioned screen-reader label inside the scrolling chart. */
		position: relative;
		flex: 1 0 23px; min-height: 126px; border-radius: var(--r-1); display: grid; align-content: end;
		gap: 4px; padding: 0 0 3px; background: transparent; color: var(--text-muted); text-align: center;
	}
	.week-bar[aria-pressed=true] { background: var(--accent-tint); color: var(--text-accent); font-weight: var(--w-heading); }
	.week-bar:focus-visible { outline: 2px solid var(--text-accent); outline-offset: -2px; box-shadow: none; }
	.week-bar:hover { background: var(--accent-tint); }
	.bar-fill { width: 80%; justify-self: center; background: var(--accent-border); border-radius: var(--r-1) var(--r-1) 0 0; }
	.week-bar[aria-pressed=true] .bar-fill { background: var(--accent-indicator); }
	.bar-label { font-size: var(--text-xs); white-space: nowrap; }
	.day-list { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--sp-2); }
	.day-list li {
		background: var(--bg-section); border: var(--border-hair); border-radius: var(--r-2);
		padding: var(--sp-3) var(--sp-2); display: flex; flex-direction: column; align-items: center; text-align: center;
		gap: 4px; min-width: 0; font-size: var(--text-caption); word-break: keep-all;
	}
	.day-dow { color: var(--text-muted); font-size: var(--text-xs); font-weight: 600; }
	.day-list li strong { color: var(--text-strong); font-weight: var(--w-heading); line-height: 1.35; }
	.day-list li[data-zone='REST'] { border-color: transparent; opacity: 0.72; }
	.day-list li[data-zone='REST'] strong { color: var(--text-muted); font-weight: var(--w-body); }
	.day-list li[data-zone='E'] strong { color: var(--text-strong); }
	.day-list li[data-zone='M'] strong,
	.day-list li[data-zone='T'] strong,
	.day-list li[data-zone='I'] strong,
	.day-list li[data-zone='LONG'] strong { color: var(--text-accent); }
	.day-list .race-day { border-color: var(--accent-border); background: var(--accent-tint); }
	.day-list .race-day strong { color: var(--text-accent); }
	@media (max-width: 1024px) { .day-list { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
	@media (max-width: 500px) { .day-list { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
	@media (min-width: 900px) { .plan-context { grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; } }
	@media (max-width: 500px) { .phases { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
