<script lang="ts">
	import type { Distance } from '$lib/types';
	import { formatDate } from '$lib/date';
	import { courseDistanceDetail, courseLabel, feeText } from '$lib/race-compare';

	interface Props {
		courses: Distance[];
		startTime?: string | null;
		showStart: boolean;
		showFee?: boolean;
	}

	let { courses, startTime, showStart, showFee = true }: Props = $props();

	const hasCutoff = $derived(courses.some((course) => course.cutoff?.trim()));
	const hasFee = $derived(showFee && courses.some((course) => course.fee != null));
	const colCount = $derived(1 + Number(showStart) + Number(hasCutoff) + Number(hasFee));
</script>

<div class="guide" class:detailed={hasCutoff} class:pair={!hasCutoff && showStart !== hasFee}>
	<table aria-label="종목별 참가 안내">
		<thead>
			<tr>
				<th scope="col">코스</th>
				{#if showStart}<th scope="col" class="time">출발</th>{/if}
				{#if hasCutoff}<th scope="col" class="time">제한 시간</th>{/if}
				{#if hasFee}<th scope="col" class="fee">참가비</th>{/if}
			</tr>
		</thead>
		<tbody>
			{#each courses as course, index}
				{@const label = courseLabel(course, index, courses)}
				{@const distance = courseDistanceDetail(label, course.distanceMeter)}
				{@const start = course.startTime?.trim() || startTime?.trim()}
				{@const cutoff = course.cutoff?.trim()}
				{@const fee = feeText(course.fee)}
				{@const onlyOption = course.feeOptions?.length === 1 ? course.feeOptions[0] : undefined}
				{@const inlineOption = hasFee && onlyOption?.general && onlyOption.price === course.fee ? onlyOption : undefined}
				<tr class:paired={showStart && !!start && !!cutoff}>
					<th scope="row">
						<div class="course">
							<span>{label}</span>
							{#if distance}<span class="meta eh-data">{distance}</span>{/if}
							{#if inlineOption}<span class="meta">{inlineOption.name}</span>{/if}
						</div>
						{#if inlineOption?.giveaways?.length}
							<div class="gifts">{inlineOption.giveaways.join(', ')}</div>
						{/if}
					</th>
					{#if showStart}
						<td class="time start eh-data" class:missing={!start}>
							<span aria-hidden="true">출발</span>{start?.replace(/^(\d{2}:\d{2}):00$/, '$1') || '—'}
						</td>
					{/if}
					{#if hasCutoff}
						<td class="time cutoff eh-data" class:missing={!cutoff}>
							<span aria-hidden="true">제한 시간</span>{cutoff || '—'}
						</td>
					{/if}
					{#if hasFee}
						<td class="fee eh-data" class:missing={fee === '미확인'}>{fee}</td>
					{/if}
				</tr>
				{#if course.selectableDays?.length}
					<tr>
						<td colspan={colCount}>
							<dl aria-label={`${label} 참가일과 출발 시간`}>
								<div>
									<dt>참가일 선택</dt>
									<dd class="eh-data">
										{#each course.selectableDays as day}<time datetime={day}>{formatDate(day)}</time>{/each}
									</dd>
									{#if course.repeatEntryAllowed}<dd>중복 출전 가능</dd>{/if}
								</div>
								{#each course.waves ?? [] as wave}
									<div><dt>{wave.name}</dt><dd class="eh-data">{wave.time}</dd></div>
								{/each}
							</dl>
						</td>
					</tr>
				{/if}
				{#if course.feeOptions?.length && !inlineOption}
					<tr>
						<td colspan={colCount}>
							<dl aria-label={`${label} 참가 조건별 요금`}>
								{#each course.feeOptions as option}
									<div>
										<dt>{option.name}</dt>
										<dd class="eh-data">{feeText(option.price)}</dd>
										{#if option.giveaways?.length}<dd>{option.giveaways.join(', ')}</dd>{/if}
									</div>
								{/each}
							</dl>
						</td>
					</tr>
				{/if}
			{/each}
		</tbody>
	</table>
</div>

<style>
	dl, dd { margin: 0; }
	dl time { display: block; }
	dl > div { display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; padding: 6px 0; }
	dl dd + dd { grid-column: 1 / -1; color: var(--text-muted); }
	dl .eh-data { font-weight: var(--w-heading); }
	.guide { container-type: inline-size; }
	table {
		width: 100%; border-spacing: 0; border-collapse: separate;
		color: var(--text-body); font-size: var(--text-body-sm); line-height: 1.5;
	}
	th, td {
		padding: var(--sp-3); text-align: left; vertical-align: middle;
		word-break: keep-all; overflow-wrap: anywhere;
	}
	th { font-weight: var(--w-strong); }
	thead th {
		padding-block: var(--sp-2); background: var(--bg-section);
		font-size: var(--text-caption); color: var(--text-muted);
	}
	thead th:first-child { border-radius: var(--r-2) 0 0 var(--r-2); }
	thead th:last-child { border-radius: 0 var(--r-2) var(--r-2) 0; }
	tbody tr + tr > * { border-top: var(--border-hair); }
	tbody tr:last-child > * { padding-bottom: 0; }
	tbody th, tbody .fee:not(.missing) { color: var(--text-strong); font-weight: var(--w-heading); }
	.course { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px var(--sp-2); }
	.gifts { margin-top: var(--sp-1); color: var(--text-body); font-weight: var(--w-body); }
	.meta, td.missing {
		color: var(--text-muted); font-size: var(--text-caption); font-weight: var(--w-body);
	}
	.time { width: 20%; }
	.time.start:not(.missing) { color: var(--text-accent); font-weight: 700; }
	.time span { display: none; }
	.fee { width: 1%; text-align: right; white-space: nowrap; }
	@container (max-width: 520px) {
		th, td { padding: 8px; }
		.time { width: 25%; white-space: nowrap; }
	}

	/* Stack long cutoff descriptions without losing the start and fee columns on simpler races. */
	.detailed { container-name: detailed; }
	@container detailed (max-width: 520px) {
		table, tbody { display: block; }
		thead { position: absolute; clip-path: inset(50%); }
		tbody tr {
			display: grid; grid-template-columns: fit-content(45%) minmax(0, 1fr) auto;
			align-items: baseline; row-gap: var(--value-gap);
		}
		tbody tr + tr { border-top: var(--border-hair); padding-top: var(--sp-3); }
		tbody tr:not(:last-child) { padding-bottom: var(--sp-3); }
		tbody tr + tr > * { border: none; }
		th, td { min-width: 0; padding: 0; }
		tbody th { grid-area: 1 / 1 / 2 / 3; }
		td[colspan] { grid-column: 1 / -1; }
		.fee { grid-area: 1 / 3; width: auto; padding-left: var(--sp-3); }
		.time { grid-row: 2; grid-column: 1 / -1; width: auto; font-size: var(--text-caption); white-space: normal; }
		.time span { display: inline; color: var(--text-muted); margin-right: var(--value-gap); }
		.time.missing { display: none; }
		.paired .start { grid-column: 1; padding-right: var(--sp-4); }
		.paired .cutoff { grid-column: 2 / -1; }
	}
</style>
