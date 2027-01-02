<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { raceCourseOptions } from '$lib/race-result';
	import { formatTime } from '$lib/tools/pace-calculator';
	import { canRegister } from '$lib/calendar-filters';
	import { onSeasonWrite } from '../../.storybook/mocks/api.client';
	import type { LayoutData } from '../routes/$types';
	import Season from '../routes/timeline/+page.svelte';
	import { finishMetric, type TimelineRace } from './timeline-fixtures';

	interface Props {
		layout: LayoutData;
		today: string;
		races: TimelineRace[];
		scenario?: 'empty' | 'unavailable';
	}

	let { layout, today, races, scenario }: Props = $props();

	const firstUrl = page.url;
	const year = $derived(Number(page.url.searchParams.get('year')) || layout.currentYear);
	const unavailable = $derived(scenario === 'unavailable' && page.url === firstUrl);
	const edits = $state<Record<string, TimelineRace>>({});
	const selected = $derived(races.filter(r => r.raceDate?.startsWith(`${year}-`)));
	const personal = $derived(unavailable || !layout.user || scenario === 'empty' ? []
		: selected.map(race => edits[race.slug] ?? race));
	const suggestions = $derived(unavailable || layout.user ? [] : (year === layout.currentYear
		? races.filter(r => canRegister(r) && r.raceDate && r.raceDate >= today)
		: selected).slice(0, 3));

	// Only the mounted preview owns these edits. A new story starts with clean fixtures.
	onMount(() => onSeasonWrite((slug, { method, body }) => {
		const race = personal.find(entry => entry.slug === slug);
		if (!race) return;
		if (method === 'PUT' && body?.status) {
			edits[slug] = { ...race, userStatus: body.status, isFavorited: body.status === 'maybe' || race.isFavorited };
		} else if (method === 'DELETE') {
			edits[slug] = { ...race, userStatus: 'unknown', plannedCodes: [], loggedCode: undefined, result: undefined };
		} else if (method === 'PATCH' && race.result) {
			edits[slug] = { ...race, result: { ...race.result, public: false } };
		} else if (method === 'POST' && body?.course_code) {
			const course = raceCourseOptions(race.distances, race.sport, race.sportLabel)
				.find(item => item.code === body.course_code);
			const duration = (body.hours ?? 0) * 3600 + (body.minutes ?? 0) * 60 + (body.seconds ?? 0);
			edits[slug] = {
				...race, userStatus: 'logged', loggedCode: body.course_code, plannedCodes: [body.course_code],
				result: {
					time: formatTime(duration), pb: body.is_personal_best, public: body.is_public,
					pace: finishMetric(race.sport, course?.distanceKm ?? 0, duration)
				}
			};
		}
	}));
</script>

<Season data={{
	...layout, explicitYear: true, isAuthed: !!layout.user, seasonYear: year, latestYear: layout.currentYear + 1,
	seasonToday: today, seasonUnavailable: unavailable, races: personal, publicRaces: suggestions
}} />
