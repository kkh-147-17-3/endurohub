<script lang="ts">
	import '$lib/styles/tools.css';
	import { trackRaceAction } from '$lib/analytics';
	import { observeExposure } from './observe-recommendation';
	import { tick } from 'svelte';
	import { courseLabel } from '$lib/race-compare';
	import { durationLabel, fmtPace, fmtTime, readRunningTime } from '$lib/tools';
	import { type planCourses, planSplits, type PaceCard } from '$lib/tools/race-pace';
	import type { Distance, Race } from '$lib/types';
	import RunningTimeField from '../Tools/RunningTimeField.svelte';
	import PaceCardActions from '../Tools/PaceCardActions.svelte';

	let { race, courses, options }: {
		race: Race;
		courses: Distance[];
		options: ReturnType<typeof planCourses>;
	} = $props();
	const uid = $props.id();
	let launch = $state<HTMLButtonElement>();
	let open = $state(false);

	function expand() {
		if (open) return;
		open = true;
		trackRaceAction('plan_open');
	}

	export async function reveal() {
		expand();
		await tick();
		launch?.focus({ preventScroll: true });
		launch?.scrollIntoView({ block: 'start' });
	}

	let selection = $state(0);
	const course = $derived(options[selection] ?? options[0]);
	const km = $derived(course?.meters / 1000);
	let start = $derived(course?.start ?? '');
	let time = $state('');
	let highlight = $state(-1);
	const reading = $derived(time ? readRunningTime(time, km) : { seconds: NaN });
	const card = $derived.by((): PaceCard | null => {
		if (!course || !race.raceDate) return null;
		const rows = planSplits(course.meters, reading.seconds, start);
		if (!rows.length) return null;
		const label = courseLabel(courses[course.index], course.index, courses);
		return {
			race: race.title, date: race.raceDate, start,
			course: /\d\s*(?:km?|m|㎞|킬로|미터)/i.test(label) ? label : label + ' (' + km + ' km)',
			pace: fmtPace(reading.seconds / km), goal: durationLabel(reading.seconds),
			rows: rows.map(row => ({ ...row, elapsed: fmtTime(row.elapsed) })),
			highlight
		};
	});

	let counted = false;
	$effect(() => {
		if (!open || !card || counted) return;
		counted = true;
		trackRaceAction('plan_result');
	});
</script>

{#if course}
	<div class="plan">
		<button bind:this={launch} type="button" class="launch" id="pace-plan" aria-expanded={open} aria-controls={uid}
			use:observeExposure={{ impression: () => trackRaceAction('plan_view') }}
			onclick={() => {
				if (open) open = false;
				else expand();
			}}>
			<span>
				<strong>내 대회 구간표 만들기</strong>
				<span class="hint">예상 통과 시각을 저장하고 응원할 사람에게 보내세요.</span>
			</span>
			<img src="/images/tools/running.svg" alt="" width="112" height="70" loading="lazy" />
			<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
				<path d="m4 7 6 6 6-6" />
			</svg>
		</button>
		<div id={uid} hidden={!open}>
			{#if open}
				<div class="editor">
					<div class="course">
						<label class="eh-field">
							<span class="eh-field__label">참가 코스</span>
							<select class="eh-input" value={selection} onchange={(event) => {
								selection = Number(event.currentTarget.value);
								time = '';
								highlight = -1;
							}}>
								{#each options as option, i}
									<option value={i}>{courseLabel(courses[option.index], option.index, courses)}</option>
								{/each}
							</select>
						</label>
						<label class="eh-field">
							<span class="eh-field__label">내 출발 시각</span>
							<input class="eh-input" type="time" step={course.start.length > 5 ? 1 : 60} bind:value={start} />
						</label>
					</div>
					<p class="tool-note">
						{#if !start}출발 시각을 입력하면 지점별 예상 시각도 표시됩니다.
						{:else if course.fromRace && start === course.start}대회 시작 시각을 넣었어요. 본인 그룹의 출발 시각에 맞게 바꿔 주세요.
						{:else}실제 출발 시각에 맞게 조정할 수 있어요.{/if}
					</p>
					{#key course.index}
						<RunningTimeField label="목표 완주 시간" bind:time {reading} />
					{/key}
					<div class="presets">
						<span>페이스로 입력</span>
						{#each [300, 330, 360] as pace}
							<button type="button" onclick={() => { time = fmtTime(Math.round(km * pace)); }}>{fmtTime(pace)}/km</button>
						{/each}
					</div>

					{#if card}
						{@const point = card.rows[highlight]}
						<div class="ticket">
							<header>
								<strong>{card.race}</strong>
								<time datetime={card.date}>{card.date}</time>
							</header>
							<div class="hero" aria-live="polite">
								<div>
									<span>{point ? point.label + ' 응원 지점 ' + (point.expected ? '예상 시각' : '누적 시간') : '목표 페이스 / km'}</span>
									<strong class="eh-data">{point ? point.expected || point.elapsed : card.pace}</strong>
								</div>
								<img src="/images/tools/running.svg" alt="" width="144" height="90" />
							</div>
							<div class="summary">
								<span>{card.course}</span>
								<span>목표 {card.goal}</span>
								{#if card.start}<span>{card.start} 출발</span>{/if}
								{#if point}<span>{card.pace}/km</span>{/if}
							</div>
							<table aria-label="내 구간별 예상 통과 시각">
								<thead><tr>
									<th scope="col">지점</th><th scope="col">누적 시간</th>
									{#if card.start}<th scope="col">예상 시각</th>{/if}
								</tr></thead>
								<tbody>
									{#each card.rows as row, index}
										<tr class:marked={highlight === index}>
											<th scope="row">
												<button type="button" aria-pressed={highlight === index} aria-label={row.label + ' 응원 지점'}
													onclick={() => { highlight = highlight === index ? -1 : index; }}>
													<svg width="15" height="16" viewBox="0 0 16 16" stroke="currentColor" fill="none" aria-hidden="true">
														<path d="M3 15V2h10l-2 3 2 3H3" stroke-width="1.5" stroke-linejoin="round"/>
													</svg>
													{row.label}
												</button>
											</th>
											<td class="eh-data">{row.elapsed}</td>
											{#if card.start}<td class="eh-data">{row.expected}</td>{/if}
										</tr>
									{/each}
								</tbody>
							</table>
							<p>일정한 페이스를 가정한 예상치입니다.</p>
						</div>
						<p class="tool-note">{point ? point.label + ' 지점을 한 번 더 누르면 강조가 사라져요.' : '깃발을 눌러 카드에 강조할 응원 지점을 고르세요.'}</p>
						<PaceCardActions {card} />
					{/if}
				</div>
			{/if}
		</div>
	</div>
{/if}

<style>
	.plan { margin-top: var(--sp-5); container-type: inline-size; }
	button { cursor: pointer; }
	button:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }
	.launch {
		scroll-margin-top: calc(var(--header-height) + 52px + 2 * var(--sp-2) + var(--sp-3));
		width: 100%; display: flex; align-items: center; gap: var(--sp-3);
		padding: 12px 16px; text-align: left; border-radius: var(--r-2);
		background: var(--bg-section); color: var(--text-strong); word-break: keep-all;
	}
	.launch > span { flex: 1; }
	.launch strong { font-size: 16px; font-weight: var(--w-heading); }
	.launch svg { flex: none; }
	.launch[aria-expanded="true"] img { display: none; }
	.launch[aria-expanded="true"] svg { transform: rotate(180deg); }
	.launch:hover strong { color: var(--text-accent); }
	.hint { display: block; margin-top: 4px; font-size: 13px; color: var(--text-muted); line-height: 1.5; }
	.editor { display: grid; grid-template-columns: minmax(0,1fr); gap: var(--sp-3); margin-top: var(--sp-4); }
	.course { display: grid; align-items: start; grid-template-columns: minmax(0,1.5fr) minmax(8.25rem,1fr); gap: var(--sp-3); }
	.eh-field { display: grid; min-width: 0; gap: var(--field-gap); }
	.eh-input { min-width: 0; width: 100%; font-size: 16px; }
	select { text-overflow: ellipsis; appearance: auto; }
	.presets { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2); font-size: 13px; color: var(--text-muted); }
	.presets button { padding: 7px 10px; border: 1px solid var(--line-control); border-radius: var(--r-pill); color: var(--text-body); }
	.presets button:hover { border-color: var(--text-accent); }
	.ticket {
		--mint: #9bf0b4; --soft: #c5dcd5; --rule: #32534a;
		color: #f6fff9; background: linear-gradient(#0c3029, #061d1a); padding: clamp(14px, 4cqi, 26px);
		border-radius: var(--r-panel); font-size: 14px; overflow-wrap: anywhere;
	}
	header, .summary, .hero { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 4px 16px; }
	header { padding-bottom: 12px; border-bottom: 1px solid var(--rule); }
	header strong { font-size: 16px; }
	time, .hero span, thead th, .ticket p { color: var(--soft); font-size: 13px; }
	.hero { flex-wrap: nowrap; margin: 15px 0 12px; }
	.hero strong { font-size: clamp(25px,8.5cqi,44px); line-height: 1.28; display: block; color: var(--mint); font-weight: 750; }
	.hero img { width: 31%; height: auto; max-width: 170px; }
	.summary { justify-content: flex-start; line-height: 1.6; }
	table { width: 100%; border-collapse: collapse; margin: var(--sp-3) 0; }
	tr { border-bottom: 1px solid var(--rule); }
	th, td { padding: 0; text-align: right; }
	th:first-child { text-align: left; }
	thead th { padding: 6px 0; font-weight: 500; }
	td { font-size: clamp(13px,3.6cqi,17px); font-weight: 600; }
	td:last-child { padding-left: 6px; }
	th button { display: inline-flex; align-items: center; gap: 5px; min-height: 44px; font-weight: 600; scroll-margin-block: 150px 100px; }
	th button svg { color: var(--soft); }
	.marked { background: #15483b; color: var(--mint); }
	.marked svg { fill: currentColor; color: var(--mint); }
	.ticket p { line-height: 1.5; }
	@container (max-width: 430px) {
		.launch { padding: 12px; gap: 6px; }
		.launch img { width: 70px; height: auto; }
		.presets span { width: 100%; }
		.presets button { padding: 8px 6px; }
		.course { gap: 8px; }
	}
	@container (max-width: 305px) {
		.course { grid-template-columns: minmax(0, 1fr); }
		.launch img { display: none; }
		.hero { gap: 4px; }
		.ticket { font-size: 13px; }
	}
</style>
