<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import YearSchedule from '$lib/components/races/YearSchedule.svelte';

    let { data } = $props();

    const { year, totalCount } = $derived(data);
    const scheduleOgYears = [2025, 2026, 2027, 2028];
    const ogImage = $derived(
        scheduleOgYears.includes(year)
            ? '/images/og-schedule-' + year + '.png'
            : '/images/og-calendar.png'
    );
</script>

<svelte:head>
    <title>{year}년 대회 일정 - 엔듀로허브</title>
    <meta
        name="description"
        content="{year}년 국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 일정을 월별로 확인하세요. 총 {totalCount}개 대회"
    />
</svelte:head>

<ShareMeta
    title="{year}년 대회 일정"
    description="{year}년 국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 {totalCount}개를 월별로 확인하세요."
    image={ogImage}
/>

<YearSchedule {year} racesByMonth={data.races} referenceDate={data.referenceDate} />
