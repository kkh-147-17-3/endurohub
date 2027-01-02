<script lang="ts">
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { onMount } from 'svelte';
    import { track } from '$lib/analytics';
    import { serializeJsonLd } from '$lib/seo/race-event';
    import type { Race, SportOption } from '$lib/types';
    import CalendarBoard from '$lib/components/calendar/CalendarBoard.svelte';

    let { data } = $props();

    let appUrl = $derived(data.appUrl || 'https://www.endurohub.kr');

    onMount(() => {
        track('home_view', { year: data.year as number, month: data.month as number });
    });

    let websiteSchema = $derived({
        '@context': 'https://schema.org',
        '@type': 'WebSite',
        name: '엔듀로허브',
        alternateName: 'EnduroHub',
        url: appUrl,
        description:
            '국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 일정과 접수 정보를 한곳에서 확인하세요.',
        potentialAction: {
            '@type': 'SearchAction',
            target: `${appUrl}/races?name={search_term_string}`,
            'query-input': 'required name=search_term_string'
        }
    });
</script>

<svelte:head>
    <title>국내 지구력 스포츠 대회 캘린더 - 엔듀로허브</title>
    <meta
        name="description"
        content="엔듀로허브에서 국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 일정을 캘린더와 리스트로 확인하세요."
    />
    {@html `<script type="application/ld+json">${serializeJsonLd(websiteSchema)}</script>`}
</svelte:head>

<ShareMeta
    title="국내 지구력 스포츠 대회 캘린더"
    description="마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회를 달력에서 찾고 접수 일정과 참가비를 확인하세요."
    imageAlt="엔듀로허브 국내 대회 캘린더"
/>

<CalendarBoard
    year={data.year as number}
    month={data.month as number}
    racesGrouped={data.racesGrouped as Record<string, Race[]>}
    publicMonths={data.publicMonths}
    previousMonth={data.previousMonth}
    nextMonth={data.nextMonth}
    sports={data.sports as SportOption[]}
    filterOptions={data.filters}
    regions={data.regions}
    recommendations={data.recommendations}
    registrations={data.registrations}
    basePath="/"
/>
