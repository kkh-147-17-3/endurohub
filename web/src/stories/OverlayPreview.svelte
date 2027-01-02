<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import type { LayoutData } from '../routes/$types';
	import RootLayout from '../routes/+layout.svelte';
	import RaceDetail from '../routes/races/[slug]/+page.svelte';
	import PostDetail from '../routes/posts/[id]/+page.svelte';
	import PostCreate from '../routes/posts/create/+page.svelte';
	import TimelinePreview from './TimelinePreview.svelte';
	import type { TimelineRace } from './timeline-fixtures';
	import Annual from '../routes/races/year/[year]/+page.svelte';
	import EventPopup from '$lib/components/EventPopup.svelte';
	import EditableField from '$lib/components/admin/EditableField.svelte';
	import ImageGalleryAdmin from '$lib/components/admin/ImageGalleryAdmin.svelte';
	import { communityData, raceData, referenceDate, yearData } from './capsule-fixtures';
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import { notify } from '$lib/notify';

	interface Props {
		owner?: boolean;
		notice?: 'success' | 'error';
	}

	let { owner = false, notice }: Props = $props();
	const layout = $derived(page.data as LayoutData);
	const path = $derived(page.url.pathname);
	const images = ['/images/home-hero.webp', '/images/home-hero-mobile.webp'];
	const detail = raceData('/races/winter-han-river-half');
	const race = {
		...detail.race, status: 'finished' as const, statusLabel: '종료', raceDate: '2026-12-10',
		raceEndDate: null, daysUntilRace: -2, isRegistrationOpen: false, giveawayImageSrcs: images
	};
	const races: TimelineRace[] = [
		{ ...race, userStatus: 'unknown' },
		{ ...race, id: 102, slug: 'autumn-half', title: '가을 하프 마라톤', raceDate: '2026-10-21',
			userStatus: 'logged', loggedCode: '하프', plannedCodes: ['하프'], result: { time: '1:47:11', pace: '', public: true } }
	];
	const posts = $derived(communityData(page.url).results);
	const comment = {
		id: 1, postId: 1, isReply: false, parentId: null, nickname: '겨울러너', content: '토요일 일정에 참여하고 싶어요.',
		createdAt: `${referenceDate}T02:30:00Z`, createdAtFormatted: referenceDate
	};
	const post = $derived({
		...posts[0], isOwner: owner, imageSrcs: images, commentCount: 2,
		content: '<p>수요일 저녁에는 잠실에서, 토요일 아침에는 여의도에서 달립니다. 함께 달릴 분을 모집합니다.</p>',
		comments: [{ ...comment, isOwner: owner, replies: [
			{ ...comment, id: 2, isReply: true, isOwner: true, parentId: 1, nickname: '한강러너', content: '토요일 아침 8시에 만나요.' }
		] }]
	});
	let eventVisible = $state(true);
	function showNotice() {
		if (notice) notify(notice === 'error' ? '링크를 복사하지 못했습니다. 주소창에서 복사해 주세요.' : '링크가 복사되었습니다.', notice);
	}
	onMount(() => {
		const hadTabbar = document.body.classList.contains('has-tabbar');
		document.body.classList.add('has-tabbar');
		return () => { if (!hadTabbar) document.body.classList.remove('has-tabbar'); };
	});
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}
<RootLayout data={layout}>
	{#if notice}
		<div class="demo"><button class="eh-btn eh-btn--secondary eh-btn--md" onclick={showNotice}>알림 다시 보기</button></div>
	{:else if path === '/admin/races/sample'}
		<div class="demo">
			<EditableField field="title" label="제목" value={race.title} locked save={async () => {}} onUnlock={async () => {}} />
			<ImageGalleryAdmin title="코스 이미지" kind="course" slug="sample" initialPaths={['sample']} initialUrls={images} />
		</div>
	{:else if path === '/posts/create'}
		<PostCreate data={{ ...layout, races: Object.values(yearData.races).flat().map(r => ({ ...r, raceDate: r.raceDate ?? '' })) }} form={null} />
	{:else if path === '/posts/1'}
		<PostDetail data={{ ...layout, post, hasLiked: false, prevPost: null, nextPost: posts[1],
			sidebar: { popularPosts: posts, recentPosts: posts, upcomingRaces: [], sameRacePosts: [] } }} />
	{:else if path === '/timeline'}
		<TimelinePreview {layout} {races} today={referenceDate} />
	{:else if path === '/races/winter-han-river-half'}
		<RaceDetail data={{ ...layout, ...detail, race }} form={null} />
	{:else}
		<Annual data={{ ...layout, ...yearData }} />
		{#if path === '/' && eventVisible}
			<EventPopup onClose={() => (eventVisible = false)} banner={{
				id: 0, version: 1, placement: 'home', dismissDays: 1, noticeId: 2, isLive: true,
				image: '/images/coffee-coupon-event-reward.webp', imageAlt: '커피 쿠폰 이벤트',
				imageWidth: 600, imageHeight: 1110, targetUrl: '/notice/coffee-coupon-event', ctaLabel: '이벤트 자세히 보기'
			}} />
		{/if}
	{/if}
</RootLayout>

<style>
	.demo { display: grid; justify-items: start; gap: 24px; padding: 80px 16px; }
</style>
