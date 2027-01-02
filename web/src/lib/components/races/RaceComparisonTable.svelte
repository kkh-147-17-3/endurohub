<script lang="ts">
	import { page } from '$app/state';
	import { guestFavorites, updateGuestFavorites } from '$lib/guest-favorites-store';
	import { clientApiFetch } from '$lib/api.client';
	import { formatDate, formatDateDay } from '$lib/date';
	import { arenaMinFee } from '$lib/arena';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import Select from '$lib/components/eh/Select.svelte';
	import ComparisonShare from './ComparisonShare.svelte';
	import { comparisonFees, comparisonPath, courseLabel, datesOverlap, feeText, officialSite, type ComparisonItem } from '$lib/race-compare';
	import type { FavoriteToggleResponse, Race } from '$lib/types';

	interface Props {
		items: ComparisonItem[];
		onsaved: (id: number) => void;
		oncourse: (id: number, course: number) => void;
	}

	let { items, onsaved, oncourse }: Props = $props();
	const path = $derived(comparisonPath(items));
	const changed = $derived(items.some(item => item.course < 0));
	const columns = $derived(items.map(({ race, course }) => ({
		race,
		distance: race.distances?.[course],
		overlap: items.some(other => other.race.id !== race.id && datesOverlap(race, other.race)),
		official: officialSite(race.officialUrl),
	})));
	let pending = $state<Record<number, boolean>>({});
	let errors = $state<Record<number, string>>({});

	async function save(race: Race) {
		if (!page.data.user) {
			errors[race.id] = updateGuestFavorites({ add: race.id });
			return;
		}
		if (pending[race.id] || race.isFavorited) return;
		pending[race.id] = true;
		errors[race.id] = '';
		try {
			const response = await clientApiFetch<FavoriteToggleResponse>(
				`${raceCanonicalPath(race.slug)}/favorite/`, { method: 'PUT' }
			);
			if (!response.success || !response.favorited) throw new Error('Favorite update failed');
			onsaved(race.id);
		} catch {
			errors[race.id] = '관심 저장을 확인해 주세요.';
		} finally {
			pending[race.id] = false;
		}
	}
</script>

{#if path}
	{#key path}<ComparisonShare {path} />{/key}
{/if}
{#if changed}
	<p class="notice" role="status">코스 정보가 변경됐습니다. 비교할 코스를 다시 확인하세요.</p>
{/if}
<!-- svelte-ignore a11y_no_noninteractive_tabindex (Keyboard users need to scroll the table.) -->
<div class="scroll" tabindex="0" role="region" aria-label="코스별 비교">
	<table class:three={columns.length === 3}>
		<thead>
			<tr>
				<th scope="col">대회명</th>
				{#each columns as {race} (race.id)}
					<th scope="col">
						<a href={raceCanonicalPath(race.slug)}>{race.title}</a>
						<span class="sport">{race.sportLabel}</span>
					</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			<tr>
				<th scope="row">코스</th>
				{#each items as item (item.race.id)}
					{@const courses = item.race.distances ?? []}
					<td>
						{#if courses.length > 1 || (item.course < 0 && courses.length)}
							<Select ariaLabel={`${item.race.title} 코스`} value={String(item.course)}
								options={[...(item.course < 0 ? [{ value: '-1', label: '코스 선택', disabled: true }] : []), ...courses.map((course, index) => ({ value: String(index), label: courseLabel(course, index, courses) }))]}
								onchange={event => oncourse(item.race.id, Number((event.currentTarget as HTMLSelectElement).value))} />
						{:else}
							{courses.length ? courseLabel(courses[0], 0) : '미확인'}
						{/if}
					</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">참가비</th>
				{#each columns as {distance, race} (race.id)}
					{@const fees = comparisonFees(race, distance)}
					<td class="fee" aria-live="polite">
						{#if race.scheduleUnderReview}
							확인 필요
						{:else if fees.length > 1 || distance?.feeOptions?.length}
							<dl>
								{#each fees as fee}
									<div><dt>{fee.name}</dt><dd>{feeText(fee.price)}</dd></div>
								{/each}
							</dl>
						{:else if distance && !fees.length && race.minimumCondition}
							{@const from = distance.fee != null && distance.fee > 0 && distance.fee === arenaMinFee(race)}
							{feeText(distance.fee) + (from ? '부터' : '')}
							<span>{race.minimumCondition}</span>
							<a class="more" href={raceCanonicalPath(race.slug)}>참가 조건 확인</a>
						{:else}
							{feeText(fees[0]?.price ?? distance?.fee)}
						{/if}
					</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">일정</th>
				{#each columns as {race, overlap} (race.id)}
					<td>
						{#if race.scheduleUnderReview}일정 확인 필요
						{:else if race.raceDate}
							{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})
							{#if race.raceEndDate && race.raceEndDate !== race.raceDate}
								<br />~ {formatDate(race.raceEndDate)} ({formatDateDay(race.raceEndDate)})
							{/if}
							{#if overlap}<strong class="warning">일정 겹침</strong>{/if}
						{:else}미확인{/if}
					</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">접수 마감</th>
				{#each columns as {race} (race.id)}
					<td>
						{#if race.status === 'cancelled'}<strong class="warning">대회 취소</strong>
						{:else if race.scheduleUnderReview}확인 필요
						{:else if race.status === 'finished'}종료
						{:else}
							{race.registrationEnd ? formatDate(race.registrationEnd) : '미확인'}
							<span class:open={race.status === 'registration_open'}>{race.statusLabel}</span>
						{/if}
					</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">장소</th>
				{#each columns as {race} (race.id)}
					<td>{race.scheduleUnderReview ? '확인 필요' : race.location || race.address || race.region || '미확인'}</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">출발</th>
				{#each columns as {race, distance} (race.id)}
					<td>{race.scheduleUnderReview ? '확인 필요' : (distance?.startTime || race.startTime || '미확인').replace(/^(\d\d:\d\d):00$/, '$1')}</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">제한 시간</th>
				{#each columns as {race, distance} (race.id)}
					<td>{race.scheduleUnderReview ? '확인 필요' : distance?.cutoff || '미확인'}</td>
				{/each}
			</tr>
			<tr>
				<th scope="row">대회 안내</th>
				{#each columns as {race, official} (race.id)}
					<td>
						<a class="more" href={raceCanonicalPath(race.slug)}>상세 보기</a>
						{#if official}
							<a class="more" href={official} target="_blank" rel="noopener noreferrer">공식 홈페이지</a>
						{/if}
						{#if !page.data.user && $guestFavorites.ids.includes(race.id)}
							<a class="more" href="/mypage/favorites">이 브라우저에 저장됨</a>
						{:else if page.data.user && race.isFavorited}
							<span class="open">관심 대회에 저장됨</span>
						{:else}
							<button type="button" class="more" disabled={pending[race.id]} onclick={() => save(race)}>
								{pending[race.id] ? '저장 중' : page.data.user ? '관심 저장' : '이 브라우저에 저장'}
							</button>
							{#if errors[race.id]}<span role="alert">{errors[race.id]}</span>{/if}
						{/if}
					</td>
				{/each}
			</tr>
		</tbody>
	</table>
</div>

<style>
	.notice { padding: 10px 14px; color: var(--caution); font-size: 13px; }
	.scroll { overflow: auto; overscroll-behavior: contain; max-height: calc(90dvh - 130px); padding-bottom: env(safe-area-inset-bottom); }
	table { border-collapse: separate; border-spacing: 0; table-layout: fixed; width: 100%; font-size: 14px; text-align: left; }
	th, td { padding: 12px 18px; border-top: var(--border-hair); vertical-align: top; overflow-wrap: anywhere; word-break: keep-all; font-variant-numeric: tabular-nums; }
	th { color: var(--text-strong); background: var(--bg-section); font-weight: 600; }
	th:first-child { position: sticky; left: 0; width: 108px; font-size: 13px; color: var(--text-muted); }
	thead th { position: sticky; top: 0; z-index: 1; font-size: 16px; }
	thead th:first-child { z-index: 2; }
	.sport, td span, .warning { display: block; font-weight: 600; font-size: 13px; margin-top: 3px; color: var(--text-muted); }
	.fee { font-size: 17px; font-weight: 700; color: var(--text-strong); }
	.fee dl, .fee dd { margin: 0; }
	.fee dl > div + div { margin-top: 8px; }
	.fee dt { font-size: 13px; color: var(--text-muted); font-weight: 600; }
	.fee .more { font-size: 13px; }
	.warning, [role="alert"] { color: var(--caution); }
	.open, .more { color: var(--text-accent); }
	.more { display: block; padding: 6px 0; text-align: left; font-weight: 600; cursor: pointer; }
	.more:hover, th a:hover { text-decoration: underline; }
	.scroll :global(.eh-select) { width: 100%; min-height: 38px; padding: 0 28px 0 6px; font-size: 14px; }
	@media (max-width: 660px) {
		table { font-size: 13px; }
		th, td { padding: 10px 8px; }
		th:first-child { width: 72px; font-size: 12px; }
		thead th, .fee { font-size: 14px; }
		.scroll { max-height: calc(92dvh - 126px); }

		/* At phone widths a pinned label column can cover the start of a price.
		   Stack the row labels above three equal tracks so the whole row fits. */
		.three, .three thead, .three tbody { display: block; min-width: 0; }
		.three thead { position: sticky; top: 0; z-index: 1; }
		.three tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
		.three th { position: static; }
		.three th:first-child { grid-column: 1 / -1; width: auto; padding: 5px 8px; }
		.three th:not(:first-child), .three td { min-width: 0; padding: 8px 6px; border-top: none; }
		.three th:not(:first-child) { padding-top: 0; }
		.three th a { display: block; text-wrap: balance; }
		.three td + td, .three th:nth-child(n+3) { border-inline-start: var(--border-hair); }
		.three :global(.eh-select) { padding-left: 2px; font-size: 13px; }
	}
	@media (max-width: 350px) {
		.three td:has(:global(.eh-select)) { padding-inline: 3px; }
		.three :global(.eh-select) { font-size: 12px; }
	}
</style>
