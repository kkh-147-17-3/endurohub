<script lang="ts">
    import { onMount } from 'svelte';
    import { track } from '$lib/analytics';
    import type { Race, SportOption } from '$lib/types';
    import CalendarBoard from '$lib/components/calendar/CalendarBoard.svelte';
    import HomeCommunityHighlights from '$lib/components/home/HomeCommunityHighlights.svelte';

    let { data } = $props();

    let appUrl = $derived(data.appUrl || 'https://www.endurohub.kr');

    onMount(() => {
        track('home_view', { year: data.year as number, month: data.month as number });
    });

    let websiteSchema = $derived({
        '@context': 'https://schema.org',
        '@type': 'WebSite',
        name: 'endurohub',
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
    <title>엔듀로허브 - 국내 지구력 스포츠 대회 캘린더</title>
    <meta
        name="description"
        content="엔듀로허브에서 국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 일정을 캘린더와 리스트로 확인하세요."
    />
    <meta property="og:type" content="website" />
    <meta property="og:title" content="엔듀로허브 - 국내 지구력 스포츠 대회 캘린더" />
    <meta
        property="og:description"
        content="국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 일정을 캘린더와 리스트로 확인하세요."
    />
    <meta property="og:image" content="{appUrl}/images/og-image.png" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:image" content="{appUrl}/images/og-image.png" />
    {@html `<script type="application/ld+json">${JSON.stringify(websiteSchema)}</script>`}
</svelte:head>

<CalendarBoard
    year={data.year as number}
    month={data.month as number}
    racesGrouped={data.racesGrouped as Record<string, Race[]>}
    previousMonth={data.previousMonth}
    nextMonth={data.nextMonth}
    sports={data.sports as SportOption[]}
    regions={data.regions}
    basePath="/"
/>

<HomeCommunityHighlights
    reviews={data.recentReviews}
    records={data.recentRecords}
/>
