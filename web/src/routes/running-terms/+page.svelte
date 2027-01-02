<script lang="ts">
    import { serializeJsonLd } from '$lib/seo/race-event';
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import ToolsShell from '$lib/components/arena/ToolsShell.svelte';
    import { SearchBar, FilterChip, Button } from '$lib/components/eh';
    import {
        glossaryCats,
        glossaryGroups,
        glossaryTerms,
        glossarySearchKey,
        glossaryMatches,
        type GlossaryCategory
    } from '$lib/tools/glossary-data';

    let { data: _data } = $props();

    const ALPHA = glossaryGroups.map((g) => g.key);

    const OTHER_TOOLS = [
        { t: '페이스 계산기', d: '거리·목표 시간으로 구간 페이스 산출', href: '/tools/pace-calculator' },
        { t: '훈련 플랜', d: '목표 대회까지 주차별 단계 구성', href: '/tools/training-plan' },
        { t: 'VDOT 계산기', d: '최근 기록의 거리별 참고 기록', href: '/tools/vo2max' },
        { t: '구간표 만들기', d: '대회별 목표 통과 시각 만들기', href: '/tools/race-plan' },
        { t: '대회 기록 예측', d: 'Riegel 공식 기반 거리별 예상 기록', href: '/tools/race-predictor' }
    ];

    let q = $state('');
    let activeCat = $state<GlossaryCategory | 'all'>('all');
    let open = $state<Record<string, boolean>>({});
    let jump = $state<string | null>(null);

    let groupRefs: Record<string, HTMLElement | null> = {};

    function catKo(id: GlossaryCategory | 'all'): string {
        return glossaryCats.find((c) => c.id === id)?.ko ?? id;
    }

    const query = $derived(glossarySearchKey(q));

    // Category counts respect the search, ignore the active category.
    let counts = $derived.by(() => {
        const c: Record<string, number> = { all: 0 };
        for (const cc of glossaryCats) if (cc.id !== 'all') c[cc.id] = 0;
        for (const t of glossaryTerms) {
            if (glossaryMatches(t, query)) {
                c.all++;
                c[t.cat]++;
            }
        }
        return c;
    });

    let groups = $derived.by(() => {
        return glossaryGroups
            .map((g) => ({
                key: g.key,
                terms: g.terms.filter((t) => {
                    if (activeCat !== 'all' && t.cat !== activeCat) return false;
                    return glossaryMatches(t, query);
                })
            }))
            .filter((g) => g.terms.length > 0);
    });

    let shown = $derived(groups.reduce((n, g) => n + g.terms.length, 0));
    let availKeys = $derived(new Set(groups.map((g) => g.key)));
    let allOpen = $derived(shown > 0 && groups.every((g) => g.terms.every((t) => open[t.ko])));

    function toggle(ko: string) {
        open = { ...open, [ko]: !open[ko] };
    }

    function toggleAll() {
        if (allOpen) {
            open = {};
        } else {
            const o: Record<string, boolean> = {};
            for (const g of groups) for (const t of g.terms) o[t.ko] = true;
            open = o;
        }
    }

    function jumpTo(key: string) {
        if (!availKeys.has(key)) return;
        jump = key;
        const el = groupRefs[key];
        if (el) {
            el.focus({ preventScroll: true });
            el.scrollIntoView({ block: 'start' });
        }
    }

    // SEO: FAQ structured data from the first 20 terms.
    let faqSchema = $derived({
        '@context': 'https://schema.org',
        '@type': 'FAQPage',
        mainEntity: glossaryTerms.slice(0, 20).map((t) => ({
            '@type': 'Question',
            name: `${t.ko}이란?`,
            acceptedAnswer: { '@type': 'Answer', text: t.def }
        }))
    });
</script>

<svelte:head>
    <title>러닝 용어 사전 - 엔듀로허브</title>
    <meta
        name="description"
        content="마라톤 러닝 용어 사전 - LSD, 인터벌, 템포런, VO2max, 네거티브 스플릿, 카보로딩 등 러닝 용어를 초보자도 이해하기 쉽게 설명합니다."
    />
    {@html `<script type="application/ld+json">${serializeJsonLd({
        '@context': 'https://schema.org',
        '@type': 'WebPage',
        name: '러닝 용어 사전 — 엔듀로허브',
        description:
            '마라톤, 러닝 용어 사전 - LSD, 인터벌, 템포런, VO2max, 네거티브 스플릿 등 러닝 용어를 쉽게 알아보세요.'
    })}</script>`}
    {@html `<script type="application/ld+json">${serializeJsonLd(faqSchema)}</script>`}
    {@html `<script type="application/ld+json">${serializeJsonLd({
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        itemListElement: [
            { '@type': 'ListItem', position: 1, name: '홈', item: 'https://www.endurohub.kr' },
            { '@type': 'ListItem', position: 2, name: '도구', item: 'https://www.endurohub.kr/tools' },
            { '@type': 'ListItem', position: 3, name: '러닝 용어 사전' }
        ]
    })}</script>`}
</svelte:head>

<ShareMeta
    title="러닝 용어 사전"
    description="LSD, 인터벌, 템포런, VO2max, 네거티브 스플릿 등 러닝 용어를 쉽게 알아보세요."
    image="/images/og-running-terms.png"
/>

<ToolsShell currentPath="/running-terms">
<div class="v-container tool-page glossary">
    <section class="eh-panel tool-panel" aria-label="용어 검색과 필터">
        <SearchBar bind:value={q} placeholder="러닝 용어를 입력하세요" ariaLabel="러닝 용어 검색" oninput={() => (jump = null)} />

        <div class="catrow" role="group" aria-label="용어 분류">
            {#each glossaryCats as c (c.id)}
                <FilterChip
                    selected={activeCat === c.id}
                    count={counts[c.id]}
                    onclick={() => {
                        activeCat = c.id;
                        jump = null;
                    }}
                >
                    {c.ko}
                </FilterChip>
            {/each}
        </div>

        <nav class="alpha" aria-label="초성 색인">
            {#each ALPHA as k (k)}
                <button
                    class="ai eh-data {jump === k ? 'on' : ''}"
                    type="button"
                    aria-current={jump === k ? 'location' : undefined}
                    disabled={!availKeys.has(k)}
                    onclick={() => jumpTo(k)}
                >
                    {k}
                </button>
            {/each}
        </nav>
    </section>

    <div class="resmeta">
        <div class="summary">
            <h2 class="eh-h2">검색 결과</h2><span class="tool-note" role="status">{shown}개</span>
        </div>
        {#if shown > 0}
            <Button variant="secondary" size="sm" onclick={toggleAll}>{allOpen ? '모두 접기' : '모두 펼치기'}</Button>
        {/if}
    </div>

    {#if shown === 0}
        <div class="eh-panel tool-panel empty">일치하는 용어가 없습니다. 다른 검색어나 카테고리를 시도하세요.</div>
    {:else}
        <div class="grouplist">
            {#each groups as g (g.key)}
                <section class="eh-panel tool-panel grp" bind:this={groupRefs[g.key]} tabindex="-1" aria-label={`${g.key} 용어`}>
                    <div class="grp-hd">
                        <h3 class="eh-h3 eh-data">{g.key}</h3>
                        <span class="gc">{g.terms.length}개</span>
                    </div>
                    <div>
                        {#each g.terms as term (term.ko)}
                            {@const isOpen = !!open[term.ko]}
                            <div class="term {isOpen ? 'open' : ''}">
                                <button class="term-row eh-row eh-row--wide" onclick={() => toggle(term.ko)} aria-expanded={isOpen}>
                                    {#if activeCat === 'all'}<span class="cat">{catKo(term.cat)}</span>{/if}
                                    <span class="name">
                                        <span class="ko">{term.ko}</span>
                                        {#if term.en}<span class="en">{term.en}</span>{/if}
                                    </span>
                                    <span class="short">{term.short}</span>
                                    <span class="tog" aria-hidden="true">
                                        <svg
                                            width="14"
                                            height="14"
                                            viewBox="0 0 24 24"
                                            fill="none"
                                            stroke="currentColor"
                                            stroke-width="2"
                                            stroke-linecap="round"
                                        >
                                            <path d="M12 5v14M5 12h14" />
                                        </svg>
                                    </span>
                                </button>
                                {#if isOpen}<div class="definition"><p>{term.def}</p></div>{/if}
                            </div>
                        {/each}
                    </div>
                </section>
            {/each}
        </div>
    {/if}

    <section class="eh-panel tool-panel other">
        <h2 class="eh-h2">다른 도구</h2>
        <div class="other-grid">
            {#each OTHER_TOOLS as o (o.href)}
                <a class="eh-row" href={o.href}>
                    <strong>{o.t}</strong>
                    <span class="od">{o.d}</span>
                </a>
            {/each}
        </div>
    </section>
</div>
</ToolsShell>

<style>
    .glossary, .grouplist { display: grid; gap: var(--sp-3); }
    .catrow, .alpha, .resmeta, .summary, .grp-hd { display: flex; flex-wrap: wrap; align-items: center; gap: var(--caption-gap); }
    .resmeta { justify-content: space-between; align-items: center; }
    .alpha button {
        min-width: 34px; min-height: 34px; border: var(--border-hair); border-radius: var(--r-2);
        color: var(--text-body); background: var(--surface-card); font-size: var(--text-caption);
    }
    .alpha button:disabled { opacity: 0.45; }
    .alpha button.on { color: var(--text-accent); border-color: var(--accent-border); background: var(--accent-tint); }
    .grp { scroll-margin-top: calc(var(--header-height) + var(--sp-3)); gap: var(--sp-2); }
    .gc, .cat, .en, .od { color: var(--text-muted); font-size: var(--text-caption); }
    .term + .term { border-top: var(--border-hair); }
    .term-row {
        width: calc(100% + 2 * var(--sp-2)); min-height: 44px; padding-block: var(--sp-3); display: grid;
        grid-template-columns: minmax(0, 1fr) auto; align-items: baseline; gap: var(--value-gap) var(--sp-3);
        text-align: left; font-size: var(--text-body-sm);
    }
    .term.open .ko { color: var(--text-accent); }
    .cat { grid-column: 1; }
    .name { grid-column: 1; display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px var(--caption-gap); }
    .ko { font-weight: var(--w-heading); color: var(--text-strong); }
    .short { grid-column: 1; color: var(--text-muted); }
    .tog { grid-column: 2; grid-row: 1 / span 2; color: var(--text-muted); align-self: center; }
    .term-row:has(.cat) .tog { grid-row-end: 4; }
    .term.open .tog { color: var(--text-accent); transform: rotate(45deg); }
    .definition { margin-bottom: var(--sp-3); padding: var(--sp-3); border-radius: var(--r-2); background: var(--bg-section); font-size: var(--text-body-sm); color: var(--text-body); }
    .empty { color: var(--text-muted); font-size: var(--text-body-sm); }
    .other-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-2); }
    .other-grid a { display: grid; gap: var(--value-gap); padding: var(--sp-3); background: var(--bg-section); border-radius: var(--r-2); }
    @media (hover: hover) and (pointer: fine) {
        .alpha button:not(.on, :disabled):hover { color: var(--text-strong); background: var(--paper-100); }
        .term-row:hover { background: var(--paper-100); }
        .term-row:hover :is(.ko, .tog), .other-grid a:hover strong { color: var(--text-accent); }
    }
    @media (max-width: 480px) { .other-grid { grid-template-columns: minmax(0, 1fr); } }
</style>
