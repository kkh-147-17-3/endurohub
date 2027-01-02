<script lang="ts" module>
    declare const Kakao: any;
    declare const kakao: any;
</script>

<script lang="ts">
    import { page } from '$app/state';
    import { loginHref } from '$lib/auth-return';
    import { afterNavigate, goto, replaceState } from '$app/navigation';
    import { onMount, tick } from 'svelte';
    import { courseDistanceDetail, displayCourseName, feeText, officialSite } from '$lib/race-compare';
    import { showTrailDateGuide } from '$lib/race';
    import { isCalendarNavigation, readCalendarReturn } from '$lib/calendar-filters';
    import { copyWithNotice, notify } from '$lib/notify';
    import ShareMeta from '$lib/components/ShareMeta.svelte';
    import { raceImageUrl, racePreview } from '$lib/og/race-card';
    import ShareDialog from '$lib/components/eh/ShareDialog.svelte';
    import ImageViewer from '$lib/components/eh/ImageViewer.svelte';
    import { raceListLabel, raceListReturn } from '$lib/race-return';
    import RaceEntryGuide from '$lib/components/races/RaceEntryGuide.svelte';
    import RaceCourses from '$lib/components/races/RaceCourses.svelte';
    import { planCourses } from '$lib/tools/race-pace';
    import RacePacePlan from '$lib/components/races/RacePacePlan.svelte';
    import RaceOptions from '$lib/components/races/RaceOptions.svelte';
    import RaceEditionAlert from '$lib/components/races/RaceEditionAlert.svelte';
    import RaceRecommendations from '$lib/components/races/RaceRecommendations.svelte';
    import { finishAllowed } from '$lib/race-result';
    import ReviewForm from '$lib/components/ReviewForm.svelte';
    import { Badge, Button, FilterChip, Select } from '$lib/components/eh';
    import { BADGE_LABELS, dsBadgeStatus } from '$lib/components/eh/meta';
    import type { Race, RaceGuide, RegistrationPhase, Review, ReviewStats, Distance, FavoriteToggleResponse, LikeToggleResponse, SeasonRecord } from '$lib/types';
    import { formatDate, formatDateFull, formatDateDay, formatDateShort, formatDistanceToNow, kstTodayStr } from '$lib/date';
    import {
        arenaFeeRange,
        arenaMinFee,
    } from '$lib/arena';
    import { sportLandingPath } from '$lib/seo/sport-landing';
    import { buildRaceEventSchema, serializeJsonLd } from '$lib/seo/race-event';
    import { raceCanonicalUrl } from '$lib/seo/race-url';
    import { track, trackOutboundClick, trackRaceAction } from '$lib/analytics';
    import { guestFavorites, updateGuestFavorites } from '$lib/guest-favorites-store';
    import { raceTimeline } from '$lib/race-timeline';
    import { raceCanonicalPath } from '$lib/seo/race-url';
    import { clientApiFetch } from '$lib/api.client';

    let { data, form } = $props();

    type ReviewFormErrors = Record<string, string[]>;

    function errorKey(path: string[]): string {
        const keys = path.map((key) => key.replace(/([a-z0-9])([A-Z])/g, '$1_$2').toLowerCase());
        const leaf = keys.at(-1) ?? 'review';
        if (leaf === 'detail') return 'review';
        if (leaf === 'non_field_errors') {
            return keys.at(-2) === 'race_record' ? 'race_record' : 'review';
        }
        return leaf;
    }

    function flattenReviewErrors(value: unknown): ReviewFormErrors {
        const flattened: ReviewFormErrors = {};

        function add(path: string[], messages: string[]) {
            if (messages.length === 0) return;
            const key = errorKey(path);
            flattened[key] = [...(flattened[key] ?? []), ...messages];
        }

        function visit(current: unknown, path: string[]) {
            if (Array.isArray(current)) {
                add(path, current.filter((item): item is string => typeof item === 'string'));
                return;
            }
            if (typeof current === 'string') {
                add(path, [current]);
                return;
            }
            if (!current || typeof current !== 'object') return;
            for (const [key, child] of Object.entries(current)) {
                visit(child, [...path, key]);
            }
        }

        visit(value, []);
        return flattened;
    }

    const race: Race = $derived(data.race);
    const underReview = $derived(!!race.scheduleUnderReview && race.status !== 'cancelled');
    const confirmed = $derived(underReview ? race.officialConfirmation : undefined);
    const confirmationUrl = $derived(officialSite(confirmed?.corroboratingUrl ?? null));
    const reviewLabel = $derived(confirmed?.date ? '접수 확인 필요' : '일정 확인 필요');
    const guide: RaceGuide | undefined = $derived(
        data.canonicalSlug || underReview || race.status === 'cancelled' ? undefined : race.entryGuide
    );
    const multiDay = $derived(!!(race.raceDate && race.raceEndDate && race.raceEndDate > race.raceDate));
    const today = kstTodayStr();
    const inProgress = $derived(!underReview && race.status !== 'cancelled' && race.status !== 'finished'
        && race.raceDate && race.raceEndDate && race.raceDate < today && race.raceEndDate >= today);
    const deadline = $derived(!underReview && race.status === 'registration_open' ? race.daysUntilRegistrationEnd : null);
    const registrationHint = $derived(deadline != null && deadline >= 0
        ? (deadline === 0 ? '오늘 마감' : `마감 D-${deadline}`) : '');
    const reviews: Review[] = $derived(data.reviews);
    const reviewStats: ReviewStats = $derived(data.reviewStats);
    const hasReviewed: boolean = $derived(data.hasReviewed);
    const seasonRecords: SeasonRecord[] = $derived(data.seasonRecords ?? []);
    const reviewFormErrors = $derived(flattenReviewErrors(form?.errors));

    const appUrl = $derived(data.appUrl || 'https://www.endurohub.kr');
    const kakaoJsKey = $derived(data.kakaoJsKey as string);
    const isAdmin: boolean = $derived(data.isAdmin ?? false);
    const reviewNickname = $derived(
        page.data.user?.nickname || page.data.user?.email?.split('@')[0] || '',
    );
    const pageUrl = $derived(raceCanonicalUrl(appUrl, data.canonicalSlug || race.slug));

    // Only an original public document can recover if the route chunk fails to load.
    let pending = $state(true);
    onMount(() => { pending = false; });
    const publicDocument = $derived(pending && page.status === 200 && !page.data.user && !isAdmin
        && !form && !underReview && !data.canonicalSlug && race.raceDate ? data.canonicalRacePath : undefined);

    const badgeStatus = $derived(dsBadgeStatus(race.status, race.daysUntilRegistrationEnd));
    const showClosingDate = $derived(badgeStatus === 'closing' && !!registrationHint && !race.registrationReview && !inProgress);
    const isCancelled = $derived(race.status === 'cancelled');
    const distanceList = $derived((race.publishedCourses ?? race.distances ?? []) as Distance[]);
    const paceCourses = $derived(planCourses(race, distanceList, today));
    let pacePlan = $state<ReturnType<typeof RacePacePlan>>();
    const courseNames = $derived([...new Set(distanceList.map((course) => typeof course === 'string'
        ? course : course.name || fmtKm(course.distanceMeter)).filter(Boolean))]);
    const selectable = $derived(distanceList.some(course => course.selectableDays?.length));
    const starts = $derived([...new Set([selectable ? null : race.startTime, ...distanceList.map(course => course.startTime)]
        .filter((value): value is string => !!value).map(timeLabel))].sort());
    const courseStarts = $derived(distanceList.map(course => timeLabel(course.startTime?.trim() || race.startTime || '')));
    const feeLabel = $derived.by(() => {
        const { min, max } = arenaFeeRange({ ...race, distances: distanceList });
        if (min === 0) return max ? `무료 ~ ${max.toLocaleString('ko-KR')}원` : '무료';
        if (min == null) return '미확인';
        const low = min.toLocaleString('ko-KR');
        return max != null && max !== min ? `${low} ~ ${max.toLocaleString('ko-KR')}원` : `${low}원`;
    });
    const courseFees = $derived(distanceList.some(course => course.fee != null));
    const unknownFees = $derived(distanceList.some(course => course.fee == null && !course.feeOptions?.length));
    const commonFee = $derived(!guide && courseFees && distanceList.every(course => course.fee === distanceList[0].fee)
        && feeLabel === feeText(distanceList[0].fee));
    const courseDetails = $derived(!guide && ((courseFees && !commonFee) || distanceList.some(course => course.cutoff?.trim())));
    const showStartTable = $derived(new Set(courseStarts).size > 1
        && (courseNames.length > 1 || courseStarts.includes('') || courseDetails));
    const showCourseTable = $derived(selectable || showStartTable || courseDetails || distanceList.some(c => c.feeOptions?.length));
    const displayCourses = $derived(distanceList.map(course => {
        const row = typeof course === 'string' ? { name: course } : course;
        return { ...row, name: displayCourseName(race.sport, row.name) };
    }));
    const basicCourses = $derived([...new Set(displayCourses.map(course => {
        if (!course.name) return fmtKm(course.distanceMeter);
        const distance = courseDistanceDetail(course.name, course.distanceMeter);
        return distance ? `${course.name} (${distance})` : course.name;
    }).filter(Boolean))]);
    const extraRaceStart = $derived(race.startTime && !courseStarts.includes(timeLabel(race.startTime)) ? timeLabel(race.startTime) : '');
    const hasVenue = $derived(!underReview && !!((race.location && race.address && race.address !== race.location)
        || (race.latitude && race.longitude) || race.parking));

    // Clean links carry their source in the history entry. Bookmarks made before
    // the switch may still include a calendar query parameter.
    const calendarReturn = $derived(readCalendarReturn(page.state.calendarReturn ?? page.url.searchParams.get('calendar')));
    const listReturn = $derived(raceListReturn(page.state.raceListReturn));
    const fromMonthList = $derived(page.state.fromMonthList || underReview || !race.raceDate
        || new URLSearchParams(calendarReturn?.split('?')[1]).get('view') === 'list');
    const returnLabel = $derived.by(() => {
        if (page.state.fromRecommendations) return '추천 대회로';
        if (fromMonthList || !race.raceDate) return '월간 대회 목록으로';
        const params = new URLSearchParams(calendarReturn?.split('?')[1]);
        const [, dateMonth, dateDay] = race.raceDate.split('-');
        const month = Number(params.get('month') ?? dateMonth);
        const day = Number(params.get('day') ?? dateDay);
        return Number.isInteger(month) && Number.isInteger(day) && month >= 1 && month <= 12 && day >= 1 && day <= 31
            ? `${month}월 ${day}일 대회로`
            : '월간 캘린더로';
    });

    async function revealPacePlan(hash: string) {
        if (hash !== '#pace-plan' || !paceCourses.length) return;
        await tick();
        pacePlan?.reveal(page.state.planGoal);
    }

    afterNavigate(({ from, type, delta }) => {
        const source = from ? from.url.pathname + from.url.search : null;
        // Capture normal links from both the race list and the comparison dialog.
        // Popstate already carries the original entry, including filters and page.
        if (type === 'link' && raceListReturn(source)) {
            replaceState('', { ...page.state, raceListReturn: source! });
        } else if (calendarReturn && source === calendarReturn && (type === 'link' || (type === 'popstate' && (delta ?? 0) > 0))) {
            replaceState('', { ...page.state, calendarReturn });
        }
        void revealPacePlan(page.url.hash);
    });

    function returnToList(event: MouseEvent) {
        if (!isCalendarNavigation(event)) return;
        if (listReturn || (calendarReturn && page.state.calendarReturn === calendarReturn)) {
            event.preventDefault();
            window.history.back();
        }
    }

    function timeLabel(value: string): string {
        return value.replace(/^(\d{2}:\d{2}):00$/, '$1');
    }

    /**
     * 엔듀로허브가 생성한 대회 요약. 대회 603건 중 541건이 원본 사이트에서 긁어온
     * 정보라, 원본에 없는 콘텐츠는 사실상 이것뿐이다. 예전엔 description 이 없을
     * 때의 fallback 으로만 썼는데 description 보유가 572건이라 거의 전부 사장됐다.
     * 이제 description 과 나란히, 그 위에 싣는다.
     */
    const aiSummary = $derived(race.aiSummary?.trim() || '');

    const archived = $derived(!underReview && race.status === 'finished');
    const badgeLabel = $derived.by(() => {
        if (underReview) return reviewLabel;
        if (race.registrationReview) return '접수 확인 필요';
        if (inProgress) return '대회 진행 중';
        if (archived) return '대회 종료';
        if (showClosingDate) return registrationHint;
        return BADGE_LABELS[badgeStatus];
    });
    const registrationClosed = $derived(!underReview && !inProgress && race.status === 'registration_closed');
    const upcoming = $derived(!underReview && !race.registrationReview && !inProgress && race.status === 'upcoming');
    const validOfficialUrl = $derived(officialSite(confirmed?.url ?? null) ?? officialSite(race.officialUrl));
    const actionUrl = $derived(isCancelled || archived ? null : validOfficialUrl);
    const recapUrl = $derived(archived ? officialSite(race.recapUrl) : null);
    const sourceUrl = $derived(officialSite(race.sourceUrl));
    const reportHref = $derived(`mailto:contact@endurohub.kr?subject=${encodeURIComponent(`대회 정보 확인 요청 ${race.title}`)}&body=${encodeURIComponent(pageUrl)}`);
    const officialHost = $derived.by(() => {
        if (!validOfficialUrl) return '';
        try {
            return new URL(validOfficialUrl).hostname.replace(/^www\./, 'www.');
        } catch {
            return validOfficialUrl;
        }
    });

    const distanceNames = $derived(courseNames.slice(0, 3).join(', '));

    /**
     * meta description. 아래 템플릿은 대회 603건에서 제목·날짜·장소·종목만 바뀔 뿐
     * 문장 구조가 전부 같아서, 검색결과에서 서로 구분되지 않고 구글이 자주 다시 쓴다.
     * 자체 생성한 요약이 있으면 그쪽이 훨씬 나은 스니펫이므로 우선 쓴다.
     */
    const metaDesc = $derived.by(() => {
        if (underReview) return `${race.title} ${reviewLabel}. 참가 전 주최 측의 안내를 확인하세요.`;
        if (isCancelled) return `${race.title} — 대회가 취소되었습니다. 주최 측 공식 공지에서 취소 및 후속 안내를 확인하세요.`.substring(0, 160);
        if (guide) return clampAtWord(preview.description, 160);
        const summary = aiSummary.replace(/\s+/g, ' ').trim();
        if (summary.length >= 40) return clampAtWord(summary, 160);
        const venue = eventSchema.location?.name || eventSchema.location?.address.streetAddress;
        let desc = `${race.title} - ${race.raceDate ? formatDateFull(race.raceDate) : ''} ${venue ? `${venue}에서 ` : ''}개최되는 ${race.sportLabel} 대회입니다.`;
        if (distanceNames) desc += ` 참가 종목: ${distanceNames}.`;
        if (race.status === 'registration_open') desc += ' 지금 접수 중!';
        desc += ' 엔듀로허브에서 대회 정보를 확인하세요.';
        return desc.substring(0, 160);
    });

    /** 단어 중간에서 자르지 않는다 — 잘린 단어는 스니펫에서 그대로 노출된다. */
    function clampAtWord(text: string, limit: number): string {
        if (text.length <= limit) return text;
        const cut = text.slice(0, limit);
        const lastSpace = cut.lastIndexOf(' ');
        return `${(lastSpace > limit * 0.6 ? cut.slice(0, lastSpace) : cut).trimEnd()}…`;
    }

    const preview = $derived.by(() => {
        const card = racePreview(race);
        return guide ? { ...card, description: [card.date, guide.summary].filter(Boolean).join('. ') } : card;
    });
    const titleDetail = $derived(guide?.heading ?? [
        underReview ? reviewLabel : race.raceDate ? formatDateFull(race.raceDate) : '', race.sportLabel,
    ].filter(Boolean).join(' '));
    const ogImage = $derived(raceImageUrl(appUrl, race));

    // ── hero ──────────────────────────────────────────────
    const lastUpdated = $derived(race.updatedAt ? formatDistanceToNow(race.updatedAt) : '');

    /** Hero weather strip (race-window forecast). */
    const heroWeather = $derived.by(() => {
        const w = race.weatherForecast;
        if (!w) return null;
        const rw = w.raceWindow;
        const { condition, conditionIcon } = rw?.condition ? rw : w;
        const tempMin = rw?.tempMin ?? w.tempLow;
        const tempMax = rw?.tempMax ?? w.tempHigh;
        const rain = rw?.rainProbMax ?? w.rainProb;
        const wind = rw?.wind ?? w.wind;
        const hasTemp = tempMin != null && tempMax != null;
        if (!condition && !hasTemp && rain == null && !wind) return null;
        return { condition, conditionIcon, tempMin, tempMax, rain, wind, hasTemp };
    });

    /** km label for the courses table (trim trailing zeros): 21098 → "21.098K" */
    function fmtKm(m: number | null | undefined): string {
        if (!m || m <= 0) return '';
        const s = (m / 1000).toFixed(3).replace(/\.?0+$/, '');
        return `${s}K`;
    }

    let modalOpen = $state(false);
    let viewerImages = $state<string[]>([]);
    let viewerLabel = $state('');
    let viewerIndex = $state(0);
    let shareModalOpen = $state(false);
    let reviewModalOpen = $state(false);
    let descExpanded = $state(false);

    let favoriteOverride = $state<boolean | null>(null);
    let favoriteError = $state('');
    const isFavorited = $derived(page.data.user ? (favoriteOverride ?? race.isFavorited) : $guestFavorites.ids.includes(race.id));
    let isTogglingFavorite = $state(false);

    $effect(() => {
        race.slug;
        modalOpen = false;
        shareModalOpen = false;
        reviewModalOpen = false;
        favoriteOverride = null;
        favoriteError = '';
        isTogglingFavorite = false;
        likeOverrides = {};
        descExpanded = false;
    });

    async function toggleFavorite() {
        if (isTogglingFavorite) return;
        const id = race.id;
        favoriteError = '';
        if (!page.data.user) {
            favoriteError = updateGuestFavorites(isFavorited ? { remove: [id] } : { add: id });
            return;
        }
        const prevOverride = favoriteOverride;
        const nextValue = !isFavorited;
        favoriteOverride = nextValue;
        isTogglingFavorite = true;
        try {
            const res = await clientApiFetch<FavoriteToggleResponse>(
                `${raceCanonicalPath(race.slug)}/favorite/`,
                { method: nextValue ? 'PUT' : 'POST' },
            );
            if (!res.success || res.favorited !== nextValue) throw new Error('Favorite update failed');
            if (race.id === id) favoriteOverride = res.favorited;
        } catch {
            if (race.id === id) {
                favoriteOverride = prevOverride;
                favoriteError = '관심 대회를 변경하지 못했습니다. 새로고침 후 다시 시도해 주세요.';
            }
        } finally {
            if (race.id === id) isTogglingFavorite = false;
        }
    }

    // ── 후기 공감 ────────────────────────────────────────────────────
    // 서버가 준 값 위에 낙관적 override 를 얹고, 응답/실패로 정정한다.
    let likeOverrides = $state<Record<number, { liked: boolean; count: number }>>({});
    let likingId = $state<number | null>(null);

    function reviewLike(review: Review): { liked: boolean; count: number } {
        return likeOverrides[review.id] ?? { liked: review.hasLiked, count: review.likeCount };
    }

    async function toggleReviewLike(review: Review) {
        if (likingId !== null) return;
        const raceId = race.id;
        const prev = likeOverrides[review.id];
        const current = reviewLike(review);
        const restore = () => {
            if (race.id !== raceId) return;
            const next = { ...likeOverrides };
            if (prev === undefined) delete next[review.id];
            else next[review.id] = prev;
            likeOverrides = next;
            notify('리뷰 공감을 변경하지 못했습니다. 잠시 후 다시 시도해 주세요.', 'error');
        };

        likeOverrides = {
            ...likeOverrides,
            [review.id]: {
                liked: !current.liked,
                count: Math.max(0, current.count + (current.liked ? -1 : 1)),
            },
        };
        likingId = review.id;
        try {
            const res = await clientApiFetch<LikeToggleResponse>(
                `/races/${race.slug}/reviews/${review.id}/like/`,
                { method: 'POST' },
            );
            if (race.id !== raceId) return;
            if (res.success) {
                likeOverrides = {
                    ...likeOverrides,
                    [review.id]: { liked: res.liked, count: res.likeCount },
                };
            } else {
                restore();
            }
        } catch {
            restore();
        } finally {
            likingId = null;
        }
    }

    function openImageModal(images: string[], label: string, index: number) {
        viewerImages = images;
        viewerLabel = label;
        viewerIndex = index;
        modalOpen = true;
    }

    function followLoginLink(event: MouseEvent) {
        if (!isCalendarNavigation(event) || !(event.currentTarget instanceof HTMLAnchorElement)) return;
        event.preventDefault();
        void goto(event.currentTarget.href, { state: { raceTitle: race.title } });
    }

    function openReviewForm() {
        if (!canLog) return;
        if (!page.data.user) {
            goto(loginHref(`${page.url.pathname}#reviews`), { state: { raceTitle: race.title } });
            return;
        }
        if (!page.data.user.emailVerified) {
            goto('/auth/onboarding');
            return;
        }
        reviewModalOpen = true;
    }

    function handleOfficialClick() {
        if (!underReview && race.status === 'registration_open') {
            track('register_click', {
                race_slug: race.slug,
                race_title: race.title,
                race_sport: race.sport,
                position: window.matchMedia('(max-width: 768px)').matches ? 'mobile' : 'desktop',
            });
        }
        if (validOfficialUrl) {
            if (archived) trackRaceAction('past_official');
            trackOutboundClick(validOfficialUrl, race.title);
        }
    }

    async function copyLink(message?: string) {
        const slug = race.slug;
        if (await copyWithNotice(pageUrl, message)) {
            track('share', { method: 'copy_link', race_slug: slug });
        }
    }

    async function shareKakao() {
        const { description } = preview;
        try {
            if (typeof Kakao !== 'undefined' && Kakao.isInitialized()) {
                await Kakao.Share.sendDefault({
                    objectType: 'feed',
                    content: {
                        title: preview.title, description, imageUrl: ogImage, imageWidth: 1200, imageHeight: 630,
                        link: { webUrl: pageUrl, mobileWebUrl: pageUrl },
                    },
                });
                track('share', { method: 'kakao', race_slug: race.slug });
            } else if (navigator.share) {
                await navigator.share({ title: race.title, text: description, url: pageUrl });
                track('share', { method: 'web_share', race_slug: race.slug });
            } else {
                await copyLink('카카오 공유를 사용할 수 없어 링크를 복사했습니다.');
            }
        } catch (error) {
            if (error instanceof DOMException && error.name === 'AbortError') return;
            notify('공유하지 못했습니다. 링크를 복사해 주세요.', 'error');
        }
    }

    const eventSchema = $derived(buildRaceEventSchema(race, {
        appUrl,
        pageUrl,
        officialUrl: validOfficialUrl,
        minFee: arenaMinFee(race),
        guide,
        imageUrl: ogImage,
    }));

    const breadcrumbSchema = $derived({
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        itemListElement: [
            { '@type': 'ListItem', position: 1, name: '홈', item: appUrl },
            { '@type': 'ListItem', position: 2, name: '대회 목록', item: `${appUrl}/races` },
            { '@type': 'ListItem', position: 3, name: race.title, item: pageUrl },
        ],
    });

    let mapUnavailable = $state(false);

    function initMap(lat: number, lng: number, locationName: string) {
        kakao.maps.load(() => {
            const container = document.getElementById('detail-kakao-map');
            if (!container || !container.getClientRects().length) return;
            const position = new kakao.maps.LatLng(lat, lng);
            const map = new kakao.maps.Map(container, { center: position, level: 5 });
            const marker = new kakao.maps.Marker({ position, map });
            const label = document.createElement('span');
            label.className = 'rd-map-label';
            label.textContent = locationName;
            new kakao.maps.InfoWindow({ content: label }).open(map, marker);
        });
    }

    $effect(() => {
        const lat = race.latitude;
        const lng = race.longitude;
        const loc = race.location || race.address || race.title;
        if (!hasVenue || !lat || !lng || !kakaoJsKey) return;
        mapUnavailable = false;
        if (typeof kakao !== 'undefined' && kakao.maps) {
            initMap(lat, lng, loc);
            return;
        }
        const existing = document.querySelector<HTMLScriptElement>('script[src*="dapi.kakao.com"]');
        const script = existing ?? document.createElement('script');
        const hideMap = () => {
            mapUnavailable = true;
            if (!existing) script.remove();
        };
        const loadMap = () => {
            if (typeof kakao !== 'undefined' && kakao.maps) initMap(lat, lng, loc);
            else hideMap();
        };
        script.addEventListener('load', loadMap);
        script.addEventListener('error', hideMap);
        if (!existing) {
            script.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${encodeURIComponent(kakaoJsKey)}&autoload=false`;
            document.head.appendChild(script);
        }
        return () => {
            script.removeEventListener('load', loadMap);
            script.removeEventListener('error', hideMap);
        };
    });

    const timelineItems = $derived(raceTimeline(race, data.timelineEvents ?? []));

    const scheduleDate = $derived.by(() => {
        const years = new Set<string>();
        for (const { date, phase } of timelineItems) {
            years.add(date.slice(0, 4));
            if (phase?.end) years.add(phase.end.slice(0, 4));
        }
        return years.size > 1 ? formatDate : formatDateShort;
    });

    const difficultyLabel: Record<string, string> = {
        easy: '쉬움',
        normal: '보통',
        hard: '어려움',
    };

    // ── 개요 info table (folds in organizer + course meta) ─
    const overviewRows = $derived.by<{ k: string; v: string; href?: string }[]>(() => {
        const rows: { k: string; v: string; href?: string }[] = [];
        if (validOfficialUrl && !archived) rows.push({ k: '공식 사이트', v: officialHost, href: validOfficialUrl });
        const surfaceLabel = race.sport === 'trail_running' ? '지형' : '노면';
        if (race.courseSurface) rows.push({ k: surfaceLabel, v: race.courseSurface });
        if (race.courseDifficulty) rows.push({ k: '코스 난이도', v: race.courseDifficulty });
        if (race.aidStations)
            rows.push({ k: race.sport === 'trail_running' ? '보급소' : '급수대', v: race.aidStations });
        if (race.timingMethod) rows.push({ k: '기록 측정', v: race.timingMethod });
        return rows;
    });

    const descBody = $derived(race.description?.trim() || '');
    const trailDays = $derived(showTrailDateGuide(race) && !selectable && !showStartTable);
    const descNeedsClamp = $derived(!trailDays && descBody.length > 140);
    const showVenueHint = $derived(!underReview && !isCancelled && !archived && !hasVenue && !race.address && !race.courseImageSrcs?.length);
    const hasOverview = $derived(underReview || isCancelled || guide || race.periodRace || showCourseTable || showVenueHint
        || race.registrationStart || race.registrationEnd || race.minimumCondition || race.organizer
        || overviewRows.length || data.intro || aiSummary || descBody || heroWeather);

    // ── 시즌 기록 ─────────────────────────────────────────
    let recCourse = $state<string | null>(null);
    let recSort = $state<'기록순' | '최신순'>('기록순');
    const recSortOpts: Array<'기록순' | '최신순'> = ['기록순', '최신순'];
    $effect(() => {
        race.slug;
        recCourse = null;
        recSort = '기록순';
    });

    const recCourseOpts = $derived([...new Set([
        ...(race.distances ?? []).map((distance) => distance.name),
        ...seasonRecords.map((record) => record.courseLabel),
    ].filter(Boolean))]);

    const recRows = $derived.by<SeasonRecord[]>(() => {
        const rows =
            recCourse === null
                ? [...seasonRecords]
                : seasonRecords.filter((r) => r.courseLabel === recCourse);
        rows.sort(
            recSort === '기록순'
                ? (a, b) => a.durationSeconds - b.durationSeconds
                : (a, b) => (b.date ?? '').localeCompare(a.date ?? ''),
        );
        return rows;
    });
    const recMine = $derived(recRows.filter((r) => r.me).sort(
        (a, b) => Number(!!a.isMergeHistory) - Number(!!b.isMergeHistory),
    ));
    const recOthers = $derived(recRows.filter((r) => !r.me));
    const recDisplay = $derived([...recMine, ...recOthers]);
    const displayedCourses = $derived(new Set(recDisplay.map((record) => record.courseLabel)));
    const showRecordCourse = $derived(recCourse === null && displayedCourses.size > 1);
    const singleRecordCourse = $derived(recCourse === null && displayedCourses.size === 1 ? recDisplay[0]?.courseLabel : null);
    const canLog = $derived(finishAllowed(race, today));
    const seasonHref = $derived(race.raceDate
        ? `/timeline?year=${race.raceDate.slice(0, 4)}#season-${encodeURIComponent(race.slug)}`
        : '/timeline');
    const hasMyRecord = $derived(seasonRecords.some((record) => record.me));
    const emptyCommunity = $derived(!reviews.length && !reviewStats.count && !seasonRecords.length);
    const hasCourseFilter = $derived(seasonRecords.length > 0 && recCourseOpts.length > 1);
    const hasRecordControls = $derived(hasCourseFilter || seasonRecords.length > 1);

    const options = $derived.by(() => {
        const ids = new Set([race.id]);
        const available = (r: Race) => r?.slug && r.slug !== race.slug && r.title && !ids.has(r.id)
            && !r.scheduleUnderReview && r.sport === race.sport && r.raceDate && r.raceDate >= today;
        const next = data.nextEdition;
        // The API matches the series. Avoid linking stale or contradictory previews.
        const edition = !race.scheduleUnderReview && next && available(next)
            && (!next.registrationStart || !next.registrationEnd || next.registrationStart <= next.registrationEnd)
            && next.raceDate! > (race.raceEndDate || race.raceDate || '')
            && ['registration_open', 'upcoming', 'registration_closed'].includes(next.status) ? next : null;
        if (edition) ids.add(edition.id);
        const nearby: Race[] = [];
        if (!underReview && ['registration_closed', 'finished', 'cancelled'].includes((edition || race).status)) {
            for (const other of data.nearbyRaces ?? []) {
                if (available(other) && other.status === 'registration_open'
                    && (!other.registrationEnd || other.registrationEnd >= today)
                    && (!other.registrationStart || other.registrationStart <= today)) {
                    nearby.push(other);
                    ids.add(other.id);
                    if (nearby.length === 3) break;
                }
            }
        }
        return { edition, nearby, ids };
    });

    // ── related races (flattened, deduped) ───────────────
    const relatedFlat = $derived.by<Race[]>(() => {
        const seen = new Set(options.ids);
        const out: Race[] = [];
        for (const s of data.relatedRaces ?? []) {
            for (const r of s.races) {
                if (!seen.has(r.id) && !r.scheduleUnderReview && r.id !== race.id && r.sport === race.sport &&
                    (r.status === 'upcoming' || r.status === 'registration_open')) {
                    seen.add(r.id);
                    out.push(r);
                }
            }
        }
        return out.slice(0, 6);
    });
    const hasAlternatives = $derived(options.nearby.length > 0 || relatedFlat.length > 0);
    const editionStatus = $derived(!archived || data.canonicalSlug ? 'paused' : options.edition ? 'announced' : 'waiting');

</script>

<svelte:window onhashchange={() => revealPacePlan(window.location.hash)} />

<svelte:head>
    <title>{race.title} | {titleDetail} - 엔듀로허브</title>
    <meta name="description" content={metaDesc} />
    {#if data.googleNoindex}
        <!-- Google only. Naver, Bing and visitors keep this page. -->
        <meta name="googlebot" content="noindex" />
    {/if}
    {#if !underReview && !data.canonicalSlug && eventSchema.location && race.raceDate && (!race.raceEndDate || race.raceEndDate >= race.raceDate)}
        {@html `<script type="application/ld+json">${serializeJsonLd(eventSchema)}</script>`}
    {/if}
    {@html `<script type="application/ld+json">${serializeJsonLd(breadcrumbSchema)}</script>`}
</svelte:head>
<ShareMeta title={preview.title} description={preview.description} image={ogImage} imageAlt={preview.alt} />

{#snippet timelineDate(date: string, boundary?: '시작' | '마감')}
    {@const day = date.slice(0, 10)}
    <span class="rd-tl__date">
        <time datetime={date}>{scheduleDate(day)} ({formatDateDay(day)})</time>
        {#if boundary}<span class="rd-tl__boundary">{boundary}</span>{/if}
    </span>
{/snippet}

{#snippet sechead(title: string, aux?: string)}
    <header class="rd-sh">
        <h2 class="rd-sh__t">{title}</h2>
        {#if aux}<span class="rd-sh__aux">{aux}</span>{/if}
    </header>
{/snippet}

{#snippet heart(filled: boolean, size: number)}
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill={filled ? 'currentColor' : 'none'} stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 1 0-7.78 7.78L12 21.23l8.84-8.84a5.5 5.5 0 0 0 0-7.78Z" />
    </svg>
{/snippet}

{#snippet alternativesLink()}
    <a class="rd-next-races" href="#related">
        {options.nearby.length || relatedFlat.some(r => r.status === 'registration_open') ? '접수 중인 ' : ''}비슷한 대회 보기
    </a>
{/snippet}

{#snippet favoriteButton()}
    <button type="button" class="eh-btn eh-btn--secondary eh-btn--sm rd-favorite"
        aria-pressed={!!isFavorited} aria-busy={isTogglingFavorite} disabled={isTogglingFavorite}
        aria-describedby={!page.data.user && !isFavorited ? 'guest-save-hint' : undefined}
        onclick={toggleFavorite}>
        {@render heart(!!isFavorited, 16)}
        <span>{isFavorited ? '관심 저장됨' : '관심 저장'}</span>
    </button>
{/snippet}

<div id="race-info">
    <div class="v-container rd-grid" class:rd-grid--simple={!hasVenue && (!timelineItems.length || underReview)}
        class:rd-grid--fees={showCourseTable && !guide && !underReview && !isCancelled}>
        <section id="race-top" class="rd-hero" data-ssr-race={publicDocument}>
            <div class="rd-hero__top">
                {#if listReturn}
                    <a class="rd-back" href={listReturn} onclick={returnToList}>‹ {raceListLabel(listReturn)}</a>
                {:else if calendarReturn}
                    <a class="rd-back" href={calendarReturn + (page.state.fromRecommendations ? '#recommendations' : fromMonthList ? '#calendar-list' : '#calendar-day')} onclick={returnToList}>‹ {returnLabel}</a>
                {:else}
                    <a class="rd-back" href="/races">‹ 대회 검색</a>
                {/if}
                <div class="rd-utilities">
                    {@render favoriteButton()}
                    <button type="button" class="eh-btn eh-btn--secondary eh-btn--sm rd-share" aria-haspopup="dialog" onclick={() => (shareModalOpen = true)}>공유하기</button>
                </div>
            </div>

            {#if data.canonicalSlug}
                <a class="rd-back" href={data.canonicalRacePath}>이 대회의 대표 페이지에서 상세 정보 보기 →</a>
            {/if}
            <div class="rd-profile">
                {#if race.imageSrcThumb || race.imageSrc}
                    <img src={race.imageSrcThumb || race.imageSrc} alt="" width="56" height="56" />
                {/if}
                <div class="rd-profile__text">
                    <div class="rd-title-row">
                        <h1 class="eh-h1 rd-hero__title">{race.title}</h1>
                        <Badge status={underReview ? 'closing' : inProgress ? 'live' : badgeStatus}>{badgeLabel}</Badge>
                    </div>
                    <div class="rd-hero__meta">
                        <a href={sportLandingPath(race.sport)}>{race.sportLabel}</a>
                        {#if race.region && !underReview}<span>{race.region}</span>{/if}
                        {#if registrationHint && !showClosingDate && !race.registrationReview}<strong class="rd-deadline">{registrationHint}</strong>{/if}
                        {#if race.raceDate && !data.canonicalSlug && (!underReview || confirmed?.date)}
                            <a class="rd-back" href={`/races/year/${race.raceDate.slice(0, 4)}`}>{race.raceDate.slice(0, 4)}년 전체 일정</a>
                        {/if}
                    </div>
                </div>
            </div>

            {#if race.raceDate && underReview && confirmed?.date}
                <div class="rd-race-date">
                    <span>{isCancelled ? '기존 대회일' : '대회일'}</span>
                    <time class="eh-data" datetime={race.raceDate}>{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})</time>
                </div>
            {/if}

            {#if !underReview}
                <dl class="rd-facts rd-summary">
                    {#if race.raceDate}
                        <div>
                            <dt>{isCancelled ? '기존 대회일' : '대회일'}</dt>
                            <dd>
                                <time class="eh-data" datetime={race.raceDate}>{formatDate(race.raceDate)} ({formatDateDay(race.raceDate)})</time>
                                {#if multiDay && race.raceEndDate}
                                    <span> ~ <time class="eh-data" datetime={race.raceEndDate}>{formatDate(race.raceEndDate)} ({formatDateDay(race.raceEndDate)})</time></span>
                                {/if}
                            </dd>
                        </div>
                    {/if}
                    {#if race.periodRace}
                        {@const event = race.periodRace}
                        <div><dt>팀 구성</dt><dd>팀당 {event.teamSize}명</dd></div>
                        <div><dt>피날레</dt><dd><time datetime={event.finale.day}>{formatDate(event.finale.day)} {event.finale.time}</time></dd></div>
                    {:else if selectable}
                        <div><dt>참가일</dt><dd><a class="rd-back" href="#courses">날짜와 출발 그룹 보기</a></dd></div>
                    {:else if trailDays}
                        <div id="start-time">
                            <dt>코스별 출발일</dt>
                            <dd>
                                {#if descBody || data.intro}
                                    <a class="rd-back" href="#description">대회 안내에서 확인</a>
                                {:else if actionUrl}
                                    <a class="rd-back" href={actionUrl} target="_blank" rel="noopener noreferrer">공식 사이트에서 확인 ↗</a>
                                {:else}
                                    주최 측에 확인해 주세요
                                {/if}
                            </dd>
                        </div>
                    {:else if !showStartTable && starts.length}
                        <div id="start-time"><dt>출발 시간</dt><dd>{starts.join(', ')}</dd></div>
                    {:else if showStartTable}
                        <div><dt>출발 시간</dt><dd><a class="rd-back" href="#start-time">종목별 출발 시간 보기</a></dd></div>
                    {/if}
                    {#if race.location || race.address}
                        <div><dt>대회장</dt><dd>{race.location || race.address}</dd></div>
                    {/if}
                    {#if basicCourses.length}
                        <div id={guide || showCourseTable ? undefined : 'courses'} class="rd-summary__courses"><dt>종목</dt><dd>{basicCourses.join(' · ')}</dd></div>
                    {/if}
                    {#if !isCancelled}
                        <div><dt>참가비</dt><dd>
                            {#if race.periodRace}
                                <a class="rd-back" href="#team-recruitment">모집별 1인 참가비 보기</a>
                            {:else if guide}
                                <a class="rd-back" href="#courses">참가 유형별 비용 보기</a>
                            {:else if courseFees && !commonFee}
                                {feeLabel}
                                {#if unknownFees}<span class="rd-fee-note">일부 종목 미확인</span>{/if}
                                <a class="rd-back" href="#courses">종목별 참가비 보기</a>
                            {:else}
                                {commonFee && distanceList.length > 1 ? '전 코스 ' : ''}{feeLabel}
                            {/if}
                        </dd></div>
                    {/if}
                </dl>
            {/if}

            {#if isCancelled}
                <div class="rd-notice rd-notice--cancelled" role="note" aria-label="대회 취소 안내">
                    <strong>대회가 취소되었습니다.</strong>
                    {#if race.titleFromSlug}<p>기존 주소에서 가져온 이름입니다. 정확한 대회명은 확인이 필요합니다.</p>{/if}
                    {#if validOfficialUrl}
                        <p>환불 방법과 변경 사항은 주최 측에서 확인해 주세요.</p>
                        <a href={validOfficialUrl} target="_blank" rel="noopener" onclick={handleOfficialClick}>주최 측 홈페이지 ↗</a>
                    {:else}
                        <p>확인된 환불 공지가 없습니다. 접수 확인 메일이나 문자에 안내된 주최 측에 문의해 주세요.</p>
                        {#if sourceUrl}<a href={sourceUrl} target="_blank" rel="noopener noreferrer">대회 정보 출처 보기 ↗</a>{/if}
                    {/if}
                </div>
            {:else if underReview}
                <div class="rd-notice rd-notice--review" role="note" aria-label="대회 정보 확인 필요">
                    {#if confirmed}
                        <strong>{confirmed.registrationEnd ? '접수 가능 여부와 출발 시간은 주최 측에 확인해 주세요.' : '접수 일정과 출발 시간은 주최 측에 확인해 주세요.'}</strong>
                        {#if !confirmed.courses?.length}<p>코스와 참가비를 확인하고 있습니다.</p>{/if}
                    {:else}
                        <strong>대회명과 일정, 장소를 확인하고 있습니다.</strong>
                        <p>참가를 결정하기 전에 주최 측에서 대회명, 일정과 집결지를 확인해 주세요.</p>
                        {#if sourceUrl}<a href={sourceUrl} target="_blank" rel="noopener noreferrer">대회 정보 출처 보기 ↗</a>{/if}
                    {/if}
                </div>
            {/if}
            {#if archived && canLog}
                <div class="rd-actions rd-review-action">
                    {#if hasReviewed}
                        <Button variant="signal" href={seasonHref}>내 시즌 기록 보기</Button>
                    {:else}
                        <Button variant="signal" onclick={openReviewForm}>리뷰와 기록 남기기</Button>
                        {#if !page.data.user}<span class="rd-login-hint">로그인 후 작성할 수 있습니다.</span>{/if}
                    {/if}
                </div>
            {/if}
            {#if data.editionAlertSubscribed || (editionStatus === 'waiting' && data.editionAlertAvailable)}
                {#key race.id}
                    <RaceEditionAlert slug={race.slug} subscribed={!!data.editionAlertSubscribed} onlogin={followLoginLink}
                        {editionStatus} />
                {/key}
            {:else if editionStatus === 'waiting'}
                <p class="rd-no-edition">다음 회차 일정은 아직 확인되지 않았습니다.</p>
            {/if}
            {#if archived && (validOfficialUrl || recapUrl || seasonRecords.length || hasAlternatives || editionStatus === 'waiting')}
                <nav class="rd-archive" aria-label="대회 관련 링크">
                    {#if validOfficialUrl}
                        <a href={validOfficialUrl} target="_blank" rel="noopener" onclick={handleOfficialClick}>주최 측 홈페이지 ↗</a>
                    {/if}
                    {#if recapUrl && recapUrl !== validOfficialUrl}
                        <a href={recapUrl} target="_blank" rel="noopener noreferrer"
                            onclick={() => trackRaceAction('past_recap')}>대회 후기 ↗</a>
                    {/if}
                    {#if seasonRecords.length}<a href="#records">회원 완주 기록</a>{/if}
                    {#if hasAlternatives}
                        {@render alternativesLink()}
                    {:else if editionStatus === 'waiting'}
                        <a href={sportLandingPath(race.sport)}>{race.sportLabel} 대회 일정 보기</a>
                    {/if}
                </nav>
            {:else if isCancelled && hasAlternatives}
                {@render alternativesLink()}
            {/if}
            {#if options.edition}
                {#key race.id}
                    <RaceOptions edition={options.edition} />
                {/key}
            {/if}

            {#if upcoming}
                <div class="rd-actions" id="registration-alert">
                    {#if !page.data.user}
                        <Button variant="signal" href={loginHref(`${page.url.pathname}#registration-alert`)} onclick={followLoginLink}>접수 알림 받기</Button>
                    {:else}
                        <details open={page.url.hash === '#registration-alert'}>
                            <summary class="eh-btn eh-btn--md eh-btn--signal">접수 알림 받기</summary>
                            <div class="rd-reminder">
                                <p>관심 대회의 접수 시작 알림은 접수 전날 오전 9시에 이메일로 보내요.</p>
                                {#if !isFavorited}
                                    <Button variant="secondary" disabled={isTogglingFavorite} onclick={toggleFavorite}>관심 대회로 저장</Button>
                                {:else}
                                    <p>관심 대회로 저장했습니다.</p>
                                {/if}
                                {#if !page.data.user.emailVerified || !page.data.user.email}
                                    <a href="/auth/onboarding" class="rd-back">이메일 인증하기</a>
                                {:else}
                                    <p>
                                        {#if page.data.user.emailUpdatesOptIn && page.data.user.emailRegistrationOpen}
                                            접수 시작 알림이 켜져 있습니다.
                                        {:else if page.data.user.emailRegistrationOpen}
                                            이메일 설정에서 전체 이메일 수신을 켜세요.
                                        {:else}
                                            이메일 설정에서 {page.data.user.emailUpdatesOptIn ? '' : '전체 이메일 수신과 '}접수 시작 알림을 켜세요.
                                        {/if}
                                    </p>
                                    <a href="/mypage#email-settings" class="rd-back">이메일 알림 설정</a>
                                {/if}
                            </div>
                        </details>
                    {/if}
                    {#if actionUrl}
                        <a class="eh-btn eh-btn--md eh-btn--secondary" href={actionUrl} target="_blank" rel="noopener" onclick={handleOfficialClick}>공식 홈페이지 ↗</a>
                    {/if}
                </div>
            {:else if registrationClosed}
                <div class="rd-actions">
                    <Button variant="signal" href={hasAlternatives ? '#related' : sportLandingPath(race.sport)}>비슷한 대회 찾기</Button>
                    {#if actionUrl}
                        <a class="eh-btn eh-btn--md eh-btn--secondary" href={actionUrl} target="_blank" rel="noopener" onclick={handleOfficialClick}>공식 홈페이지 ↗</a>
                    {/if}
                </div>
            {:else if actionUrl}
                <div class="rd-actions">
                    <Button variant="signal" fullWidth href={actionUrl} target="_blank" rel="noopener"
                        onclick={handleOfficialClick}>
                        {underReview || race.registrationReview ? '주최 측 안내 확인 ↗' : race.status === 'registration_open'
                            ? feeLabel === '미확인' ? '참가비 확인 및 접수 ↗' : '참가 신청하기 ↗'
                            : '대회 홈페이지 ↗'}
                    </Button>
                </div>
            {/if}
            {#if !page.data.user && !isFavorited}
                <span id="guest-save-hint" class="sr-only">로그인 없이 이 브라우저에 저장할 수 있습니다.</span>
            {/if}
            {#if favoriteError}
                <div class="save-note" role="alert">
                    <span class="save-error">{favoriteError}</span>
                    <a href="/mypage/favorites">관심 대회 보기</a>
                </div>
            {/if}
        </section>

        <section id="overview" class="rd-basics" class:rd-sec={underReview} hidden={!hasOverview}>
            {#if underReview}
                {@render sechead('대회 기본정보')}
                {#if !confirmed}
                    <p class="rd-prose">일정과 대회장 정보가 확인될 때까지 출발 시간과 지도는 표시하지 않습니다.</p>
                {/if}
                {#if confirmed?.courses?.length}
                    <section id="courses" class="rd-starts" aria-label="종목별 정보">
                        <RaceCourses courses={confirmed.courses} showStart={false} />
                    </section>
                {/if}
                <dl class="rd-facts">
                    {#if confirmed?.location && race.location}<div><dt>대회장</dt><dd>{race.location}</dd></div>{/if}
                    {#if confirmed?.registrationEnd && !race.registrationReview}
                        <div><dt>접수 마감</dt><dd>
                            <time datetime={confirmed.registrationEnd}>{formatDate(confirmed.registrationEnd)}</time>
                            {confirmed.registrationEndTime ?? ''}
                            {#if confirmationUrl}<a class="rd-back" href={confirmationUrl} target="_blank" rel="noopener noreferrer">접수 공지 ↗</a>{/if}
                        </dd></div>
                    {/if}
                    <div><dt>접수 상태</dt><dd>확인 필요</dd></div>
                </dl>
            {:else}
                <h2 class="sr-only">대회 기본정보</h2>
                {#if showCourseTable}
                    <div class="rd-sec">
                        {@render sechead('종목 및 참가비', `${displayCourses.length}개 코스`)}
                        <section id={guide ? undefined : 'courses'} class="rd-starts" aria-label="종목별 정보">
                            <div id={showStartTable ? 'start-time' : undefined}>
                                <RaceCourses courses={displayCourses} startTime={race.startTime} showStart={showStartTable} showFee={!commonFee || isCancelled} />
                            </div>
                        </section>
                    </div>
                {/if}
                <div class="rd-sec">
                    {@render sechead('대회 안내')}
                {#if race.periodRace && !isCancelled}
                    {@const event = race.periodRace}
                    <section class="rd-starts" id="team-recruitment" aria-label="팀 모집과 기록 인증">
                        <h3>팀 모집</h3>
                        <dl class="rd-facts">
                            {#each event.phases as phase}
                                <div>
                                    <dt>{phase.name}</dt>
                                    <dd>
                                        <time datetime={phase.start}>{formatDate(phase.start)}</time> ~
                                        <time datetime={phase.end}>{formatDate(phase.end)}</time>
                                        <br />1인 {feeText(phase.perPerson)}
                                    </dd>
                                </div>
                            {/each}
                            <div><dt>명단 마감</dt><dd><time datetime={event.rosterDeadline}>{formatDate(event.rosterDeadline)}</time></dd></div>
                            <div><dt>기록 인증</dt><dd>{event.verification}</dd></div>
                        </dl>
                    </section>
                {/if}
                {#each race.organizerNotices ?? [] as notice}
                    <p class="rd-prose">{notice}</p>
                {/each}
                {#if guide}<p class="rd-prose rd-guide-summary">{guide.summary}</p>{/if}
                <dl class="rd-facts rd-info-grid">
                    {#if race.startTimeReview}<div><dt>출발 시간</dt><dd>확인 필요</dd></div>{/if}
                    {#if race.gatheringTime || race.gatheringTimeReview}
                        <div><dt>집결 시간</dt><dd>{race.gatheringTime ? timeLabel(race.gatheringTime) : '미확인'}</dd></div>
                    {/if}
                    {#if race.registrationReview}<div><dt>접수 마감</dt><dd>확인 필요</dd></div>{/if}
                    {#if showStartTable && extraRaceStart}
                        <div><dt>대회 출발</dt><dd>{extraRaceStart}</dd></div>
                    {/if}
                    {#if !isCancelled}
                        {#if race.registrationStart || race.registrationEnd}
                            {@const start = race.registrationStart?.slice(0, 10)}
                            {@const end = race.registrationEnd?.slice(0, 10)}
                            <div>
                                <dt>{start && end ? '접수 기간' : start ? '접수 시작일' : '접수 마감일'}</dt>
                                <dd>
                                    {#if start}<time datetime={race.registrationStart}>{formatDate(start)} ({formatDateDay(start)})</time>{/if}
                                    {#if start && end} ~ {/if}
                                    {#if end}<time datetime={race.registrationEnd}>{formatDate(end)} ({formatDateDay(end)})</time>{#if guide?.cutoff} {timeLabel(guide.cutoff)}{:else if race.registrationEndTime} {timeLabel(race.registrationEndTime)}{/if}{/if}
                                </dd>
                            </div>
                        {/if}
                        {#if race.minimumCondition}<div><dt>참가 조건</dt><dd>{race.minimumCondition}</dd></div>{/if}
                    {:else}
                        <div><dt>접수 상태</dt><dd>대회 취소</dd></div>
                    {/if}
                    {#if race.organizer}<div><dt>주최</dt><dd>{race.organizer}</dd></div>{/if}
                    {#if guide?.operator}<div><dt>주관</dt><dd>{guide.operator}</dd></div>{/if}
                    {#each overviewRows as row (row.k)}
                        <div>
                            <dt>{row.k}</dt>
                            <dd>
                                {#if row.href}
                                    <a class="rd-meta-link" href={row.href} target="_blank" rel="noopener"
                                        onclick={() => trackOutboundClick(row.href as string, race.title)}>
                                        {row.v} <span class="rd-meta-link__arrow">↗</span>
                                    </a>
                                {:else}
                                    {row.v}
                                {/if}
                            </dd>
                        </div>
                    {/each}
                </dl>
                {#if data.intro || aiSummary || descBody}
                    <div id="description" tabindex="-1">
                        {#if data.intro}
                            <div class="rd-intro">
                                <h3>대회 소개</h3>
                                <p class="rd-prose">{data.intro.text}</p>
                                <div class="rd-intro-sources">
                                    {#each data.intro.sources as url, i}
                                        <a class="rd-back" href={url} target="_blank" rel="noopener noreferrer">
                                            주최 측 자료{data.intro.sources.length > 1 ? ` ${i + 1}` : ''} ↗
                                        </a>
                                    {/each}
                                </div>
                            </div>
                        {/if}
                        {#if aiSummary}
                            <div class="rd-ov-sum">
                                <p class="rd-prose rd-ov-sum__body">{aiSummary}</p>
                            </div>
                        {/if}
                        {#if descBody}
                            {#if archived || aiSummary || data.intro}
                                <div class="rd-ov-srclabel">{archived ? '당시 주최 측 안내' : '주최 측 원문'}</div>
                            {/if}
                            <div
                                class="rd-prose rd-ov-desc"
                                class:rd-ov-desc--clamp={descNeedsClamp && !descExpanded}
                            >
                                {descBody}
                            </div>
                            {#if descNeedsClamp}
                                <button class="rd-more" onclick={() => (descExpanded = !descExpanded)}>
                                    {descExpanded ? '접기' : '더보기'}
                                </button>
                            {/if}
                        {/if}
                    </div>
                {/if}
                </div>
            {/if}
            {#if showVenueHint}
                <p class="rd-venue-hint">상세 주소가 등록되지 않았습니다.
                    {#if validOfficialUrl}<a href={validOfficialUrl} target="_blank" rel="noopener">주최 측에서 집결지 확인 ↗</a>{/if}
                </p>
            {/if}
            {#if heroWeather && !underReview && !isCancelled}
                <div class="rd-hero__wx" role="group" aria-label="대회 시간대 날씨">
                    <strong aria-hidden="true">대회 시간대 날씨</strong>
                    {#if heroWeather.condition}
                        <span class="rd-wx-condition" class:has-icon={heroWeather.conditionIcon} title={heroWeather.condition}>
                            {#if heroWeather.conditionIcon}<span class="rd-wx-icon" aria-hidden="true">{heroWeather.conditionIcon}</span>{/if}
                            <span>{heroWeather.condition}</span>
                        </span>
                    {/if}
                    {#if heroWeather.hasTemp}<span class="eh-data">{heroWeather.tempMin}°~{heroWeather.tempMax}°</span>{/if}
                    {#if heroWeather.rain != null}<span class="eh-data">강수 {heroWeather.rain}%</span>{/if}
                    {#if heroWeather.wind}<span class="eh-data">{heroWeather.wind}</span>{/if}
                </div>
            {/if}
        </section>

        <aside class="rd-rail">
            {#if hasVenue}
                <section id="location" class="rd-sec rd-venue" aria-label="대회장">
                    <div class="rd-venue__head">
                        <h2 class="rd-sh__t">대회장 위치</h2>
                        {#if race.latitude && race.longitude}
                            <a class="rd-map-link" href={`https://map.kakao.com/link/map/${encodeURIComponent(race.location || race.address || race.title)},${race.latitude},${race.longitude}`} target="_blank" rel="noopener">지도에서 보기 ↗</a>
                        {/if}
                    </div>
                    {#if race.location && race.address && race.address !== race.location}<p>{race.address}</p>{/if}
                    {#if race.parking}<p>주차 {race.parking}</p>{/if}
                    {#if race.latitude && race.longitude && kakaoJsKey}
                        <div id="detail-kakao-map" class="rd-map-frame" hidden={mapUnavailable}></div>
                    {/if}
                </section>
            {/if}
            <!-- 타임라인 -->
            {#if timelineItems.length > 0 && !underReview}
                <section id="timeline" class="rd-sec">
                    {@render sechead('타임라인', isCancelled ? '취소 전 일정' : `${timelineItems.length}개 일정`)}
                    <ol class="rd-tl">
                        {#each timelineItems as t, i (i)}
                            {@const hint = isCancelled || archived ? '' : t.hint}
                            <li class="rd-tl__item" aria-current={hint ? 'step' : undefined}
                                class:rd-tl__item--done={t.done} class:rd-tl__item--bold={t.bold}>
                                <div class="rd-tl__dates">
                                    {#if t.phase}
                                        {#if t.phase.start}{@render timelineDate(t.phase.start, '시작')}{/if}
                                        {#if t.phase.end}{@render timelineDate(t.phase.end, '마감')}{/if}
                                    {:else}
                                        {@render timelineDate(t.date)}
                                        {#if t.at}<time datetime={`${t.date}T${t.at}+09:00`}>{t.at} (한국 시간)</time>{/if}
                                    {/if}
                                </div>
                                <div class="rd-tl__event">
                                    <span class="rd-tl__label">
                                        {t.label}
                                        {#if t.detail}<small>{t.detail}</small>{/if}
                                        {#if t.source}
                                            <a href={t.source} target="_blank" rel="noopener noreferrer" aria-label={`${t.label} 공식 안내 열기`}>공식 안내 ↗</a>
                                        {/if}
                                    </span>
                                    {#if hint}<span class="rd-tl__hint">{hint}</span>{/if}
                                </div>
                            </li>
                        {/each}
                    </ol>
                </section>
            {/if}
            <div class="rd-railnote">
                {#if lastUpdated}<span class="rd-hero__updated">마지막 업데이트 {lastUpdated}</span>{/if}
                {#if isFavorited && !isTogglingFavorite}
                    <a class="rd-railnote__link" href="/mypage/favorites">관심 대회 보기</a>
                {/if}
                {#if race.organizerContact}<p>문의 {race.organizerContact}</p>{/if}
                <a href={reportHref} class="rd-railnote__link">대회 정보 오류 제보</a>
            </div>

            {#if isAdmin}
                <a class="rd-admin-link" href="/admin/races/{race.slug}">관리자 페이지에서 수정 →</a>
            {/if}
        </aside>

        <div class="rd-main">

            {#if distanceList.length > 0 && !underReview}
                {#if guide}
                    <section id="courses" class="rd-sec">
                        {@render sechead(guide.heading)}
                        <RaceEntryGuide {guide} />
                    </section>
                {/if}
                {#key race.id}
                    <RacePacePlan bind:this={pacePlan} {race} courses={distanceList} options={paceCourses} />
                {/key}
            {/if}

            <!-- 코스 지도 -->
            {#if (!underReview || confirmed?.courses?.length) && race.courseImageSrcs?.length}
                <section id="course-map" class="rd-sec">
                    {@render sechead(
                        '코스 지도',
                        race.courseImageSrcs.length > 1 ? race.courseImageSrcs.length + '장' : undefined,
                    )}
                    <div class="rd-map-images" class:rd-map-images--multi={race.courseImageSrcs.length > 1}>
                        {#each race.courseImageSrcs as src, idx}
                            <button
                                class="rd-map-btn" aria-haspopup="dialog"
                                onclick={() => openImageModal(race.courseImageSrcs ?? [], `${race.title} 코스`, idx)}
                            >
                                <img src={src} alt={`${race.title} 코스 ${idx + 1}`} loading="lazy" />
                            </button>
                        {/each}
                    </div>
                </section>
            {/if}

            <!-- 구성품 -->
            {#if (race.giveaways && race.giveaways.length > 0) || (race.giveawayImageSrcs && race.giveawayImageSrcs.length > 0)}
                <section id="includes" class="rd-sec">
                    {@render sechead(
                        '구성품',
                        race.giveaways?.length ? race.giveaways.length + '개' : undefined,
                    )}
                    {#if race.giveaways && race.giveaways.length > 0}
                        <ul class="rd-incl-list">
                            {#each race.giveaways as inc, i (i)}
                                <li><span aria-hidden="true">✓</span>{inc}</li>
                            {/each}
                        </ul>
                    {/if}
                    {#if race.giveawayImageSrcs && race.giveawayImageSrcs.length > 0}
                        <div class="rd-map-images rd-map-images--mt" class:rd-map-images--multi={race.giveawayImageSrcs.length > 1}>
                            {#each race.giveawayImageSrcs as src, idx}
                                <button
                                    class="rd-map-btn" aria-haspopup="dialog"
                                    onclick={() => openImageModal(race.giveawayImageSrcs ?? [], `${race.title} 사은품`, idx)}
                                >
                                    <img src={src} alt={`${race.title} 사은품 ${idx + 1}`} loading="lazy" />
                                </button>
                            {/each}
                        </div>
                    {/if}
                </section>
            {/if}

        </div>
    </div>

    <div class="v-container rd-community">
        {#if emptyCommunity}
            <section id="reviews" class="rd-sec rd-invitation" aria-labelledby="records">
                <div>
                    <h2 id="records" class="eh-h2">참가자 리뷰 및 완주 기록</h2>
                    {#if guide?.untimed}
                        <p>공식 기록을 측정하지 않은 행사입니다. 참가자가 직접 남긴 기록만 표시됩니다.</p>
                    {/if}
                    {#if canLog && !hasReviewed}
                        <p>참가하셨나요? 첫 리뷰와 완주 기록을 남겨 주세요.</p>
                        {#if !page.data.user}<p>로그인 후 작성할 수 있습니다.</p>{/if}
                    {:else if !canLog && !isCancelled && !underReview}
                        <p>대회 마지막 날부터 리뷰와 완주 기록을 남길 수 있습니다.</p>
                    {:else}
                        <p>아직 공개된 리뷰나 완주 기록이 없습니다.</p>
                    {/if}
                </div>
                {#if hasReviewed}
                    <Button variant="secondary" href={seasonHref}>내 시즌 기록 보기</Button>
                {:else if canLog}
                    <Button variant="secondary" onclick={openReviewForm}>리뷰와 기록 남기기</Button>
                {/if}
            </section>
        {:else}
            <section id="reviews" class="rd-sec" aria-labelledby="race-reviews-title">
                <header class="rd-sh">
                    <div class="rd-community-title">
                        <h2 id="race-reviews-title" class="eh-h2">참가자 리뷰</h2>
                        {#if reviewStats.count > 0}<span class="rd-sh__aux">{reviewStats.count}건</span>{/if}
                    </div>
                    {#if hasReviewed}
                        <Button variant="secondary" href={seasonHref}>내 시즌 기록 보기</Button>
                    {:else if canLog}
                        <Button variant="secondary" onclick={openReviewForm}>리뷰 작성하기</Button>
                    {/if}
                </header>

                {#each reviews as review (review.id)}
                    {@const like = reviewLike(review)}
                    <article class="rd-review">
                        <header class="rd-review__head">
                            <div class="rd-review__person">
                                <strong>{review.nickname}</strong>
                                <time class="eh-data" datetime={review.createdAt}>{formatDate(review.createdAt.split('T')[0])}</time>
                            </div>
                            <span class="rd-review__rating eh-data" role="img" aria-label={`평점 5점 만점에 ${review.rating}점`}>
                                <span aria-hidden="true">★</span> {review.rating}/5
                            </span>
                        </header>
                        <p class="rd-review__text">{review.comment}</p>
                        {#if review.completionTime || (review.courseDifficulty && difficultyLabel[review.courseDifficulty]) || review.operationSatisfaction || review.recommendationTags?.length}
                            <dl class="rd-review__facts">
                                {#if review.completionTime}
                                    <div><dt>완주 시간</dt><dd class="eh-data">{review.completionTime}</dd></div>
                                {/if}
                                {#if review.courseDifficulty && difficultyLabel[review.courseDifficulty]}
                                    <div><dt>코스 난이도</dt><dd>{difficultyLabel[review.courseDifficulty]}</dd></div>
                                {/if}
                                {#if review.operationSatisfaction}
                                    <div><dt>운영 만족도</dt><dd class="eh-data">{review.operationSatisfaction}/5</dd></div>
                                {/if}
                                {#if review.recommendationTags?.length}
                                    <div><dt>추천</dt><dd>{review.recommendationTags.join(', ')}</dd></div>
                                {/if}
                            </dl>
                        {/if}
                        <div class="rd-review__action">
                            <Button variant="secondary" size="sm"
                                onclick={() => toggleReviewLike(review)} disabled={likingId !== null}
                                aria-pressed={like.liked} aria-label={`${review.nickname}님의 리뷰 공감 ${like.count}개`}>
                                {@render heart(like.liked, 16)}
                                <span class="eh-data" aria-live="polite">공감 {like.count}</span>
                            </Button>
                        </div>
                    </article>
                {:else}
                    <div class="rd-community-empty">
                        <strong>아직 공개된 리뷰가 없습니다.</strong>
                        <p>참가하셨다면 코스와 운영에 대한 후기를 남겨주세요.</p>
                    </div>
                {/each}
            </section>

            <section id="records" class="rd-sec" aria-labelledby="race-records-title">
                <header class="rd-sh">
                    <div class="rd-community-title">
                        <h2 id="race-records-title" class="eh-h2">회원 완주 기록</h2>
                        {#if seasonRecords.length > 0}<span class="rd-sh__aux" aria-live="polite">{recDisplay.length}건</span>{/if}
                    </div>
                    {#if canLog && !hasMyRecord && page.data.user && isFavorited}
                        <Button variant="secondary" href={seasonHref}>시즌에서 기록 남기기</Button>
                    {/if}
                </header>

                {#if hasRecordControls}
                    <div class="rd-record-controls">
                        {#if hasCourseFilter}
                            <div class="rd-record-courses" role="group" aria-label="코스 필터">
                                <FilterChip selected={recCourse === null} onclick={() => (recCourse = null)}>전체 코스</FilterChip>
                                {#each recCourseOpts as course (course)}
                                    <FilterChip selected={recCourse === course} onclick={() => (recCourse = course)}>{course}</FilterChip>
                                {/each}
                            </div>
                        {/if}
                        {#if seasonRecords.length > 1}
                            <Select ariaLabel="완주 기록 정렬" options={recSortOpts} value={recSort}
                                onchange={(event) => (recSort = (event.target as HTMLSelectElement).value as typeof recSort)} />
                        {/if}
                    </div>
                {/if}

                {#if recDisplay.length === 0}
                    <div class="rd-community-empty">
                        {#if guide?.untimed && !seasonRecords.length}
                            <strong>공식 기록을 측정하지 않은 행사입니다.</strong>
                            <p>여기에는 참가자가 직접 남긴 기록만 표시됩니다.</p>
                        {:else}
                            <strong>{seasonRecords.length > 0 ? '선택한 코스의 기록이 없습니다.' : '아직 등록된 완주 기록이 없습니다.'}</strong>
                        {/if}
                        {#if seasonRecords.length === 0 && canLog && !hasReviewed}
                            <p>리뷰와 함께 완주 기록을 남길 수 있습니다.</p>
                            <div><Button variant="secondary" size="sm" onclick={openReviewForm}>리뷰와 기록 남기기</Button></div>
                        {:else if !canLog && !isCancelled && !underReview}
                            <p>대회 마지막 날부터 완주 기록을 남길 수 있습니다.</p>
                        {/if}
                    </div>
                {:else}
                    {#if singleRecordCourse}<p class="rd-record-course">코스 <strong>{singleRecordCourse}</strong></p>{/if}
                    <ul class="rd-records" aria-label="완주 기록 목록" class:rd-records--course={showRecordCourse}>
                        {#each recDisplay as record, index (record.id ?? record.nickname + record.courseCode + record.time + (record.date ?? '') + index)}
                            <li class="rd-record" class:rd-record--mine={record.me}>
                                <div class="rd-record__person">
                                    <strong>{record.nickname}</strong>
                                    {#if record.me}<span>내 기록</span>{/if}
                                    {#if record.isMergeHistory}<span>이전 기록</span>{/if}
                                </div>
                                <dl class="rd-record__metrics">
                                    {#if showRecordCourse}
                                        <div><dt>코스</dt><dd>{record.courseLabel || '—'}</dd></div>
                                    {/if}
                                    <div><dt>완주 시간</dt><dd class="eh-data">{record.time}</dd></div>
                                    {#if record.pace}
                                        <div><dt>{race.sport === 'cycling' ? '평균 속도' : '평균 페이스'}</dt><dd class="eh-data">{record.pace}</dd></div>
                                    {/if}
                                </dl>
                            </li>
                        {/each}
                    </ul>
                    <p class="rd-record-note">회원이 등록한 기록입니다. 다른 회원의 기록은 공개 설정을 한 경우에 표시됩니다.</p>
                {/if}
            </section>
        {/if}
        {#if hasAlternatives}
            {#key race.id}
                <RaceRecommendations races={relatedFlat} strategy="related" nearby={options.nearby}
                    region={race.region} sportLabel={race.sportLabel} variant={data.firstCardVariant} sourceId={race.id} />
            {/key}
        {/if}
        {#if archived && !data.canonicalSlug && data.pastRaces?.length}
            <section id="past-races" class="rd-sec rd-past" aria-labelledby="past-races-title">
                <h2 id="past-races-title" class="eh-h2">{race.region} 지역의 지난 {race.sportLabel} 대회</h2>
                <ul>
                    {#each data.pastRaces as other (other.id)}
                        <li>
                            <a class="eh-row eh-row--wide" href={raceCanonicalPath(other.slug)}>
                                <time class="eh-data" datetime={other.raceDate}>{formatDate(other.raceDate)}</time>
                                <span>{other.title}</span>
                            </a>
                        </li>
                    {/each}
                </ul>
            </section>
        {/if}
    </div>
</div>



<!-- Review form modal -->
<ReviewForm
    raceSlug={race.slug}
    raceTitle={race.title}
    raceMeta={underReview ? reviewLabel : [race.raceDate?.replaceAll('-', '.'), race.region, race.sportLabel].filter(Boolean).join('  ')}
    {hasReviewed}
    {canLog}
    distances={race.distances}
    sport={race.sport}
    sportLabel={race.sportLabel}
    reviewerNickname={reviewNickname}
    errors={reviewFormErrors}
    bind:open={reviewModalOpen}
    onclose={() => (reviewModalOpen = false)}
    onsubmitted={({ rating, message }) => {
        track('review_submit', {
            item_type: 'race',
            item_id: race.id,
            sport: race.sport,
            rating,
        });
        notify(message);
    }}
/>

<ImageViewer bind:open={modalOpen} images={viewerImages} bind:index={viewerIndex} label={viewerLabel} />
<ShareDialog bind:open={shareModalOpen} title={race.title} onkakao={shareKakao} oncopy={copyLink} />

<style>
    .rd-archive { display: flex; flex-wrap: wrap; gap: 0 var(--sp-4); margin-top: var(--sp-1); }
    .rd-no-edition { margin-top: var(--sp-3); color: var(--text-muted); font-size: var(--text-body-sm); }
    .rd-archive a, .rd-next-races {
        display: inline-flex; align-items: center; min-height: 44px;
        color: var(--text-accent); font-size: 14px; font-weight: 700; text-decoration: underline; text-underline-offset: 4px;
    }
    .rd-notice {
        margin-top: 20px;
        padding: 16px 18px;
        border-radius: var(--r-2);
        color: var(--text-strong);
        font-size: 14px;
        line-height: 1.6;
    }
    .rd-notice--cancelled { background: var(--danger-bg); }
    .rd-notice--cancelled strong { color: var(--danger); }
    .rd-notice--review { background: var(--caution-bg); }
    .rd-notice--review strong { color: var(--caution); }
    .rd-fee-note { margin-right: var(--sp-1); color: var(--text-muted); font-size: var(--text-sm); font-weight: 500; }
    .rd-notice p { margin: 4px 0 0; }
    .rd-notice a { display: inline-block; margin-top: 8px; font-weight: 700; text-decoration: underline; }
    .rd-deadline, .rd-venue-hint a { color: var(--text-accent); }
    .rd-venue-hint { margin-top: var(--sp-3); font-size: 13px; color: var(--text-muted); }
    .rd-venue-hint a { font-weight: 700; text-decoration: underline; }
    .rd-hero { grid-area: hero; min-width: 0; padding: var(--sp-5); background: var(--surface-card); border: var(--border-hair); border-radius: var(--r-panel); --archive-action-width: 180px; }
    .rd-title-row { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-3); align-items: center; }
    .rd-title-row :global(.eh-badge) { flex: none; height: 28px; padding: 0 10px; font-size: 14px; font-weight: 700; }
    .rd-title-row :global(.eh-badge--closed) { color: var(--text-body); border: var(--border-hair); }
    .rd-summary:not(:empty) { margin-top: var(--sp-3); }
    .rd-hero__top, .rd-utilities, .rd-actions { display: flex; align-items: center; gap: var(--sp-2); }
    .rd-hero__top { justify-content: space-between; flex-wrap: wrap; margin-bottom: var(--sp-2); }
    .rd-hero__top .rd-back { display: inline-flex; align-items: center; min-height: 36px; }
    .rd-share { color: var(--text-body); font-size: 13px; font-weight: 600; }
    .rd-share:hover { color: var(--text-accent); }
    .rd-actions { max-width: 460px; margin-top: var(--sp-5); }
    .rd-login-hint { color: var(--text-muted); font-size: 13px; word-break: keep-all; }
    #registration-alert { flex-wrap: wrap; scroll-margin-top: calc(var(--header-height) + 12px); }
    #registration-alert summary { list-style: none; cursor: pointer; }
    #registration-alert summary::-webkit-details-marker { display: none; }
    .rd-reminder {
        margin-top: var(--sp-2); display: grid; justify-items: start; gap: var(--sp-2);
        font-size: var(--text-body-sm); word-break: keep-all; overflow-wrap: anywhere;
    }
    .rd-actions :global(.eh-btn) { min-width: 0; min-height: 44px; }
    .rd-review-action { gap: var(--sp-3); }
    .rd-review-action :global(.eh-btn) { flex: none; width: var(--archive-action-width); }
    .rd-favorite { flex: none; gap: 6px; color: var(--text-strong); }
    .rd-favorite[aria-pressed="true"] { background: var(--accent-tint); border-color: var(--accent-border); color: var(--text-accent); }
    .rd-back { color: var(--text-accent); font-size: 13px; font-weight: 700; text-decoration: none; }
    .rd-back:hover { text-decoration: underline; }
    .rd-hero__updated { color: var(--text-muted); font-size: 13px; }
    .rd-profile { display: flex; align-items: flex-start; gap: var(--sp-3); }
    .rd-profile img { flex: none; aspect-ratio: 1; object-fit: cover; border-radius: var(--r-2); background: var(--bg-section); }
    .rd-profile__text { min-width: 0; }
    .rd-hero__title { overflow-wrap: anywhere; }
    .rd-hero__meta {
        display: flex; align-items: center; flex-wrap: wrap; gap: 4px var(--caption-gap); color: var(--text-muted);
        margin-top: var(--caption-gap); font-size: var(--text-body-sm);
    }
    .rd-hero__meta .rd-back { margin-left: var(--sp-2); }
    .rd-hero__meta a:hover { color: var(--text-accent); }
    .rd-race-date {
        display: grid; grid-template-columns: var(--label-column) minmax(0, 1fr);
        align-items: baseline; color: var(--text-muted);
        gap: 4px var(--sp-2); margin-top: var(--sp-4); font-size: var(--text-body-sm);
    }
    .rd-race-date > :not(:first-child) { grid-column: 2; }
    .rd-race-date time { color: var(--text-strong); font-size: 15px; font-weight: 700; }
    .rd-hero__wx {
        display: flex; align-items: center; gap: var(--sp-3);
        white-space: nowrap; overflow-x: auto;
        margin-top: var(--sp-4); padding: var(--sp-3); background: var(--bg-section);
        border-radius: var(--r-2); font-size: 13px;
    }
    .rd-wx-condition { font-weight: 600; }
    /* Keep the emoji on the first line when the full description no longer fits. */
    .rd-wx-condition.has-icon {
        display: flex; flex-wrap: wrap; justify-content: center; column-gap: 4px;
        line-height: 22px; max-height: 22px; overflow: clip; min-width: 22px;
    }
    .rd-wx-icon { flex: none; font-size: 18px; }
    @media (max-width: 580px) {
        .rd-hero__wx { justify-content: space-between; gap: var(--sp-2); padding-inline: var(--sp-2); }
        .rd-hero__wx strong { display: none; }
    }
    @media (max-width: 450px) {
        .rd-hero__wx { margin-inline: calc(-1 * var(--sp-2)); font-size: 12px; gap: 6px; }
    }

    .rd-grid {
        max-width: 1200px;
        --label-column: clamp(76px, 25%, 115px);
        display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
        grid-template-areas: 'hero rail' 'basics rail' 'main rail';
        grid-template-rows: auto auto 1fr;
        align-items: start; align-content: start; gap: var(--sp-3) var(--sp-6);
        padding-block: var(--sp-5) var(--sp-8);
    }
    .rd-basics { grid-area: basics; display: grid; gap: var(--sp-3); }
    .rd-basics[hidden] { display: none; }
    .rd-main { grid-area: main; min-width: 0; display: grid; gap: var(--sp-3); }
    .rd-rail { grid-area: rail; display: grid; gap: var(--sp-3); min-width: 0; }
    .rd-sec {
        min-width: 0; padding: var(--sp-5); background: var(--surface-card);
        border: var(--border-hair); border-radius: var(--r-panel);
    }
    .rd-sec, #courses, #description, .rd-main :global(#pace-plan) {
        scroll-margin-top: calc(var(--header-height) + var(--sp-3));
    }
    /* Keep the registration action above the schedule when following an old #start-time link. */
    #start-time { scroll-margin-top: min(45vh, 15rem); }
    .rd-starts + .rd-facts:not(:empty) { margin-top: var(--sp-4); }
    @media (min-width: 901px) {
        .rd-grid:has(:global(#pace-plan)) .rd-rail { grid-row-end: main-start; }
        .rd-main:has(:global(#pace-plan)) {
            grid-column: 1 / -1;
            grid-template-columns: subgrid;
            column-gap: var(--sp-6);
        }
        .rd-main:has(:global(#pace-plan)) > :global(*) { grid-column: 1; }
        .rd-main:has(:global(#pace-plan)) > :global(.plan) { grid-column: 1 / -1; }
        .rd-grid--simple {
            max-width: 900px;
            grid-template-columns: minmax(0, 1fr);
            grid-template-areas: 'hero' 'basics' 'rail' 'main';
            grid-template-rows: auto;
        }
        .rd-grid--simple.rd-grid--fees {
            max-width: var(--container-max);
            grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
            grid-template-areas: 'hero basics' 'rail rail' 'main main';
        }
        .rd-grid--simple .rd-main:has(:global(#pace-plan)) { grid-template-columns: minmax(0, 1fr); }
        .rd-grid--simple .rd-rail { padding-inline: var(--sp-5); }
    }
    .rd-sh {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
        gap: 4px var(--caption-gap); margin-bottom: var(--sp-4);
    }
    .rd-sh__t { font-size: var(--text-h2); line-height: var(--leading-heading); font-weight: 700; color: var(--text-strong); }
    .rd-sh__aux { color: var(--text-muted); font-size: 13px; }
    .rd-guide-summary { margin-bottom: var(--sp-4); word-break: keep-all; overflow-wrap: anywhere; }
    .rd-facts { display: grid; gap: var(--sp-2); }
    .rd-facts > div { display: grid; grid-template-columns: var(--label-column) minmax(0, 1fr); gap: 4px var(--sp-2); align-items: baseline; }
    .rd-facts dt { color: var(--text-muted); font-size: var(--text-body-sm); }
    .rd-facts dd { grid-column: 2; font-size: 14px; font-weight: 600; color: var(--text-strong); overflow-wrap: anywhere; }
    .rd-summary dd { font-size: 15px; }
    @media (min-width: 769px) {
        .rd-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-flow: row dense; gap: var(--sp-3) var(--sp-6); --label-column: 72px; }
        .rd-summary__courses { grid-column: 1 / -1; }
        .rd-info-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-3) var(--sp-5); }
        .rd-info-grid > div { display: grid; grid-template-columns: minmax(0, 1fr); gap: 4px; }
        .rd-info-grid dd { grid-column: 1; }
    }
    .rd-facts time { font-variant-numeric: tabular-nums; white-space: nowrap; }
    #description { margin-top: var(--sp-4); padding-top: var(--sp-4); border-top: var(--border-hair); }
    .rd-venue__head { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2); }
    .rd-venue__head h2 { font-size: 18px; word-break: keep-all; overflow-wrap: anywhere; }
    .rd-venue p { color: var(--text-body); font-size: 14px; margin-top: 4px; overflow-wrap: anywhere; }
    .rd-map-link {
        flex: none; display: inline-flex; align-items: center; min-height: 44px; margin-block: -8px;
        color: var(--text-accent); font-size: 13px; font-weight: 700; text-decoration: none;
    }
    .rd-map-link:hover { text-decoration: underline; }
    :global(.rd-map-label) { padding: 8px 12px; font-size: 13px; color: #202824; }
    @media (max-width: 900px) {
        .rd-grid { grid-template-columns: minmax(0, 1fr); grid-template-areas: 'hero' 'basics' 'rail' 'main'; grid-template-rows: auto; }
        .rd-hero { padding: var(--sp-4); }
    }
    @media (max-width: 768px) {
        .rd-profile img { width: 52px; height: 52px; }
        .rd-grid { padding-block-start: var(--sp-4); }
        .rd-sec { padding: var(--sp-4); }
    }
    @media (max-width: 440px) {
        .rd-hero { --archive-action-width: 164px; }
        .rd-profile__text { display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-2); }
        .rd-title-row { display: contents; }
        .rd-hero__title { flex-basis: 100%; }
        .rd-hero__meta { margin-top: 0; font-size: 13px; }
        .rd-summary dd { font-size: 14px; }
        .rd-actions :global(.eh-btn) { padding-inline: 14px; }
        .rd-actions { gap: var(--sp-3); }
    }
    @media (max-width: 360px) {
        .rd-grid { padding-block-start: var(--sp-2); }
        .rd-hero { --label-column: 66px; padding: var(--sp-2); }
        .rd-hero__title { font-size: 22px; }
        .rd-race-date, .rd-actions { margin-top: var(--sp-3); }
        .rd-summary { row-gap: 5px; }
    }

    /* overview prose */
    .rd-intro { margin-bottom: var(--sp-4); }
    .rd-intro h3 { margin: 0 0 var(--sp-2); font-size: 16px; }
    .rd-intro-sources { display: flex; gap: var(--sp-4); flex-wrap: wrap; margin-top: var(--sp-2); }
    .rd-prose {
        font-size: 15px;
        line-height: var(--leading-body);
        color: var(--text-body);
        max-width: 640px;
    }
    /* 엔듀로허브 요약 — 주최측 원문과 출처가 다르므로 좌측 룰로 구분한다. */
    .rd-ov-sum {
        border-left: 2px solid var(--accent);
        padding-left: var(--sp-4);
        margin-bottom: var(--sp-5);
    }
    .rd-ov-sum__body {
        margin: 0;
        white-space: pre-line;
        word-break: break-word;
    }
    .rd-ov-srclabel {
        font-size: var(--text-body-sm);
        font-weight: var(--w-strong);
        color: var(--text-muted);
        margin-bottom: var(--sp-2);
    }
    .rd-ov-desc { white-space: pre-line; word-break: break-word; }
    .rd-ov-desc--clamp {
        display: -webkit-box;
        -webkit-line-clamp: 4;
        line-clamp: 4;
        -webkit-box-orient: vertical;
        overflow: hidden;
    }
    .rd-more {
        margin-top: 10px;
        background: none;
        border: none;
        padding: 0;
        font-size: 13px;
        font-weight: 600;
        color: var(--text-strong);
        cursor: pointer;
        text-decoration: underline;
        text-underline-offset: 3px;
    }
    .rd-more:hover { color: var(--text-accent); }
    .rd-meta-link {
        font-weight: 600;
        color: var(--text-strong);
        text-decoration: none;
        border-bottom: 1px solid var(--line);
        width: fit-content;
    }
    .rd-meta-link:hover { border-bottom-color: var(--ink-900); }
    .rd-meta-link__arrow { font-size: var(--text-xs); color: var(--text-faint); }

    /* course / giveaway images */
    .rd-map-images { display: grid; grid-template-columns: 1fr; gap: 12px; }
    @media (min-width: 720px) {
        .rd-map-images--multi { grid-template-columns: repeat(2, 1fr); }
    }
    .rd-map-images--mt { margin-top: 16px; }
    .rd-map-btn {
        padding: 0;
        border: var(--border-hair);
        background: var(--paper-50);
        cursor: pointer;
        overflow: hidden;
        border-radius: var(--r-0);
    }
    .rd-map-btn img { width: 100%; display: block; }
    .rd-map-btn:hover { border-color: var(--ink-900); }
    .rd-map-frame {
        width: 100%; height: clamp(180px, 50vw, 300px); margin-top: var(--sp-3);
        border-radius: var(--r-2); overflow: hidden; background: var(--paper-50);
    }

    /* Timeline */
    .rd-tl { list-style: none; padding: 0; margin: 0; }
    .rd-tl__item {
        display: grid; grid-template-columns: minmax(8.75rem, 45%) minmax(0, 1fr);
        gap: var(--sp-3); align-items: center; padding: 13px 0;
        font-size: 14px; font-weight: 600; color: var(--text-strong);
    }
    .rd-tl__item + .rd-tl__item { border-top: var(--border-hair); }
    .rd-tl__dates { display: grid; gap: 4px; }
    .rd-tl__date {
        display: flex; align-items: baseline; gap: var(--sp-2);
        font-size: 13px; font-variant-numeric: tabular-nums; white-space: nowrap;
    }
    .rd-tl__boundary { font-size: 12px; font-weight: 500; }
    .rd-tl__event { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 3px var(--sp-2); }
    .rd-tl__label small { display: block; margin-top: 4px; }
    .rd-tl__label small, .rd-tl__label a { font-size: 12px; font-weight: 500; color: var(--text-muted); }
    .rd-tl__label a { display: inline-block; margin-inline-start: 6px; text-decoration: underline; }
    .rd-tl__label { word-break: keep-all; overflow-wrap: anywhere; }
    .rd-tl__item--bold .rd-tl__label { font-weight: 700; }
    .rd-tl__item--done { color: var(--text-muted); font-weight: 500; }
    .rd-tl__item[aria-current], .rd-tl__item[aria-current] + .rd-tl__item { border-top: none; }
    .rd-tl__item[aria-current] {
        margin-inline: -10px; padding-inline: 10px; border-radius: var(--r-2);
        background: var(--accent-tint); color: var(--text-accent); font-weight: 700;
    }
    .rd-tl__hint { font-size: 12px; white-space: nowrap; }
    @media (max-width: 360px) {
        .rd-tl__item { gap: var(--sp-2); }
    }

    .rd-incl-list {
        display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-5);
        list-style: none; padding: 0; font-size: var(--text-body-sm); color: var(--text-body);
    }
    .rd-incl-list li {
        display: flex; gap: var(--sp-2); overflow-wrap: anywhere;
    }
    .rd-incl-list span { color: var(--text-accent); font-weight: 700; }

    .rd-community { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-3); padding-bottom: var(--sp-8); }
    .rd-past ul { display: grid; column-gap: var(--sp-6); margin-top: var(--sp-3); list-style: none; }
    .rd-past li { min-width: 0; border-top: var(--border-hair); }
    .rd-past a {
        display: flex; align-items: baseline; gap: var(--sp-3); min-height: 44px; padding-block: var(--sp-3);
        color: var(--text-strong); font-size: var(--text-body-sm); font-weight: 600; overflow-wrap: anywhere;
    }
    .rd-past time { flex: none; color: var(--text-muted); font-size: var(--text-caption); font-weight: 500; }
    @media (min-width: 901px) {
        .rd-past ul:has(li + li) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (hover: hover) and (pointer: fine) {
        .rd-past a:hover { color: var(--text-accent); }
    }
    .rd-invitation { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sp-3); }
    .rd-invitation h2 { scroll-margin-top: calc(var(--header-height) + var(--sp-5)); }
    .rd-invitation p { color: var(--text-muted); font-size: var(--text-body-sm); margin-top: var(--sp-1); }
    .rd-community-title, .rd-review__person { display: flex; flex-wrap: wrap; align-items: center; gap: 4px var(--caption-gap); }
    .rd-sh:has(+ .rd-community-empty) { margin-bottom: var(--sp-2); }
    .rd-community-empty {
        display: grid; gap: var(--sp-1); word-break: keep-all;
        color: var(--text-muted); font-size: var(--text-body-sm);
    }
    .rd-community-empty > div { margin-top: var(--sp-2); }
    .rd-community-empty strong { color: var(--text-strong); font-weight: var(--w-strong); }
    .rd-review { display: grid; gap: var(--sp-2); padding-block: var(--sp-3); }
    .rd-review + .rd-review, .rd-record + .rd-record { border-top: var(--border-hair); }
    .rd-review__head {
        display: flex; justify-content: space-between; align-items: center; gap: 4px var(--caption-gap); flex-wrap: wrap;
    }
    .rd-review__person strong, .rd-record__person strong { color: var(--text-strong); font-weight: var(--w-heading); overflow-wrap: anywhere; }
    .rd-review__person time, .rd-review__rating, .rd-record-note { color: var(--text-muted); font-size: var(--text-caption); }
    .rd-review__rating { white-space: nowrap; }
    .rd-review__rating > span:first-child { color: var(--caution); }
    .rd-review__text { white-space: pre-wrap; color: var(--text-body); font-size: var(--text-body-sm); overflow-wrap: anywhere; }
    .rd-review__facts { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-4); font-size: var(--text-caption); }
    .rd-review__facts > div { display: flex; flex-wrap: wrap; gap: 2px var(--value-gap); min-width: 0; }
    .rd-review__facts dt, .rd-record__metrics dt { color: var(--text-muted); }
    .rd-review__facts dd, .rd-record__metrics dd { color: var(--text-strong); font-weight: var(--w-strong); overflow-wrap: anywhere; }
    .rd-review__action :global([aria-pressed=true]) {
        background: var(--accent-tint); border-color: var(--accent-border); color: var(--text-accent);
    }
    .rd-record-controls {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
        gap: var(--sp-2) var(--sp-4); margin-bottom: var(--sp-3);
    }
    .rd-record-controls :global(.eh-select-wrap) { margin-left: auto; }
    .rd-record-courses { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
    .rd-record {
        display: grid; grid-template-columns: minmax(110px, 1.4fr) minmax(0, 2fr); align-items: center;
        gap: var(--sp-3) var(--sp-4); padding: var(--sp-3) var(--sp-2); font-size: var(--text-body-sm);
    }
    .rd-record--mine { background: var(--accent-tint); border-radius: var(--r-2); }
    .rd-record__person { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px var(--caption-gap); }
    .rd-record__person > span { color: var(--text-accent); font-size: var(--text-caption); }
    .rd-record__metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-2) var(--sp-4); }
    .rd-records--course .rd-record__metrics { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .rd-record__metrics > div { display: grid; gap: var(--value-gap); align-content: start; }
    .rd-record__metrics dt { font-size: var(--text-caption); }
    .rd-record-course { color: var(--text-muted); font-size: var(--text-caption); margin-bottom: var(--sp-2); }
    .rd-record-course strong { color: var(--text-strong); margin-inline-start: var(--value-gap); }
    .rd-record-note { margin-top: var(--sp-3); }
    @media (max-width: 600px) {
        .rd-record { grid-template-columns: minmax(0, 1fr); gap: var(--sp-2); }
        .rd-record-controls :global(.eh-select-wrap) { margin-left: 0; }
    }
    @media (max-width: 380px) {
        .rd-community .rd-sh { row-gap: var(--sp-2); }
    }

    /* ══════════════════════════════════════════
       RAIL
    ══════════════════════════════════════════ */
    .save-note { margin-top: var(--sp-2); font-size: 13px; overflow-wrap: anywhere; }
    .save-note a { color: var(--text-accent); font-weight: 700; text-underline-offset: 3px; }
    .save-error { color: var(--danger); }

    /* contact note */
    .rd-railnote {
        display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--sp-2);
        font-size: 13px;
        color: var(--text-muted);
        line-height: 1.6;
        padding: 0 4px;
    }
    .rd-railnote__link {
        color: var(--text-body);
        text-decoration: none;
        border-bottom: 1px solid var(--line);
    }
    .rd-railnote__link:hover { color: var(--text-strong); border-bottom-color: var(--ink-900); }

    /* admin link */
    .rd-admin-link {
        font-size: 12px;
        padding: 12px 18px;
        background: var(--paper-0);
        border: 1px dashed var(--line);
        color: var(--text-faint);
        text-decoration: none;
        text-align: center;
        display: block;
    }
    .rd-admin-link:hover { color: var(--text-strong); border-style: solid; }
</style>
