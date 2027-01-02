<script lang="ts">
    import Button from '$lib/components/eh/Button.svelte';
    import ShareMeta from '$lib/components/ShareMeta.svelte';

    const sports = [
        { label: '마라톤', desc: '도로 · 5K~풀코스' },
        { label: '트레일러닝', desc: '산악 · 오프로드' },
        { label: '자전거', desc: '도로 · 그래블' },
        { label: '수영', desc: '오픈워터 · 수영장' },
        { label: '철인3종', desc: '수영 · 자전거 · 달리기' },
    ];

    const features = [
        {
            title: '대회 검색',
            body: '종목 · 지역 · 기간 · 거리로 원하는 대회를 좁혀 찾을 수 있습니다.',
        },
        {
            title: '캘린더 뷰',
            body: '월별 대회 일정을 한 화면에서 확인하고 일정을 비교합니다.',
        },
        {
            title: '마감 임박 알림',
            body: '접수 마감이 다가오는 대회를 D-day로 한눈에 확인합니다.',
        },
        {
            title: '상세 정보',
            body: '대회 일시, 장소, 참가비, 거리별 종목까지 정리해 드립니다.',
        },
    ];

    const steps = [
        {
            num: '01',
            title: '대회 둘러보기',
            body: '홈에서 이달의 대회를 확인하고 캘린더와 리스트로 살펴봅니다.',
            shot: '/images/guide/m-home.png',
        },
        {
            num: '02',
            title: '조건으로 검색',
            body: '종목 · 지역 · 상태 · 거리 · 개최월로 좁히거나, 대회명을 직접 입력해 바로 찾습니다.',
            shot: '/images/guide/m-search.png',
        },
        {
            num: '03',
            title: '상세 보기 & 관심 등록',
            body: '대회를 눌러 접수 마감일 · 장소 · 참가비 · 코스를 확인하고, ♡로 저장하거나 공식 페이지로 이동합니다.',
            shot: '/images/guide/m-race-detail.png',
        },
        {
            num: '04',
            title: '커뮤니티 · 도구',
            body: '커뮤니티에서 후기와 정보를 나누고, 페이스 계산기와 VDOT 계산기, 구간표를 활용합니다.',
            shot: '/images/guide/m-community.png',
        },
    ];
</script>

<svelte:head>
    <title>소개 - 엔듀로허브</title>
    <meta
        name="description"
        content="엔듀로허브는 국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회 정보를 제공하는 플랫폼입니다."
    />
</svelte:head>

<ShareMeta
    title="엔듀로허브 소개"
    description="국내 마라톤, 수영, 자전거, 철인3종, 트레일러닝 대회를 찾고 준비하는 방법을 소개합니다."
    imageAlt="엔듀로허브 국내 대회 캘린더"
/>

<div class="page-wrap">
    <article class="page-shell">
        <header class="eh-panel hero-panel">
            <div class="hero-main">
                <h1 class="page-title">엔듀로허브 소개</h1>
                <p class="page-lead">
                    국내에서 열리는 지구력 대회를 한곳에서 찾고, 비교하고, 놓치지 않게 합니다.
                </p>
                <div class="hero-actions">
                    <Button href="/calendar" variant="signal">월간 일정 보기</Button>
                    <Button href="/races" variant="secondary">전체 대회 검색</Button>
                </div>
            </div>
            <div class="hero-mission">
                <h2 class="mission-title">우리가 하는 일</h2>
                <p class="mission-body">
                    엔듀로허브는 마라톤 · 수영 · 자전거 · 철인3종 · 트레일러닝 대회 정보를 큐레이션하는 플랫폼입니다.
                    흩어져 있는 공식 페이지의 일정과 모집 정보를 한 곳에 모아, 지구력 종목을 즐기는 분들이 다음 시즌을 더
                    쉽게 계획할 수 있도록 돕습니다.
                </p>
            </div>
        </header>

        <section class="page-section">
            <h2 class="eh-h3">주요 기능</h2>
            <div class="feature-grid">
                {#each features as f}
                    <div class="feature-card">
                        <div class="feature-title">{f.title}</div>
                        <p class="feature-body">{f.body}</p>
                    </div>
                {/each}
            </div>
        </section>

        <section class="page-section">
            <h2 class="eh-h3">대회 종목</h2>
            <div class="sport-grid">
                {#each sports as s}
                    <div class="sport-tile">
                        <span class="sport-label">{s.label}</span>
                        <span class="sport-desc">{s.desc}</span>
                    </div>
                {/each}
            </div>
        </section>

        <div class="bottom-grid">
            <section class="eh-panel guide-panel">
                <h2 class="eh-h3">이용 방법</h2>
                <ol class="step-grid">
                    {#each steps as s}
                        <li class="step-item">
                            <span class="step-title">{s.title}</span>
                            <p class="step-body">{s.body}</p>
                        </li>
                    {/each}
                </ol>
            </section>

            <section class="eh-panel contact-panel">
                <h2 class="eh-h3">문의</h2>
                <p class="contact-meta">서비스 이용 중 문의 사항이나 대회 정보 수정 제보가 있다면 메일로 연락해 주세요.</p>
                <a class="contact-link" href="mailto:contact@endurohub.kr">contact@endurohub.kr</a>
            </section>
        </div>
    </article>
</div>

<style>
    .page-wrap {
        background: var(--bg-section);
        padding: var(--sp-10) var(--container-pad) var(--sp-16);
    }
    .page-shell {
        max-width: var(--container-max);
        margin: 0 auto;
        display: flex;
        flex-direction: column;
        gap: var(--sp-8);
    }

    .hero-panel {
        display: grid;
        grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
        gap: var(--sp-8);
        align-items: center;
        padding: var(--sp-8);
    }
    .hero-main { display: grid; gap: var(--sp-3); }
    .hero-actions { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-2); }
    .page-title {
        font-family: var(--font-sans);
        font-size: clamp(28px, 3vw, 36px);
        font-weight: var(--w-display);
        letter-spacing: var(--track-display);
        line-height: 1.15;
        margin: 0;
        color: var(--text-strong);
    }
    .page-lead {
        font-family: var(--font-sans);
        font-size: var(--font-size-body);
        line-height: var(--leading-body);
        color: var(--text-muted);
        margin: 0;
        max-width: 48ch;
        word-break: keep-all;
    }
    .hero-mission {
        padding: var(--sp-5);
        border-radius: var(--r-2);
        background: var(--bg-section);
        border: var(--border-hair);
        display: grid;
        gap: var(--sp-2);
    }
    .mission-title {
        margin: 0;
        font-size: var(--text-caption);
        font-weight: var(--w-heading);
        color: var(--text-accent);
    }
    .mission-body {
        margin: 0;
        font-size: var(--text-body-sm);
        line-height: 1.68;
        color: var(--text-body);
        word-break: keep-all;
    }

    .page-section {
        display: flex;
        flex-direction: column;
        gap: var(--sp-3);
    }

    /* Feature grid */
    .feature-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: var(--sp-3);
    }
    .feature-card {
        padding: var(--sp-5);
        background: var(--surface-card);
        border: var(--border-hair);
        border-radius: var(--r-panel);
        display: flex;
        flex-direction: column;
        gap: var(--sp-2);
    }
    .feature-title {
        font-size: 16px;
        font-weight: var(--w-heading);
        letter-spacing: var(--track-heading);
        color: var(--text-strong);
    }
    .feature-body {
        font-size: var(--text-body-sm);
        line-height: 1.6;
        color: var(--text-muted);
        margin: 0;
        word-break: keep-all;
    }

    /* Sport grid */
    .sport-grid {
        display: grid;
        grid-template-columns: repeat(5, minmax(0, 1fr));
        gap: var(--sp-3);
    }
    .sport-tile {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding: var(--sp-4) var(--sp-5);
        background: var(--surface-card);
        border: var(--border-hair);
        border-radius: var(--r-panel);
    }
    .sport-label {
        font-size: 16px;
        font-weight: var(--w-heading);
        color: var(--text-strong);
    }
    .sport-desc {
        font-size: var(--text-xs);
        color: var(--text-faint);
    }

    /* Bottom 2-column grid (이용 방법 · 문의) */
    .bottom-grid {
        display: grid;
        grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
        gap: var(--sp-4);
        align-items: stretch;
    }
    .guide-panel {
        padding: var(--sp-6);
        display: grid;
        gap: var(--sp-4);
        align-content: start;
    }
    .contact-panel {
        padding: var(--sp-6);
        display: flex;
        flex-direction: column;
        gap: var(--sp-3);
    }
    .contact-meta {
        margin: 0;
        font-size: var(--text-body-sm);
        line-height: 1.6;
        color: var(--text-muted);
        word-break: keep-all;
    }
    .step-grid {
        list-style: none;
        margin: 0;
        padding: 0;
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: var(--sp-4) var(--sp-6);
    }
    .step-item {
        display: grid;
        gap: 4px;
        align-content: start;
    }
    .step-title {
        font-size: var(--text-body-sm);
        font-weight: var(--w-heading);
        color: var(--text-strong);
    }
    .step-body {
        margin: 0;
        font-size: var(--text-caption);
        line-height: 1.58;
        color: var(--text-muted);
        word-break: keep-all;
    }
    .contact-link {
        margin-top: auto;
        padding-top: var(--sp-4);
        width: fit-content;
        font-size: var(--text-body-sm);
        font-weight: var(--w-heading);
        color: var(--text-accent);
        text-decoration: underline;
        text-underline-offset: 4px;
    }

    @media (max-width: 1024px) {
        .feature-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .sport-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    }
    @media (max-width: 768px) {
        .page-wrap { padding: var(--sp-6) var(--container-pad-mobile) var(--sp-12); }
        .hero-panel { grid-template-columns: 1fr; padding: var(--sp-5); gap: var(--sp-5); }
        .bottom-grid { grid-template-columns: 1fr; }
        .step-grid { grid-template-columns: 1fr; }
        .feature-grid { grid-template-columns: 1fr; }
        .sport-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
</style>
