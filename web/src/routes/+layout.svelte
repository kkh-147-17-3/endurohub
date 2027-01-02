<script lang="ts" module>
    declare const Kakao: any;
</script>

<script lang="ts">
    import '../app.css';
    import BrandLogo from '$lib/components/BrandLogo.svelte';
    import { navigating, updated } from '$app/state';
    import { page } from '$app/state';
    import { afterNavigate, beforeNavigate } from '$app/navigation';
    import { onMount } from 'svelte';
    import { setComparison } from '$lib/components/races/comparison-context';
    import type { ComparisonItem } from '$lib/race-compare';
    import { capturePostHogPageView, initPostHog, syncPostHogUser } from '$lib/posthog';
    import { recordBrowserVisit, track } from '$lib/analytics';
    import { guestFavorites, watchGuestFavorites } from '$lib/guest-favorites-store';
    import { forgetGuestPasswords } from '$lib/guest-password';
    import { hasCalendarFilters, raceSearchHref, readCalendarFilters, readCalendarReturn } from '$lib/calendar-filters';
    import type { CalendarResponse } from '$lib/types';
    import SignInForm from '$lib/components/SignInForm.svelte';
    import { getTheme, toggleTheme, type Theme } from '$lib/theme';
    import { menuButton } from '$lib/components/eh/menuButton';
    import { modalKeys } from '$lib/components/eh/modalKeys';
    import ToastHost from '$lib/components/eh/ToastHost.svelte';
    import ProgressBar from '$lib/components/ProgressBar.svelte';
    import EventPopup from '$lib/components/EventPopup.svelte';
    import { isDismissed } from '$lib/popup';

    let { data, children } = $props();

    const comparison = $state<{ items: ComparisonItem[] }>({ items: [] });
    setComparison(comparison);

    let currentYear = $derived(data.currentYear);
    const scheduleYear = $derived(Math.max(2027, currentYear));
    const scheduleHref = $derived(`/races/year/${scheduleYear}`);
    let feedbackFormUrl = $derived(data.feedbackFormUrl);
    let googleAnalyticsId = $derived(data.googleAnalyticsId);
    let kakaoJsKey = $derived(data.kakaoJsKey);
    let user = $derived(data.user);
    let currentPath = $derived(page.url.pathname);

    // Query parameters are index-significant only on the route that consumes them.
    // A global allow-list made ignored URLs such as /about?page=2 and
    // /posts/36?month=8&year=2026 self-canonical, creating unlimited duplicates.
    const CALENDAR_PATH = '/calendar';
    const PAGINATED_PATHS = new Set(['/races', '/community']);
    const FACET_PATHS = new Set(['/', '/calendar', '/races', '/community', '/notice']);
    const TRACKING_PARAM = /^(utm_|fbclid$|gclid$|msclkid$|igshid$|ref$)/;
    let canonicalPath = $derived(
        typeof page.data.canonicalRacePath === 'string'
            ? page.data.canonicalRacePath
            : typeof page.data.canonicalCalendarPath === 'string'
                ? page.data.canonicalCalendarPath
                : buildCanonicalPath(page.url),
    );

    const canonicalUrl = $derived((data.appUrl || 'https://www.endurohub.kr').replace(/\/+$/, '') + canonicalPath);

    // The compare tool has its own share preview, even though filtered searches are noindex.
    const shareUrl = $derived(page.url.pathname === '/races' && page.url.searchParams.get('compare') === '1'
        ? `${canonicalUrl}${canonicalUrl.includes('?') ? '&' : '?'}compare=1`
        : canonicalUrl);

    // Facet URLs (/races?sport=…, ?region=…, ?reset=1) get `noindex, follow`.
    // They used to canonicalize to the bare path instead, but Search Console shows
    // that consolidation never happened — none landed in "alternate page with proper
    // canonical"; they sat in "crawled – currently not indexed" and kept a fix
    // validation failing. noindex states the intent outright, and `follow` keeps the
    // race detail links on those pages working as a discovery path. The canonical tag
    // is dropped alongside it: pairing noindex with a canonical pointing at a
    // *different* URL is a contradiction (remove this page vs. merge it into that one).
    // Sport keywords are served by the real landing pages (/running, /swimming, …).
    let excludeFromIndex = $derived(hasFacetParam(page.url) || page.data.emptyArchive === true
        || page.route.id === '/races/compare/[picks]');
    // These pages declare their own noindex tag in their page head.
    const NOINDEX_PAGE_ROUTES = new Set([
        '/timeline', '/privacy', '/terms', '/mypage', '/mypage/favorites',
        '/posts/create', '/posts/[id]/edit'
    ]);
    const pageDeclaresNoindex = $derived(NOINDEX_PAGE_ROUTES.has(page.route.id ?? ''));

    function allowedIndexParams(pathname: string): Set<string> {
        if (pathname === CALENDAR_PATH) return new Set(['month', 'year']);
        if (PAGINATED_PATHS.has(pathname)) return new Set(['page']);
        return new Set();
    }

    function hasFacetParam(url: URL): boolean {
        const allowed = allowedIndexParams(url.pathname);
        for (const key of url.searchParams.keys()) {
            if (allowed.has(key)) continue;
            if (TRACKING_PARAM.test(key)) continue;
            // Filters on list/calendar routes intentionally stay usable but are
            // noindex. On content pages, ignored query strings consolidate through
            // the clean canonical URL instead of creating more noindex states.
            return FACET_PATHS.has(url.pathname);
        }
        return false;
    }

    function normalizedInt(value: string | null, min: number, max: number): number | null {
        if (!value || !/^\d+$/.test(value)) return null;
        const parsed = Number(value);
        return Number.isSafeInteger(parsed) && parsed >= min && parsed <= max ? parsed : null;
    }

    function buildCanonicalPath(url: URL): string {
        const params = new URLSearchParams();

        // Pagination is meaningful only on the two collection routes. Normalize
        // page=02 to page=2 and fold page=1 into the clean collection URL.
        if (PAGINATED_PATHS.has(url.pathname) && !hasFacetParam(url)) {
            const pageNumber = normalizedInt(url.searchParams.get('page'), 1, Number.MAX_SAFE_INTEGER);
            if (pageNumber && pageNumber > 1) params.set('page', String(pageNumber));
        }

        params.sort();
        const qs = params.toString();
        return qs ? `${url.pathname}?${qs}` : url.pathname;
    }

    const bare = $derived(currentPath.startsWith('/auth/') || currentPath.startsWith('/admin/'));
    const returnTo = $derived(page.url.pathname + page.url.search + page.url.hash);

    const errorPage = $derived(!!page.error);

    let userLabel = $derived(
        user ? (user.nickname?.trim() || user.email.split('@')[0] || '계정') : ''
    );

    let theme = $state<Theme>('light');
    let lastTrackedPath = $state('');
    let mobileMenuOpen = $state(false);
    let mobileMenu = $state<HTMLDialogElement>();
    let userMenuOpen = $state(false);

    // ── 이벤트 팝업 ───────────────────────────────────────────
    // 내용·게시기간은 django admin 의 "팝업 배너"에서 관리한다. 여기서는
    // "언제 띄울지"만 정한다: 마운트 이후(=localStorage 를 읽을 수 있을 때),
    // 노출 위치가 맞고, 다시 보지 않기 기간이 아닐 때.
    let mounted = $state(false);
    let popupOpen = $state(false);
    // 일반 닫기는 현재 경로에서만 유지한다. 다른 페이지로 이동하면 다시
    // 노출하며, 기간 숨김은 EventPopup에서 명시적으로 선택했을 때만 저장된다.
    let popupClosedContext = $state('');
    let popupBanner = $derived(data.popup);

    $effect(() => {
        if (!mounted || popupOpen) return;
        const banner = popupBanner;
        if (!banner || bare || errorPage) return;
        if (banner.placement === 'home' && currentPath !== '/') return;
        const context = `${banner.id}:${banner.version}:${currentPath}`;
        if (popupClosedContext === context || isDismissed(banner)) return;
        popupOpen = true;
    });

    function closePopup() {
        const banner = popupBanner;
        if (banner) popupClosedContext = `${banner.id}:${banner.version}:${currentPath}`;
        popupOpen = false;
    }


    beforeNavigate((nav) => {
        if (updated.current && !nav.willUnload && nav.to?.url) {
            nav.cancel();
            location.href = nav.to.url.href;
        }
    });

    $effect(() => {
        if (typeof document === 'undefined') return;
        if (mobileMenuOpen) mobileMenu?.showModal();
    });

    onMount(watchGuestFavorites);
    onMount(forgetGuestPasswords);

    onMount(() => {
        mounted = true;
        theme = getTheme();
        initPostHog();
        syncPostHogUser(user);

        if (kakaoJsKey && !document.querySelector('script[src*="kakao_js_sdk"]')) {
            const script = document.createElement('script');
            script.src = 'https://t1.kakaocdn.net/kakao_js_sdk/2.7.4/kakao.min.js';
            script.crossOrigin = 'anonymous';
            script.defer = true;
            script.onload = () => {
                if (typeof Kakao !== 'undefined' && !Kakao.isInitialized()) {
                    Kakao.init(kakaoJsKey);
                }
            };
            document.head.appendChild(script);
        }
    });

    $effect(() => {
        syncPostHogUser(user);
    });

    function handleToggleTheme() {
        theme = toggleTheme();
    }

    // Auth conversions complete via server-side redirects, so the server sets a
    // one-shot `eh_evt` cookie that we read here, fire to GA/PostHog, then clear.
    function fireAuthEvent() {
        if (typeof document === 'undefined') return;
        const match = document.cookie.match(/(?:^|;\s*)eh_evt=([^;]+)/);
        if (!match) return;
        const value = decodeURIComponent(match[1]);
        document.cookie = 'eh_evt=; Max-Age=0; path=/';
        if (value.startsWith('login')) {
            track('login', { method: value.split(':')[1] || '' });
        } else if (value.startsWith('signup')) {
            track('sign_up', { method: value.split(':')[1] || '' });
        }
    }

    afterNavigate(() => {
        // 일반 닫기는 해당 방문에서만 유지한다. 다른 경로를 거쳐 홈으로
        // 돌아오면 팝업을 다시 평가한다.
        popupClosedContext = '';
        const pathWithSearch = `${page.url.pathname}${page.url.search}`;
        if (lastTrackedPath !== pathWithSearch) {
            if (!errorPage && !data.isAdmin) recordBrowserVisit(page.route.id);
            capturePostHogPageView(page.url.pathname, page.url.search, document.referrer);
            // The inline gtag configuration already sends the initial view.
            if (lastTrackedPath && googleAnalyticsId && typeof gtag === 'function') {
                gtag('config', googleAnalyticsId, { page_path: page.url.pathname });
            }
            lastTrackedPath = pathWithSearch;
        }
        fireAuthEvent();
        mobileMenuOpen = false;
        userMenuOpen = false;
    });

    const searchHref = $derived.by(() => {
        if (currentPath !== '/' && currentPath !== CALENDAR_PATH) return '/races';
        const options = page.data.filters as CalendarResponse['filters'];
        const sports = (page.data.sports ?? []) as CalendarResponse['sports'];
        const filters = readCalendarFilters(page.url.searchParams, options ?? sports.map(s => s.value));
        return hasCalendarFilters(filters) ? raceSearchHref(filters, 'all') : '/races';
    });

    // Primary nav — mirrors the DS shell (대회 / 검색 / 시즌 / 커뮤니티 / 공지 / 도구).
    const SPORT_PATHS = ['/running', '/swimming', '/cycling', '/triathlon', '/trail-running'];
    type NavItem = { id: string; href: string; label: string; match: (p: string) => boolean };
    const navItems: NavItem[] = $derived([
        { id: 'home', href: '/', label: '대회', match: (p) => p === '/' || p.startsWith('/calendar') || SPORT_PATHS.some((s) => p === s || p.startsWith(`${s}/`)) },
        { id: 'search', href: searchHref, label: '검색', match: (p) => p.startsWith('/races') && !p.startsWith('/races/year') },
        { id: 'year', href: scheduleHref, label: `${scheduleYear} 대회`, match: (p) => p === scheduleHref },
        { id: 'season', href: '/timeline', label: '시즌', match: (p) => p.startsWith('/timeline') },
        { id: 'community', href: '/community', label: '커뮤니티', match: (p) => p.startsWith('/community') || p.startsWith('/posts') },
        { id: 'notice', href: '/notice', label: '공지', match: (p) => p.startsWith('/notice') },
        { id: 'tools', href: '/tools', label: '도구', match: (p) => p.startsWith('/tools') || p === '/running-terms' }
    ]);

    const fromCalendar = $derived(page.route.id === '/races/[slug]' && !!readCalendarReturn(page.state.calendarReturn ?? page.url.searchParams.get('calendar')));
    const activeNavId = $derived(fromCalendar ? 'home' : (navItems.find((n) => n.match(currentPath))?.id ?? ''));

    const sportLinks = [
        { href: '/running', label: '마라톤', code: 'RUN' },
        { href: '/swimming', label: '수영', code: 'SWIM' },
        { href: '/cycling', label: '자전거', code: 'CYCLE' },
        { href: '/triathlon', label: '철인3종', code: 'TRI' },
        { href: '/trail-running', label: '트레일러닝', code: 'TRL' }
    ];

    // Bottom tab bar (mobile) — primary destinations + a "메뉴" sheet trigger.
    const tabItems = $derived([
        { id: 'home', href: '/', label: '대회' },
        { id: 'search', href: searchHref, label: '검색' },
        { id: 'season', href: '/timeline', label: '시즌' },
        { id: 'community', href: '/community', label: '커뮤니티' }
    ]);

    const otherMenuRoutes = [...sportLinks,
        { href: '/about', label: '서비스 소개' },
        { href: '/mypage/favorites', label: '관심 대회' },
        { href: '/mypage', label: '마이페이지' }
    ];
    const menuSection = $derived.by(() => {
        if (tabItems.some((tab) => tab.id === activeNavId)) return '';
        return navItems.find((item) => item.id === activeNavId)?.label
            ?? otherMenuRoutes.find(({ href }) => currentPath === href || currentPath.startsWith(`${href}/`))?.label
            ?? '';
    });
</script>

<svelte:head>
    <meta property="og:site_name" content="엔듀로허브" />
    {#if !bare}<meta property="og:url" content={shareUrl} />{/if}
    <meta property="og:locale" content="ko_KR" />
    <meta name="twitter:card" content="summary_large_image" />
    {#if !errorPage && !bare && excludeFromIndex}
        <meta name="robots" content="noindex, follow" />
    {:else if !errorPage && !bare && !pageDeclaresNoindex}
        <link rel="canonical" href={canonicalUrl} />
    {/if}
    {#if googleAnalyticsId}
        <script async src="https://www.googletagmanager.com/gtag/js?id={googleAnalyticsId}"></script>
        {@html `<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','${googleAnalyticsId}');</script>`}
    {/if}
</svelte:head>

<a class="skip-link" href="#main-content">본문으로 건너뛰기</a>

<!-- ── Top navbar (DS .eh-nav) ───────────────────────────── -->
{#if !bare}
<header class="eh-nav">
    <div class="v-container eh-nav__inner">
        <a class="eh-nav__wordmark" href="/" aria-label="엔듀로허브 홈"><BrandLogo /></a>

        <nav class="eh-nav__links" aria-label="주요 메뉴">
            {#each navItems as it (it.id)}
                <a
                    href={it.href}
                    aria-current={it.id === activeNavId ? 'page' : undefined}
                    class="eh-nav__link {it.id === activeNavId ? 'eh-nav__link--on' : ''}"
                >
                    {it.label}
                </a>
            {/each}
        </nav>

        <div class="eh-nav__right">
            {#if $guestFavorites.ids.length}
                <a href="/mypage/favorites" class="saved-link" aria-label={`이 브라우저에 저장한 관심 대회 ${$guestFavorites.ids.length}개`}>
                    <span aria-hidden="true">♥</span> {$guestFavorites.ids.length}
                </a>
            {:else}
            <a class="eh-iconbtn eh-nav__searchbtn" href={searchHref} aria-label="검색" title="검색">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" /></svg>
            </a>
            {/if}

            {#if user}
                <div class="eh-user" use:menuButton={(open) => (userMenuOpen = open)}>
                    <button
                        type="button"
                        class="v-avatar"
                        aria-haspopup="menu"
                        class:open={userMenuOpen}
                        onclick={() => (userMenuOpen = !userMenuOpen)}
                        aria-expanded={userMenuOpen}
                        aria-label="계정 메뉴"
                    >
                        {#if user.profileImage}
                            <img src={user.profileImage} alt={userLabel} />
                        {:else}
                            {userLabel.charAt(0).toUpperCase()}
                        {/if}
                    </button>
                    {#if userMenuOpen}
                        <div class="eh-user__menu eh-popover eh-menu" role="menu" aria-label="계정 메뉴">
                            <div class="eh-user__head">
                                <div class="eh-user__name">{userLabel}</div>
                                <div class="eh-user__email" title={user.email}>{user.email}</div>
                            </div>
                            <a href="/mypage" role="menuitem" onclick={() => (userMenuOpen = false)}>마이페이지</a>
                            <a href="/mypage/favorites" role="menuitem" onclick={() => (userMenuOpen = false)}>관심 대회</a>
                            <form method="POST" action="/auth/logout">
                                <button type="submit" role="menuitem">로그아웃</button>
                            </form>
                        </div>
                    {/if}
                </div>
            {:else}
                <SignInForm {returnTo}>
                    <button type="submit" class="eh-btn eh-btn--secondary eh-btn--sm">로그인</button>
                </SignInForm>
            {/if}
        </div>
    </div>
</header>
{/if}

<ProgressBar active={!!navigating.to} />
<ToastHost />

{#if popupOpen && popupBanner && !errorPage && !bare}
    <EventPopup banner={popupBanner} onClose={closePopup} />
{/if}

<!-- data-ssr: the server's own page, until the app mounts. Public ones survive a failed first load (keepServerPage). -->
<main id="main-content" tabindex="-1" class="eh-main" class:eh-public={!!activeNavId || errorPage || page.route.id?.startsWith('/(sports)/')}
    data-ssr={mounted ? undefined : page.status === 200 && !bare && !currentPath.startsWith('/mypage') ? 'public' : ''}>
    {@render children()}
</main>

{#if !bare}
<!-- ── Footer (2px ink rule — DS signature) ──────────────── -->
<footer class="v-footer">
    <div class="eh-footer-grid">
        <div class="eh-footer-brand">
            <a href="/" class="v-wordmark" aria-label="엔듀로허브 홈"><BrandLogo compact /></a>
            <p>국내 마라톤, 트레일러닝, 자전거, 수영, 철인3종 대회를 한곳에서.</p>
        </div>
        <div class="eh-footer-cols">
            <div class="eh-footer-col">
                <div class="eh-micro">대회</div>
                <!-- ?reset=1 은 서버에서도 필터바에서도 읽지 않는 잉여 파라미터였다.
                     facet 으로 분류돼 noindex 가 붙는데, 전 페이지 푸터에 걸린 링크라
                     대회 목록으로 가야 할 내부 링크가 통째로 noindex 로 새고 있었다. -->
                <a href="/races">전체 대회</a>
                <a href={scheduleHref}>{scheduleYear}년 대회</a>
                <a href="/">캘린더</a>
                <a href="/timeline">시즌 타임라인</a>
            </div>
            <div class="eh-footer-col">
                <div class="eh-micro">종목</div>
                {#each sportLinks as s (s.href)}<a href={s.href}>{s.label}</a>{/each}
            </div>
            <div class="eh-footer-col">
                <div class="eh-micro">도구</div>
                <a href="/tools/race-plan">구간표 만들기</a>
                <a href="/tools/pace-calculator">페이스 계산기</a>
                <a href="/tools/training-plan">훈련 플랜</a>
                <a href="/tools/vo2max">VDOT 계산기</a>
                <a href="/tools/race-predictor">기록 예측</a>
                <a href="/running-terms">러닝 용어</a>
            </div>
            <div class="eh-footer-col">
                <div class="eh-micro">안내</div>
                <a href="/about">서비스 소개</a>
                <a href="/terms">서비스 이용약관</a>
                <a href="/privacy">개인정보처리방침</a>
                {#if feedbackFormUrl}
                    <a href={feedbackFormUrl} target="_blank" rel="noopener">문의하기 ↗</a>
                {:else}
                    <a href="mailto:contact@endurohub.kr">문의하기</a>
                {/if}
            </div>
        </div>
    </div>
    <div class="eh-footer-base eh-micro">
        <span>© {currentYear} 엔듀로허브</span>
        <button type="button" class="theme-control" onclick={handleToggleTheme}>{theme === 'dark' ? '라이트 모드' : '다크 모드'}</button>
    </div>
</footer>

<!-- ── Mobile bottom tab bar ─────────────────────────────── -->
<div class="v-tabbar-wrap">
    <nav class="eh-tabbar" aria-label="모바일 주요 메뉴">
        {#each tabItems as it (it.id)}
            <a class="eh-tabbar__item" class:eh-tabbar__item--on={it.id === activeNavId && !mobileMenuOpen} href={it.href} aria-current={it.id === activeNavId ? 'page' : undefined}>
                <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                    {#if it.id === 'home'}<path d="M8 2v4M16 2v4M3 10h18M5 6h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z"/>
                    {:else if it.id === 'search'}<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
                    {:else if it.id === 'season'}<path d="M5 22V3c6-4 8 4 14 0v12c-6 4-8-4-14 0"/>
                    {:else}<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>{/if}
                </svg>
                <span>{it.label}</span>
            </a>
        {/each}
        <button type="button" class="eh-tabbar__item" class:eh-tabbar__item--on={mobileMenuOpen || !!menuSection}
            aria-haspopup="dialog" aria-expanded={mobileMenuOpen} aria-describedby={menuSection ? 'mobile-menu-section' : undefined}
            onclick={() => (mobileMenuOpen = true)}>
            <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
            <span>메뉴</span>
        </button>
        {#if menuSection}<span id="mobile-menu-section" hidden>현재 위치는 {menuSection}입니다.</span>{/if}
    </nav>
</div>

{#if mobileMenuOpen}
    <dialog class="eh-sheet" use:modalKeys aria-label="전체 메뉴" bind:this={mobileMenu}
        onclose={() => (mobileMenuOpen = false)}>
        <div class="eh-sheet__panel">
            <div class="eh-sheet__head">
                <h2 class="eh-h2">메뉴</h2>
                <button type="button" class="eh-btn eh-btn--ghost eh-btn--md" onclick={() => mobileMenu?.close()}>닫기</button>
            </div>
            <div class="eh-sheet__sec">
                <a href={scheduleHref} class="eh-sheet__link">{scheduleYear} 대회</a>
                <a href="/notice" class="eh-sheet__link">공지사항</a>
                <a href="/tools" class="eh-sheet__link">러닝 도구</a>
                <a href="/tools/race-plan" class="eh-sheet__link">구간표 만들기</a>
            </div>
            <div class="eh-sheet__sec">
                <div class="eh-micro">종목</div>
                {#each sportLinks as s (s.href)}
                    <a href={s.href} class="eh-sheet__link"><span>{s.label}</span></a>
                {/each}
            </div>
            <div class="eh-sheet__sec">
                <a href="/" class="eh-sheet__link">월간 캘린더</a>
                <a href="/about" class="eh-sheet__link">서비스 소개</a>
                <button type="button" class="eh-sheet__link" onclick={handleToggleTheme}>{theme === 'dark' ? '라이트 모드로 전환' : '다크 모드로 전환'}</button>
                {#if user}
                    <div class="eh-micro">계정 · {userLabel}</div>
                    <a href="/mypage" class="eh-sheet__link">마이페이지</a>
                    <a href="/mypage/favorites" class="eh-sheet__link">관심 대회</a>
                    <form method="POST" action="/auth/logout"><button type="submit" class="eh-sheet__link">로그아웃</button></form>
                {:else}
                    <a href="/mypage/favorites" class="eh-sheet__link">관심 대회</a>
                    <SignInForm {returnTo}>
                        <button type="submit" class="eh-sheet__link">로그인</button>
                    </SignInForm>
                {/if}
            </div>
        </div>
    </dialog>
{/if}
{/if}

<style>
    :global(.eh-main) { flex: 1; scroll-margin-top: var(--header-height); }
    :global(.eh-main:focus) { outline: none; box-shadow: none; }
    .skip-link {
        position: fixed; top: var(--sp-2); left: var(--sp-2); z-index: var(--z-toast); transform: translateY(-200%);
        display: inline-flex; align-items: center; min-height: 44px; padding-inline: var(--sp-4);
        border: var(--border-hair); border-radius: var(--r-2); background: var(--surface-card);
        color: var(--text-accent); font-size: var(--text-body-sm); font-weight: 700; text-decoration: none;
    }
    .skip-link:focus { transform: none; }

    .saved-link { display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-width: 40px; min-height: 40px; color: var(--text-accent); font-weight: 700; font-size: 14px; text-decoration: none; }
    .saved-link span { font-size: 18px; }
    .eh-nav__searchbtn { display: none; }
    .eh-nav__right .eh-btn { min-height: 38px; }
    .theme-control { color: var(--text-muted); padding: var(--sp-2); border-radius: var(--r-2); }
    .theme-control:hover { color: var(--text-accent); }

    /* User menu */
    .eh-user { position: relative; }
    .eh-user .v-avatar {
        width: 40px; height: 40px; border: var(--border-hair); border-radius: var(--r-2);
        padding: 0; overflow: hidden; cursor: pointer;
    }
    .v-avatar.open { background: var(--accent-tint); color: var(--text-accent); }
    .v-avatar img { width: 100%; height: 100%; object-fit: cover; }
    .eh-user__menu {
        position: absolute; top: calc(100% + var(--sp-2)); right: 0; z-index: 1;
        width: min(248px, calc(100vw - 32px));
        max-height: calc(100dvh - var(--header-height) - 20px);
    }
    .eh-user__head {
        display: grid; gap: var(--sp-1); padding: var(--sp-3);
        margin-bottom: var(--sp-1); border-bottom: var(--border-hair);
    }
    .eh-user__name, .eh-user__email { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .eh-user__name { font-size: var(--text-body-sm); font-weight: 700; color: var(--text-strong); }
    .eh-user__email { font-size: var(--text-caption); color: var(--text-muted); }

    /* Footer */
    .eh-footer-grid {
        max-width: var(--container-max); margin: 0 auto;
        padding: var(--sp-12) var(--container-pad) var(--sp-6);
        display: grid; grid-template-columns: 1fr; gap: var(--sp-10);
    }
    @media (min-width: 768px) { .eh-footer-grid { grid-template-columns: 280px 1fr; } }
    .eh-footer-brand p { margin-top: 12px; font-size: 13px; color: var(--text-muted); line-height: 1.6; max-width: 32ch; }
    .eh-footer-cols { display: grid; grid-template-columns: repeat(2, 1fr); gap: var(--sp-6); }
    @media (min-width: 768px) { .eh-footer-cols { grid-template-columns: repeat(4, 1fr); } }
    .eh-footer-col { display: flex; flex-direction: column; gap: 9px; }
    .eh-footer-col .eh-micro { margin-bottom: 3px; }
    .eh-footer-col a { font-size: 13px; color: var(--text-muted); text-decoration: none; }
    .eh-footer-col a:hover { color: var(--text-strong); }
    .eh-footer-base {
        max-width: var(--container-max); margin: 0 auto;
        padding: var(--sp-4) var(--container-pad) var(--sp-8);
        display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--sp-2);
    }

    /* Mobile sheet */
    .eh-sheet {
        position: fixed; inset: auto 0 0; margin: 0; padding: 0; width: 100%; max-width: none;
        max-height: min(78dvh, 600px); overflow: auto; overscroll-behavior: contain;
        scroll-padding: 76px 0 var(--sp-3);
        border: 0; border-radius: var(--r-panel) var(--r-panel) 0 0;
        background: var(--surface-card); color: var(--text-body);
    }
    .eh-sheet::backdrop { background: var(--overlay-backdrop); }
    .eh-sheet__panel {
        padding: 0 var(--container-pad-mobile) calc(var(--sp-5) + env(safe-area-inset-bottom, 0px));
    }
    .eh-sheet__head {
        position: sticky; top: 0; z-index: 1;
        display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3);
        padding: var(--sp-3) 0; background: var(--surface-card); border-bottom: var(--border-hair);
    }
    .eh-sheet__head .eh-btn { padding-inline: var(--sp-3); }
    .eh-sheet__sec { display: flex; flex-direction: column; gap: 2px; padding-block: var(--sp-2); }
    .eh-sheet__sec + .eh-sheet__sec { border-top: var(--border-hair); }
    .eh-sheet__sec .eh-micro { margin: var(--sp-2) 0 var(--sp-1); overflow-wrap: anywhere; }
    .eh-sheet__link {
        display: flex; align-items: center; min-height: 44px; padding: var(--sp-2);
        margin-inline: calc(-1 * var(--sp-2)); width: calc(100% + 2 * var(--sp-2));
        font: 600 15px/1.5 var(--font-sans); color: var(--text-strong); text-align: left;
        text-decoration: none; border: none; border-radius: var(--r-2); background: none; cursor: pointer;
    }
    .eh-sheet__link:active { color: var(--text-accent); background: var(--accent-tint); }
    @media (hover: hover) and (pointer: fine) {
        .eh-sheet__link:hover { background: var(--bg-section); }
    }

    @media (max-width: 768px) {
        .eh-footer-grid, .eh-footer-base { padding-inline: var(--container-pad-mobile); }
        .eh-nav__searchbtn { display: inline-flex; }
        .eh-nav__right .eh-btn { min-width: 44px; padding-inline: 7px; border-color: transparent; }
    }
</style>
