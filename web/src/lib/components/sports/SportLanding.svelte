<script lang="ts">
	import ShareMeta from '$lib/components/ShareMeta.svelte';
	import Button from '$lib/components/eh/Button.svelte';
	import Tabs from '$lib/components/eh/Tabs.svelte';
	import CalendarRaceList from '$lib/components/calendar/CalendarRaceList.svelte';
	import { serializeJsonLd } from '$lib/seo/race-event';
	import { raceCanonicalUrl } from '$lib/seo/race-url';
	import { SPORT_LANDINGS, sportMetadata, type SportLandingContent } from '$lib/seo/sport-landing';
	import type { Race } from '$lib/types';

	interface Props {
		content: SportLandingContent;
		races: Race[];
		total: number;
		openTotal: number | null;
		appUrl: string;
	}

	let {
		content,
		races,
		total,
		openTotal,
		appUrl,
	}: Props = $props();

	const sportTabs = SPORT_LANDINGS.map(({ sport, label, path }) => ({ id: sport, label, href: path }));
	const longList = $derived(races.length > 0);
	const openFilterCount = $derived(openTotal && openTotal < total ? openTotal : null);
	const searchUrl = $derived(`/races?sport=${content.sport}`);
	const pageUrl = $derived(`${appUrl}${content.path}`);
	const { title, description } = $derived(sportMetadata(content, races));

	// ── JSON-LD ───────────────────────────────────────────────────────────────
	// 목록 페이지이므로 CollectionPage + ItemList 로 표현한다. 개별 대회의
	// SportsEvent 마크업은 각 상세 페이지가 이미 들고 있으므로 여기서는 링크만 건다.
	let collectionSchema = $derived({
		'@context': 'https://schema.org',
		'@type': 'CollectionPage',
		name: title,
		description,
		url: pageUrl,
		inLanguage: 'ko-KR',
		mainEntity: {
			'@type': 'ItemList',
			numberOfItems: races.length,
			itemListElement: races.map((race, i) => ({
				'@type': 'ListItem',
				position: i + 1,
				name: race.title,
				url: raceCanonicalUrl(appUrl, race.slug),
			})),
		},
	});

	let breadcrumbSchema = $derived({
		'@context': 'https://schema.org',
		'@type': 'BreadcrumbList',
		itemListElement: [
			{ '@type': 'ListItem', position: 1, name: '홈', item: appUrl },
			{ '@type': 'ListItem', position: 2, name: '대회', item: `${appUrl}/races` },
			{ '@type': 'ListItem', position: 3, name: content.label, item: pageUrl },
		],
	});

	let faqSchema = $derived({
		'@context': 'https://schema.org',
		'@type': 'FAQPage',
		mainEntity: content.faqs.map((f) => ({
			'@type': 'Question',
			name: f.q,
			acceptedAnswer: { '@type': 'Answer', text: f.a },
		})),
	});
</script>

<svelte:head>
	<title>{title} - 엔듀로허브</title>
	<meta name="description" content={description} />
	{@html `<script type="application/ld+json">${serializeJsonLd(collectionSchema)}</script>`}
	{@html `<script type="application/ld+json">${serializeJsonLd(breadcrumbSchema)}</script>`}
	{@html `<script type="application/ld+json">${serializeJsonLd(faqSchema)}</script>`}
</svelte:head>

<ShareMeta title={title} {description} image={content.ogImage} imageAlt={content.h1} />

<div class="v-container eh-page sport-page">
	<header class="eh-page-head">
		<div class="intro">
			<h1 class="eh-h1">{content.h1}</h1>
			<div class="season">
				<p>{content.season}</p>
				{#if longList}<a href="#distances">코스 안내{@render chevron()}</a>{/if}
			</div>
		</div>
		<Tabs mode="navigation" label="종목별 대회" items={sportTabs} activeId={content.sport} />
	</header>

	<div class="schedule" class:long-list={longList}>
		<section aria-labelledby="upcoming">
			<div class="section-heading">
				<div class="heading-left">
					<h2 id="upcoming" class="eh-h2">
						다가오는 {content.label}
						{#if total > 0}<span class="eh-data">{total.toLocaleString('ko-KR')}개</span>{/if}
					</h2>
					{#if openFilterCount !== null}
						<a class="open-pill eh-data" href={`${searchUrl}&status=registration_open`}>
							접수 중 {openFilterCount.toLocaleString('ko-KR')}개 보기
						</a>
					{/if}
				</div>
				{#if races.length}
					<Button variant="secondary" size="sm" href={searchUrl}>상세 검색</Button>
				{/if}
			</div>

			{#if races.length}
				<CalendarRaceList tabular narrowFallback rows={races} groupByDate={false} showYear showSport={false} hideSingleCount />
				<div class="eh-panel schedule-foot">
					<span>접수 마감 대회는 하단에 구분 표시됩니다.</span>
					<a href={total > races.length ? `${searchUrl}&period=upcoming&ordering=race_date` : searchUrl}>
						{total > races.length ? `전체 ${total.toLocaleString('ko-KR')}개 대회 보기` : '상세 조건으로 대회 검색'}
					</a>
				</div>
			{:else}
				<div class="eh-panel empty">
					<p>아직 예정된 {content.label} 대회가 없습니다.</p>
					<Button variant="secondary" href={`${searchUrl}&period=all`}>전체 기간에서 찾기</Button>
				</div>
			{/if}
		</section>

		<div class="guide">
			<section aria-labelledby="distances">
				<div class="section-heading">
					<h2 id="distances" class="eh-h2">코스별 거리</h2>
				</div>
				<div class="eh-panel">
					<p class="course-intro">{content.lede}</p>
					<dl>
						{#each content.distances as course (course.label)}
							<div class="course">
								<dt>{course.label}</dt>
								{#if course.spec}<dd class="eh-data">{course.spec}</dd>{/if}
								<dd class="note">{course.note}</dd>
							</div>
						{/each}
					</dl>
				</div>
			</section>

			<section aria-labelledby="checklist">
				<div class="section-heading">
					<h2 id="checklist" class="eh-h2">신청 전 확인사항</h2>
				</div>
				<ul class="eh-panel checklist">
					{#each content.checklist as item (item)}
						<li>{item}</li>
					{/each}
				</ul>
			</section>

			<section aria-labelledby="faq">
				<div class="section-heading">
					<h2 id="faq" class="eh-h2">자주 묻는 질문</h2>
				</div>
				<div class="eh-panel">
					{#each content.faqs as faq (faq.q)}
						<details>
							<summary>{faq.q}{@render chevron()}</summary>
							<p>{faq.a}</p>
						</details>
					{/each}
				</div>
			</section>

			<nav aria-labelledby="related">
				<div class="section-heading">
					<h2 id="related" class="eh-h2">함께 보기</h2>
				</div>
				<ul class="eh-panel">
					{#each content.related as link (link.href)}
						<li>
							<a href={link.href}>
								<span>{link.label}<small>{link.desc}</small></span>
								{@render chevron()}
							</a>
						</li>
					{/each}
				</ul>
			</nav>
		</div>
	</div>
</div>

{#snippet chevron()}
	<svg width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 6 6 6-6 6" /></svg>
{/snippet}

<style>
	.sport-page { max-width: 1200px; }
	.eh-page-head { align-items: center; gap: var(--sp-4); }
	.intro { display: grid; gap: var(--heading-gap); }
	.season { display: flex; justify-content: space-between; align-items: center; gap: var(--sp-2); }
	.season a { display: none; }
	#distances { scroll-margin-top: calc(var(--header-height) + var(--sp-4)); }
	.schedule, .guide { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-6); align-items: start; }
	.section-heading, .heading-left, h2 {
		display: flex; flex-wrap: wrap; align-items: center; gap: var(--caption-gap);
	}
	.section-heading { justify-content: space-between; min-height: 34px; margin-bottom: var(--sp-3); }
	.open-pill {
		display: inline-flex; align-items: center; padding: 4px 11px; border-radius: var(--r-pill);
		background: var(--accent); color: #fff; font-size: var(--text-xs); font-weight: 700; text-decoration: none;
	}
	.open-pill:hover { opacity: 0.92; }
	.schedule-foot {
		display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-2);
		margin-top: var(--sp-3); padding: 11px var(--sp-4); font-size: var(--text-xs); color: var(--text-muted);
	}
	.schedule-foot a { color: var(--text-accent); font-weight: 700; text-decoration: none; }
	.schedule-foot a:hover { text-decoration: underline; }
	h2 span, .note, small {
		font-size: var(--text-caption); font-weight: var(--w-body); color: var(--text-muted); letter-spacing: var(--track-body);
	}
	.empty {
		display: grid; justify-items: center; text-align: center; gap: var(--sp-4);
		padding: var(--sp-8) var(--sp-4); color: var(--text-muted); font-size: var(--text-body-sm);
	}

	.guide .eh-panel { padding-inline: var(--sp-4); font-size: var(--text-body-sm); overflow-wrap: anywhere; }
	.course-intro { padding-block: var(--sp-4); color: var(--text-muted); }
	.course, details + details, li + li { border-top: var(--border-hair); }
	.course {
		display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
		gap: var(--value-gap) var(--sp-3); padding-block: var(--sp-3);
	}
	dt, .course .eh-data, summary, .guide a { color: var(--text-strong); font-weight: var(--w-heading); }
	.course .eh-data { color: var(--text-accent); }
	.note { flex-basis: 100%; }
	.guide ul { list-style: none; margin: 0; }
	.checklist li { padding-block: var(--sp-3); }

	summary, .guide a {
		display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2);
		min-height: 48px; margin-inline: calc(-1 * var(--sp-2)); padding: var(--sp-3) var(--sp-2);
		border-radius: var(--r-2); list-style: none; cursor: pointer; text-decoration: none;
	}
	summary::-webkit-details-marker { display: none; }
	svg { flex: none; color: var(--text-muted); }
	summary svg, .season svg { transform: rotate(90deg); }
	details[open] svg { transform: rotate(-90deg); }
	details p { padding-bottom: var(--sp-4); color: var(--text-muted); }
	small { display: block; margin-top: var(--value-gap); }
	@media (hover: hover) and (pointer: fine) {
		summary:hover, .guide a:hover { background: var(--paper-100); color: var(--text-accent); }
	}

	@media (min-width: 769px) {
		.eh-page-head { grid-template-columns: minmax(0, 1fr) auto; }
		.guide { grid-template-columns: repeat(2, minmax(0, 1fr)); }
		/* 한두 건뿐인 종목은 안내를 목록 아래에 두어 긴 빈 열이 생기지 않게 한다. */
		.long-list { grid-template-columns: minmax(0, 1fr) minmax(320px, 35%); }
		.long-list .guide { grid-template-columns: minmax(0, 1fr); }
	}
	@media (max-width: 960px) {
		.eh-page-head { --tab-inline-padding: var(--sp-3); }
	}
	@media (max-width: 768px) {
		.season a {
			display: inline-flex; flex: none; align-items: center; gap: var(--sp-1);
			min-height: 44px; margin-block: -11px; font-size: var(--text-caption);
			font-weight: var(--w-heading); text-decoration: none; color: var(--text-accent);
		}
		.season svg { color: inherit; }
	}
	@media (max-width: 460px) {
		.eh-page-head { --tab-inline-padding: var(--sp-1); }
		.eh-page-head :global(.eh-tabs) { width: 100%; gap: var(--sp-1); }
		.eh-page-head :global(.eh-tab) { flex-grow: 1; min-width: 44px; }
		.guide { gap: var(--sp-5); }
	}
	@media (max-width: 359px) {
		.eh-page-head :global(.eh-tab) { font-size: var(--text-caption); }
	}
</style>
