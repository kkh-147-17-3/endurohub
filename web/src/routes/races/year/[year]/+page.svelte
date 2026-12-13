<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { sportLabels } from '$lib/race';
    import YearSchedule from '$lib/components/races/YearSchedule.svelte';

    let { data } = $props();

    const { year, totalCount } = $derived(data);
    const sports = $derived.by(() => {
        const present = new Set(Object.values(data.races).flat().map(race => race.sport));
        return Object.entries(sportLabels).filter(([code]) => present.has(code as keyof typeof sportLabels)).map(([, label]) => label);
    });
    const title = $derived(`${year}년 ${sports.slice(0, 2).join('·') || '국내'}${sports.length > 2 ? ' 등' : ''} 대회 일정과 접수 정보`);
    const description = $derived(totalCount
        ? `${year}년 국내 ${sports.join(', ')} 대회 ${totalCount}개의 개최일과 지역, 접수 상태를 월별로 확인하세요.`
        : `${year}년 국내 대회 일정입니다. 새 대회가 등록되면 월별로 확인할 수 있습니다.`);
    const scheduleOgYears = [2025, 2026, 2027, 2028];
    const ogImage = $derived(
        scheduleOgYears.includes(year)
            ? '/images/og-schedule-' + year + '.png'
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

<YearSchedule {year} racesByMonth={data.races} referenceDate={data.referenceDate} />
