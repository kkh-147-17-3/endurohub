<script lang="ts">
	import '$lib/styles/tools.css';
	import { trackRaceAction } from '$lib/analytics';
	import { observeExposure } from './observe-recommendation';
	import { tick } from 'svelte';
	import { courseLabel } from '$lib/race-compare';
	import { durationLabel, fmtTime, readRunningTime } from '$lib/tools';
	import { matchesPlanDistance, type planCourses, planSplits, type PaceCard, type PlanGoal } from '$lib/tools/race-pace';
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
	let transferred = $state<PlanGoal>();

	function expand() {
		if (open) return;
		open = true;
		trackRaceAction('plan_open');
	}

	export async function reveal(goal?: PlanGoal) {
		if (goal && !open && !transferred && Number.isSafeInteger(goal.seconds) && goal.seconds > 0) {
			transferred = goal;
			const match = options.findIndex(option => matchesPlanDistance(option.meters, goal.km));
			if (match >= 0) selectCourse(match);
		}
		expand();
		await tick();
		launch?.focus({ preventScroll: true });
		launch?.scrollIntoView({ block: 'start' });
	}

	let selection = $state(0);
	const course = $derived(options[selection] ?? options[0]);
	const km = $derived(course?.meters / 1000);
	const manualOnly = $derived(transferred && course && !matchesPlanDistance(course.meters, transferred.km));
	let start = $derived(course?.start ?? '');
	let time = $state('');
	let highlight = $state(-1);
	let showAll = $state(false);
	const reading = $derived(time ? readRunningTime(time, km) : { seconds: NaN });
	let byPace = $state(true);
	let draft = $state<string[]>();

	function selectCourse(index: number) {
		selection = index;
		time = transferred && matchesPlanDistance(options[index].meters, transferred.km)
			? fmtTime(transferred.seconds) : '';
		draft = undefined;
		highlight = -1;
		showAll = false;
	}

	const pace = $derived(Math.round(reading.seconds / km));
	const parts = $derived(draft ?? (Number.isFinite(pace)
		? [Math.floor(pace / 60), pace % 60].map(n => String(n).padStart(2, '0'))
		: ['', '']));
	const paceError = $derived.by(() => {
		if (!draft?.some(Boolean)) return;
		if (Number(draft[1]) >= 60) return { field: 1, text: '초는 00~59로 입력해 주세요.' };
		if (Number(draft[0]) < 1) return { field: 0, text: '1km당 1분 이상 입력해 주세요.' };
		if (!Number.isFinite(reading.seconds)) return { field: 0, text: '입력한 페이스를 확인해 주세요.' };
	});

	function editPace(index: number, input: HTMLInputElement) {
		if (!/^\d*$/.test(input.value)) {
			input.value = parts[index];
			return;
		}
		draft = parts.map((part, i) => i === index ? input.value : part);
		const [minutes, seconds] = draft.map(Number);
		time = minutes >= 1 && seconds < 60 ? fmtTime(km * (minutes * 60 + seconds)) : '';
	}

	function setPace(value: number) {
		draft = undefined;
		time = fmtTime(km * value);
	}

	const card = $derived.by((): PaceCard | null => {
		if (!course || !race.raceDate) return null;
		const rows = planSplits(course.meters, reading.seconds, start);
		if (!rows.length) return null;
		const label = courseLabel(courses[course.index], course.index, courses);
		return {
			race: race.title, date: race.raceDate, start,
			course: /\d\s*(?:km?|m|㎞|킬로|미터)/i.test(label) ? label : label + ' (' + km + ' km)',
			pace: Math.floor(pace / 60) + ':' + String(pace % 60).padStart(2, '0'), goal: durationLabel(reading.seconds),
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
		<button bind:this={launch} type="button" class="launch eh-row" id="pace-plan"
			aria-label={open ? '구간표 접기' : undefined} aria-expanded={open} aria-controls={uid}
			use:observeExposure={{ impression: () => trackRaceAction('plan_view') }}
			onclick={() => {
				if (open) open = false;
				else expand();
			}}>
			<span>
				<strong>구간표 만들기</strong>
				{#if !open}<span class="hint">지점별 통과 시각을 계산해 보세요.</span>{/if}
			</span>
			{#if !open}
				<img src="/images/tools/running.svg" alt="" width="112" height="70" loading="lazy" />
			{/if}
			<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
				<path d="m4 7 6 6 6-6" />
			</svg>
		</button>
		<div id={uid} hidden={!open}>
			{#if open}
				<div class="editor">
					<div class="controls">
						<div class="course">
							<label class="eh-field">
								<span class="eh-field__label">참가 코스</span>
								<select class="eh-input" value={selection} onchange={(event) => selectCourse(Number(event.currentTarget.value))}>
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
						{#if transferred && manualOnly && !time}
							<p class="tool-note" role="status">
								{transferred.km}km {fmtTime(transferred.seconds)} 기록은 적용하지 않았습니다.
								{km}km 목표를 직접 입력해 주세요.
							</p>
						{/if}
						{#if !start}<p class="tool-note">출발 시각을 입력하면 지점별 예상 시각도 표시됩니다.</p>{/if}
						<div class="modes" role="group" aria-label="입력 방식">
							<button type="button" aria-pressed={!byPace} onclick={() => byPace = false}>목표 완주 시간</button>
							<button type="button" aria-pressed={byPace} onclick={() => byPace = true}>목표 페이스</button>
						</div>
						{#if byPace}
							<div class="pace-fields">
								{#each ['분', '초'] as unit, index}
									{#if index === 1}<span aria-hidden="true">:</span>{/if}
									<label>
										<input class="eh-input" aria-label={'목표 페이스 ' + unit} inputmode="numeric"
											aria-invalid={paceError?.field === index}
											aria-describedby={paceError?.field === index ? uid + '-error' : undefined}
											placeholder="00" maxlength={index ? 2 : undefined} value={parts[index]}
											onfocus={e => e.currentTarget.select()} oninput={e => editPace(index, e.currentTarget)} />
										<span>{unit}</span>
									</label>
								{/each}
								<span>/km</span>
							</div>
							{#if paceError}<p class="tool-error" id={uid + '-error'} role="alert">{paceError.text}</p>{/if}
							<div class="steps" role="group" aria-label="페이스 미세 조절">
								{#each [-10, -5, 5, 10] as step}
									<button type="button" disabled={!card || pace + step < 60}
										onclick={() => setPace(pace + step)}>{step < 0 ? '−' : '+'}{Math.abs(step)}초</button>
								{/each}
							</div>
						{:else}
							{#key course.index}
								<RunningTimeField label="목표 완주 시간" bind:time {reading} onedit={() => draft = undefined} />
							{/key}
						{/if}
						{#if !manualOnly}
							<div class="presets" class:quick={byPace}>
								<span>{byPace ? '빠른 선택' : '페이스로 입력'}</span>
								{#each (byPace ? [240, 270, 300, 330, 360, 390, 420] : [300, 330, 360]) as value}
									<button type="button" aria-pressed={pace === value} onclick={() => setPace(value)}>{fmtTime(value)}{byPace ? '' : '/km'}</button>
								{/each}
							</div>
						{/if}
						{#if byPace}
							<div role="status" class="estimate">
								<span>예상 완주 시간</span>
								<strong class="eh-data">{fmtTime(reading.seconds)}</strong>
							</div>
						{/if}
					</div>

					{#if card}
						{@const point = card.rows[highlight]}
						<div class="result">
							<div class="ticket">
								<header>
									<strong>{card.race}</strong>
									<time datetime={card.date}>{card.date}</time>
								</header>
								<div class="hero" aria-live="polite">
									<div>
										<span>{point ? point.label + ' 응원 지점 ' + (point.expected ? '예상 시각' : '누적 시간') : '목표 페이스'}</span>
										<strong class="eh-data">{point ? point.expected || point.elapsed : card.pace + '/km'}</strong>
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
									<tbody class:condensed={!showAll && card.rows.length > 4}>
										{#each card.rows as row, index}
											{#if index === 2 && card.rows.length > 4}
												<tr class="more">
													<td colspan={card.start ? 3 : 2}>
														<button type="button" aria-expanded={showAll} onclick={() => showAll = !showAll}>
															{showAll ? '중간 구간 접기' : '구간 ' + (card.rows.length - 3) + '개 더 보기'}
														</button>
													</td>
												</tr>
											{/if}
											<tr class:middle={index >= 2 && index < card.rows.length - 1} class:marked={highlight === index}>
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
							</div>
							<PaceCardActions {card} />
							<p class="tool-note">{point ? point.label + ' 지점을 다시 누르면 강조가 사라져요.' : '일정한 페이스 기준입니다. 깃발을 눌러 응원 지점을 고르세요.'}</p>
						</div>
					{:else}
						<div class="empty">
							<img src="/images/tools/running.svg" alt="" width="144" height="90" />
							<p>{byPace ? '목표 페이스를' : '목표 완주 시간을'} 입력하면 구간별 기록을 볼 수 있어요.</p>
						</div>
					{/if}
				</div>
			{/if}
		</div>
	</div>
{/if}

<style>
	.plan {
		--plan-accent: var(--text-accent);
		container-type: inline-size;
		min-width: 0;
		color: var(--text-strong);
		background: var(--surface-card);
		border: var(--border-hair);
		border-radius: var(--r-panel);
	}
	:global([data-theme="dark"]) .plan { --plan-accent: #9bf0b4; }
	button { cursor: pointer; }
	button:disabled { opacity: .42; cursor: default; }
	button:focus-visible { outline: 2px solid var(--text-accent); outline-offset: 2px; box-shadow: none; }
	.launch {
		width: 100%; display: flex; align-items: center; gap: 12px;
		padding: 12px clamp(12px, 3cqi, 28px); text-align: left; word-break: keep-all;
	}
	.launch > span { flex: 1; }
	.launch strong { font-size: var(--text-h2); font-weight: 700; }
	.launch svg { flex: none; }
	.launch[aria-expanded="true"] svg { transform: rotate(180deg); }
	@media (hover: hover) and (pointer: fine) {
		.launch:hover strong { color: var(--text-accent); }
	}
	.launch img { width: clamp(56px, 19cqi, 96px); height: auto; }
	.hint { display: block; margin-top: 4px; font-size: 13px; color: var(--text-body); }
	.editor, .controls, .result { display: grid; min-width: 0; grid-template-columns: minmax(0, 1fr); align-content: start; }
	.editor { padding: 0 12px 16px; gap: 14px; }
	.controls { gap: 12px; }
	.course { display: grid; grid-template-columns: minmax(0, 1fr) minmax(138px, 1fr); gap: 10px; }
	.eh-field { min-width: 0; }
	.eh-input { min-width: 0; width: 100%; font-size: 16px; padding-inline: 9px; }
	select { text-overflow: ellipsis; appearance: auto; }
	.modes, .steps, .presets { display: grid; gap: 6px; font-size: 14px; font-weight: 600; }
	.modes { grid-template-columns: 1fr 1fr; gap: 0; border: 1px solid var(--line-control); border-radius: var(--r-pill); }
	.modes button { border-radius: inherit; min-height: 42px; }
	.modes button[aria-pressed="true"], .presets button[aria-pressed="true"] {
		background: var(--plan-accent); color: var(--text-inverse); border-color: transparent;
	}
	.pace-fields {
		display: grid; grid-template-columns: minmax(0,1fr) auto minmax(0,1fr) auto;
		align-items: center; gap: 8px; font-size: 18px; font-weight: 700;
	}
	.pace-fields label { position: relative; min-width: 0; }
	.pace-fields input, .estimate strong, .hero strong, .ticket time {
		font-family: var(--font-figures); font-weight: 700; line-height: 1.1;
	}
	.pace-fields input {
		height: 56px; padding: 0 28px 0 6px; text-align: center;
		font-size: 32px; font-variant-numeric: tabular-nums;
	}
	.pace-fields input[aria-invalid="true"] { border-color: var(--danger); }
	.pace-fields input:focus { border-color: var(--plan-accent); box-shadow: 0 0 0 1px var(--plan-accent); }
	.pace-fields label span {
		position: absolute; right: 10px; top: 50%; transform: translateY(-50%);
		font-size: 14px; color: var(--text-body); pointer-events: none;
	}
	.steps { grid-template-columns: repeat(4, 1fr); color: var(--plan-accent); font-size: 16px; }
	.steps button, .presets button {
		border: 1px solid var(--line-control); border-radius: var(--r-2); min-height: 44px;
	}
	.steps button:hover:enabled, .presets button:hover { border-color: var(--text-accent); }
	.presets { grid-template-columns: repeat(3, 1fr); font-size: 13px; }
	.presets.quick { grid-template-columns: repeat(7, 1fr); gap: 4px; }
	.presets button { min-height: 38px; font-variant-numeric: tabular-nums; }
	.presets span { grid-column: 1 / -1; margin-bottom: 2px; }
	.estimate { display: flex; align-items: center; justify-content: space-between; gap: 8px; border-top: var(--border-hair); padding-top: 10px; font-size: 14px; font-weight: 650; }
	.estimate strong { color: var(--plan-accent); font-size: 32px; }
	.empty, .more { display: none; }
	.result { gap: 10px; }
	.ticket { min-width: 0; padding: 12px; border: var(--border-hair); border-radius: var(--r-panel); overflow-wrap: anywhere; }
	header, .summary, .hero { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 4px 12px; }
	header { padding-bottom: 10px; border-bottom: var(--border-hair); }
	header strong { font-size: 16px; }
	.ticket time { color: var(--text-body); font-size: 19px; }
	.hero span, thead th { color: var(--text-body); font-size: 13px; }
	.hero { flex-wrap: nowrap; margin: 12px 0 8px; }
	.hero strong { font-size: 42px; display: block; color: var(--plan-accent); }
	.hero img { width: 30%; height: auto; max-width: 144px; }
	.summary { justify-content: flex-start; font-size: 13px; line-height: 1.6; }
	table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px; font-variant-numeric: tabular-nums; }
	tr { border-bottom: var(--border-hair); }
	th, td { padding: 0; text-align: right; }
	th:first-child { text-align: left; }
	thead th { padding: 6px 0; font-weight: 500; }
	td { font-weight: 600; }
	td:last-child { padding-left: 4px; }
	th button { display: inline-flex; align-items: center; gap: 4px; min-height: 44px; font-weight: 600; scroll-margin-block: 150px 100px; }
	tbody tr:last-child, .marked { background: var(--accent-tint); color: var(--plan-accent); }
	tbody tr:last-child th { padding-left: 5px; }
	tbody tr:last-child td:last-child { padding-right: 5px; }
	.marked svg { fill: currentColor; }
	.more td { padding: 0; }
	.more button { width: 100%; min-height: 40px; color: var(--text-accent); font-size: 13px; }
	@container (max-width: 739px) {
		.more { display: table-row; }
		.condensed .middle { display: none; }
	}
	@container (max-width: 329px) {
		.presets.quick { grid-template-columns: repeat(4, 1fr); }
	}
	@container (max-width: 305px) {
		.course { grid-template-columns: minmax(0, 1fr); }
		.steps, .modes, table { font-size: 13px; }
		.launch { gap: 6px; }
		.ticket { padding: 8px; }
		.hero { gap: 4px; }
	}
	@container (min-width: 740px) {
		.launch { padding-block: 20px; }
		.launch strong { font-size: 24px; }
		.editor {
			margin-inline: 28px; padding: 28px 0; border-top: var(--border-hair);
			grid-template-columns: minmax(0, 44fr) minmax(0, 56fr); gap: 3cqi;
		}
		.controls { gap: 28px; padding-right: 3cqi; border-right: var(--border-hair); }
		.course { grid-template-columns: minmax(0,1fr); gap: 24px; }
		.eh-field__label, .modes, .estimate, .presets span { font-size: 16px; }
		.eh-input { height: 50px; padding-inline: 14px; }
		.pace-fields { gap: 12px; font-size: 20px; }
		.pace-fields input { height: 72px; padding-inline: 8px 34px; font-size: 44px; }
		.pace-fields label span { font-size: 16px; }
		.steps button { min-height: 50px; }
		.presets button { font-size: 14px; }
		.estimate { padding-top: 16px; }
		.steps { font-size: 18px; gap: 8px; }
		.estimate strong { font-size: 40px; }
		.hero strong { font-size: 52px; }
		.empty { display: grid; justify-items: center; align-content: center; gap: 16px; color: var(--text-body); }
		.ticket { padding: 0; border: 0; }
		header strong { font-size: 20px; }
		.summary, .hero span, thead th { font-size: 15px; }
		table { font-size: 17px; }
		th button { min-height: 40px; gap: 8px; }
	}
</style>
