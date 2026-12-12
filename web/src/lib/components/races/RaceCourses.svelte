<script lang="ts">
	import type { Distance } from '$lib/types';
	import { courseLabel, feeText } from '$lib/race-compare';

	let { courses, startTime }: { courses: Distance[]; startTime?: string | null } = $props();

	const hasStart = $derived(courses.some((course) => course.startTime?.trim()));
	const hasCutoff = $derived(courses.some((course) => course.cutoff?.trim()));
	const hasFee = $derived(courses.some((course) => course.fee != null));

	function distanceDetail(label: string, meters: Distance['distanceMeter']) {
		// Preserve published precision, e.g. 21.0975km can be stored as 21098 m.
		if (!meters || meters <= 0 || /\d\s*(?:km?|m|㎞|킬로|미터)/i.test(label)) return '';
		return meters < 1000 ? `${meters}m` : `${meters / 1000}km`;
	}
</script>

<div class="guide">
	<table aria-label="종목별 참가 안내" class:names-only={!hasStart && !hasCutoff && !hasFee}>
		<thead>
			<tr>
				<th scope="col">코스</th>
				{#if hasStart}<th scope="col" class="time">출발</th>{/if}
				{#if hasCutoff}<th scope="col" class="time">제한 시간</th>{/if}
				{#if hasFee}<th scope="col" class="fee">참가비</th>{/if}
			</tr>
		</thead>
		<tbody>
			{#each courses as course, index}
				{@const label = courseLabel(course, index, courses)}
				{@const distance = distanceDetail(label, course.distanceMeter)}
				{@const start = course.startTime?.trim() || startTime?.trim()}
				{@const cutoff = course.cutoff?.trim()}
				{@const fee = feeText(course.fee)}
				<tr class:paired={hasStart && !!start && !!cutoff}>
					<th scope="row">
						<div class="course">
							<span>{label}</span>
							{#if distance}<span class="distance eh-data">{distance}</span>{/if}
						</div>
					</th>
					{#if hasStart}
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
			{/each}
		</tbody>
	</table>
</div>

<style>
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
	.distance, td.missing {
		color: var(--text-muted); font-size: var(--text-caption); font-weight: var(--w-body);
	}
	.time { width: 20%; }
	.time span { display: none; }
	.fee { width: 1%; text-align: right; white-space: nowrap; }
	.names-only thead { position: absolute; clip-path: inset(50%); }
	.names-only tbody th { padding-inline: 0; }
	.names-only tbody tr:first-child th { padding-top: 0; }

	/* Use the actual panel width, including when the registration sidebar is present. */
	@container (max-width: 520px) {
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
		.fee { grid-area: 1 / 3; width: auto; padding-left: var(--sp-3); }
		.time { grid-row: 2; grid-column: 1 / -1; width: auto; font-size: var(--text-caption); }
		.time span { display: inline; color: var(--text-muted); margin-right: var(--value-gap); }
		.time.missing { display: none; }
		.paired .start { grid-column: 1; padding-right: var(--sp-4); }
		.paired .cutoff { grid-column: 2 / -1; }
	}
</style>
