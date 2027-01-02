<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { summarizeYear } from '$lib/year-schedule';
    import { sportLabels } from '$lib/race';
    import YearSchedule from '$lib/components/races/YearSchedule.svelte';

    let { data } = $props();

    const year = $derived(data.year);
    const overview = $derived(summarizeYear(data.races));
    const sports = $derived(overview.sports.map(({ sport }) => sportLabels[sport]));
    const title = $derived(`${year}년 ${sports.slice(0, 2).join('·') || '국내'}${sports.length > 2 ? ' 등' : ''} 대회 일정과 접수 정보`);
    const distribution = $derived(overview.sports.map(({ sport, count }) => `${sportLabels[sport]} ${count}개`).join(', '));
    const description = $derived(overview.total
        ? `${year}년 대회 일정에 ${distribution}가 등록됐습니다. 월별 달력에서 개최일과 지역을 비교하고 접수 상태를 확인하세요.`
        : `${year}년 국내 대회 일정입니다. 새 대회가 등록되면 월별로 확인할 수 있습니다.`);
    const scheduleOgYears = [2025, 2026, 2027, 2028];
    const ogImage = $derived(
        scheduleOgYears.includes(year)
            ? `/images/og-schedule-${year}.png`
            : '/images/og-calendar.png'
    );
</script>

<svelte:head>
    <title>{title} - 엔듀로허브</title>
    <meta name="description" content={description} />
</svelte:head>

<ShareMeta
    {title}
    {description}
    image={ogImage}
/>

<YearSchedule {year} {overview} racesByMonth={data.races} referenceDate={data.referenceDate} publicMonths={data.publicMonths} archiveYears={data.archiveYears} />
