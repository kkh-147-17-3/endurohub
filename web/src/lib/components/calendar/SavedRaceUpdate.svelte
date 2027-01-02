<script lang="ts">
	import { page } from '$app/state';
	import { clientApiFetch } from '$lib/api.client';
	import { formatDate, formatDateShort, kstTodayStr } from '$lib/date';
	import { guestFavorites } from '$lib/guest-favorites-store';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import type { Race } from '$lib/types';

	type Update = { race: Race; date: string; label: string; priority: number };
	const dayMs = 86_400_000;
	const memberId = $derived(page.data.user?.id);
	let today = $state(kstTodayStr());
	let update = $state.raw<Update | null>(null);
	let loaded = $state(false);
	let empty = $state(false);
	const loading = $derived(!loaded && Boolean(memberId || $guestFavorites.ids.length));

	function nextUpdate(race: Race, asOf: string): Update | null {
		if (!race?.slug || !race.title || race.status === 'finished') return null;
		if (race.scheduleUnderReview && race.status !== 'cancelled') return null;
		function validDay(value: string | null) {
			const time = Date.parse(value ?? '');
			return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value ? value : null;
		}

		const raceDate = validDay(race.raceDate);
		const start = validDay(race.registrationStart);
		const end = validDay(race.registrationEnd);
		const lastDay = validDay(race.raceEndDate) || raceDate;
		if (lastDay && lastDay < asOf) return null;

		function display(date: string) {
			return date.slice(0, 4) === asOf.slice(0, 4) ? formatDateShort(date) : formatDate(date);
		}

		// Rank by the next relevant date. On a tie, flag cancellations and deadlines first.
		if (race.status === 'cancelled') {
			return raceDate && raceDate >= asOf ? { race, date: raceDate, label: '대회 취소', priority: 0 } : null;
		}
		const open = race.status === 'registration_open';
		if (open && end === asOf) return { race, date: end, label: '오늘 접수 마감', priority: 1 };
		if (start && start >= asOf && (!raceDate || start <= raceDate) && (!end || start <= end)
			&& (race.status === 'upcoming' || (open && start === asOf))) {
			return { race, date: start, label: `${start === asOf ? '오늘' : display(start)} 접수 시작`, priority: 2 };
		}
		if (open && end && end > asOf && (!raceDate || end <= raceDate)) {
			const days = (Date.parse(end) - Date.parse(asOf)) / dayMs;
			return { race, date: end, label: `접수 마감 D-${days}`, priority: 1 };
		}
		if (!raceDate) return null;
		const label = raceDate < asOf ? '대회 진행 중' : raceDate === asOf ? '오늘 개최' : `${display(raceDate)} 개최`;
		return { race, date: raceDate < asOf ? asOf : raceDate, label, priority: 3 };
	}

	// Effects only run in the mounted browser. Filter and day navigation leave the request intact.
	$effect(() => {
		const ids = memberId ? null : $guestFavorites.ids;
		update = null;
		loaded = false;
		empty = false;
		if (ids && !ids.length) return;
		const asOf = today;
		const midnight = Date.parse(`${asOf}T00:00:00+09:00`) + dayMs;
		const timer = window.setTimeout(() => { today = kstTodayStr(); }, midnight - Date.now() + 50);
		const controller = new AbortController();
		const timeout = window.setTimeout(() => controller.abort(), 5000);
		let active = true;
		const request = ids
			? clientApiFetch<{ results: Race[] }>('/races/favorites/preview/', { method: 'POST', body: { ids }, signal: controller.signal })
			: clientApiFetch<{ results: Race[] }>('/me/favorites/races/?all=1', { signal: controller.signal });
		request.then(({ results }) => {
			if (!active || !Array.isArray(results)) return;
			empty = results.length === 0;
			update = results.map(race => nextUpdate(race, asOf))
				.filter((item): item is Update => item !== null)
				.sort((a, b) => a.date.localeCompare(b.date) || a.priority - b.priority)[0] ?? null;
		}).catch(() => { /* Keep the favorites link available if the update cannot be loaded. */ })
			.finally(() => {
				window.clearTimeout(timeout);
				if (active) loaded = true;
			});
		return () => {
			active = false;
			window.clearTimeout(timer);
			window.clearTimeout(timeout);
			controller.abort();
		};
	});
</script>

<aside class="saved" aria-label="관심 대회 소식" aria-busy={loading}>
	{#if update}
		<a class="race eh-row eh-row--wide" href={raceCanonicalPath(update.race.slug)}>
			<time class="eh-data" class:cancelled={update.race.status === 'cancelled'} datetime={update.date}>{update.label}</time>
			<strong title={update.race.title}>{update.race.title}</strong>
		</a>
	{:else if loading}
		<div class="race placeholder" aria-hidden="true">
			<span class="placeholder-date"></span>
			<span class="placeholder-title"></span>
		</div>
	{:else if empty || (!memberId && !$guestFavorites.ids.length && !$guestFavorites.unavailable)}
		<span class="race hint">대회 상세에서 ‘관심 대회 저장’을 누르세요.</span>
	{:else}
		<span class="race summary">저장한 일정</span>
	{/if}
	<a class="all" href="/mypage/favorites">관심 대회 전체 보기</a>
</aside>

<style>
	.saved {
		display: flex; align-items: center; gap: var(--sp-3);
		padding: var(--sp-1) var(--sp-4); background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-panel);
	}
	.saved a { text-decoration: none; }
	.race, .all { display: flex; align-items: center; min-height: 44px; }
	.race { min-width: 0; flex: 1; gap: var(--sp-3); color: var(--text-strong); font-size: 15px; line-height: 20px; }
	.summary { font-weight: 700; }
	.hint { color: var(--text-muted); word-break: keep-all; text-wrap: balance; }
	.placeholder span { display: block; height: 12px; background: var(--line); border-radius: var(--r-1); }
	.placeholder-date { flex: none; width: 66px; }
	.placeholder-title { width: 144px; max-width: 100%; }
	time, .all { flex: none; color: var(--text-accent); font-weight: 700; font-size: 13px; white-space: nowrap; }
	time.cancelled { color: var(--danger); }
	strong { min-width: 0; max-width: 100%; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
	.saved .all { text-decoration: underline; text-underline-offset: 3px; }
	@media (hover: hover) and (pointer: fine) {
		.race:hover strong { text-decoration: underline; text-underline-offset: 3px; }
	}
	@media (max-width: 600px) {
		.saved { padding: var(--sp-2) var(--sp-3); }
		.race { flex-direction: column; align-items: flex-start; justify-content: center; gap: 2px; font-size: 14px; }
	}
</style>
