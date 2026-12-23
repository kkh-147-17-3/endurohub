<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { onMount } from 'svelte';
    import type { Race, SportOption } from '$lib/types';
    import { track } from '$lib/analytics';
    import CalendarBoard from '$lib/components/calendar/CalendarBoard.svelte';

    let { data } = $props();

    const year = $derived(data.year as number);
    const month = $derived(data.month as number);
    onMount(() => {
        track('calendar_view', { year, month });
    });
</script>

<svelte:head>
    <title>{year}년 {month}월 대회 캘린더 - 엔듀로허브</title>
    <meta name="description" content="{year}년 {month}월 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 일정입니다." />
</svelte:head>

<ShareMeta
    title="{year}년 {month}월 대회 캘린더"
    description="{year}년 {month}월에 열리는 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회를 날짜별로 확인하세요."
    image="/images/og-calendar.png"
    imageAlt="엔듀로허브 대회 캘린더"
/>

<CalendarBoard
    {year}
    {month}
    racesGrouped={data.racesGrouped as Record<string, Race[]>}
    publicMonths={data.publicMonths}
    previousMonth={data.previousMonth}
    nextMonth={data.nextMonth}
    sports={data.sports as SportOption[]}
    filterOptions={data.filters}
    regions={data.regions}
    basePath="/calendar"
/>
