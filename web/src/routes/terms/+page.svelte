<script lang="ts">
    import PolicyContents from '$lib/components/PolicyContents.svelte';
    import ShareMeta from '$lib/components/ShareMeta.svelte';

    const sections = [
        { num: '01', title: '목적과 정의', body: '이 약관은 엔듀로허브(이하 “서비스”)가 제공하는 대회 정보, 기록 관리, 커뮤니티, 알림 및 이벤트 기능의 이용 조건과 서비스 및 회원의 권리·의무를 정합니다. “회원”은 소셜 로그인과 이메일 인증을 거쳐 계정을 만든 이용자를 말합니다.' },
        { num: '02', title: '약관의 효력과 변경', body: '약관은 서비스 화면에 게시하거나 연결하여 회원이 확인할 수 있게 한 때부터 적용됩니다. 관련 법령을 위반하지 않는 범위에서 약관을 변경할 수 있으며, 변경 사유와 시행일을 원칙적으로 7일 전에 알립니다. 회원에게 불리하거나 중요한 변경은 30일 전에 알립니다.' },
        { num: '03', title: '가입과 계정 관리', body: '이용계약은 이용자가 필수 약관을 확인·동의하고 이메일 인증을 완료하여 계정이 생성될 때 성립합니다. 이용자는 정확한 정보를 제공하고 계정을 안전하게 관리해야 합니다. 타인의 정보를 사용하거나 계정을 양도·대여해서는 안 됩니다.' },
        { num: '04', title: '서비스 제공과 변경', body: '서비스는 국내 지구력 스포츠 대회 정보, 관심 대회와 기록 관리, 게시물·리뷰, 알림 및 이벤트 기능을 제공합니다. 운영 또는 기술상 필요한 경우 기능을 변경하거나 일시 중단할 수 있으며, 예측 가능한 중대한 변경·중단은 사전에 알립니다. 대회 정보는 주최 측 사정에 따라 변경될 수 있으므로 신청 전 공식 정보를 확인해야 합니다.' },
        { num: '05', title: '회원의 의무와 금지행위', body: '회원은 법령, 이 약관 및 서비스 안내를 준수해야 합니다. 타인의 권리 침해, 허위 정보 등록, 서비스 방해, 시스템에 대한 비정상적 접근, 광고·스팸, 계정 도용 또는 이벤트 부정 참여 행위를 해서는 안 됩니다.' },
        { num: '06', title: '게시물과 이용', body: '게시물의 권리는 작성자에게 있습니다. 회원은 서비스 운영·노출·검색·공유에 필요한 범위에서 게시물을 사용할 수 있도록 서비스에 비독점적 이용 권한을 부여합니다. 법령이나 타인의 권리를 침해하거나 운영정책을 위반한 게시물은 사전 통지 후 제한 또는 삭제할 수 있으며, 긴급한 경우 먼저 조치한 뒤 알릴 수 있습니다.' },
        { num: '07', title: '이벤트', body: '이벤트의 기간, 참여 조건, 당첨 인원과 경품은 개별 안내에 따릅니다. 중복·허위 참여 등 부정행위가 확인되면 참여 또는 당첨이 취소될 수 있습니다. 선택적 마케팅 이메일 수신에 동의하지 않거나 이후 철회해도 이벤트 참여와 당첨자 안내에는 영향을 주지 않습니다.' },
        { num: '08', title: '이용 제한과 계약 해지', body: '회원이 법령이나 약관을 위반하면 위반 정도에 따라 게시물 제한, 기능 제한 또는 계정 이용 정지 조치를 할 수 있으며 원칙적으로 사유를 알립니다. 회원은 언제든지 탈퇴를 요청할 수 있습니다. 탈퇴 시 개인정보는 개인정보 처리방침에 따라 처리되며, 다른 이용자와의 관계 속에 게시된 게시물은 별도 삭제 요청이 필요할 수 있습니다.' },
        { num: '09', title: '책임의 제한', body: '서비스는 직접 주최하지 않는 대회의 개최, 일정, 신청 결과 또는 외부 사이트의 거래를 보증하지 않습니다. 천재지변, 통신 장애, 이용자의 귀책사유 등 합리적으로 통제하기 어려운 사유로 발생한 손해에 대해서는 관련 법령이 허용하는 범위에서 책임이 제한됩니다. 서비스의 고의 또는 중대한 과실로 인한 책임은 제한하지 않습니다.' },
        { num: '10', title: '분쟁 해결', body: '분쟁이 발생하면 상호 협의를 통해 해결하도록 노력합니다. 해결되지 않는 분쟁에는 대한민국 법령을 적용하며, 관할 법원은 민사소송법에 따릅니다.' },
        { num: '11', title: '문의와 시행일' }
    ];
</script>

<svelte:head>
    <title>서비스 이용약관 - 엔듀로허브</title>
    <meta name="description" content="엔듀로허브 서비스 이용약관" />
    <meta name="robots" content="noindex" />
</svelte:head>

<ShareMeta
    title="서비스 이용약관"
    description="엔듀로허브 서비스 이용에 관한 조건과 회원의 권리 및 의무를 확인하세요."
    imageAlt="엔듀로허브 국내 대회 캘린더"
/>

<div class="page-wrap">
    <article class="page-shell">
        <header>
            <div class="head-row"><h1>서비스 이용약관</h1><span>시행 2026.09.03</span></div>
            <p>엔듀로허브 서비스 이용에 필요한 권리와 책임을 안내합니다.</p>
        </header>

        <PolicyContents {sections} collapseOnMobile />

        {#each sections as section (section.num)}
            <section id="sec-{section.num}">
                <div class="sec-head">
                    <span class="sec-num">{section.num}</span>
                    <h2>{section.title}</h2>
                </div>
                {#if section.body}
                    <p>{section.body}</p>
                {:else}
                    <p>약관 관련 문의는 <a href="mailto:contact@endurohub.kr">contact@endurohub.kr</a>로 보내주세요. 이 약관은 2026년 9월 3일부터 시행합니다.</p>
                {/if}
            </section>
        {/each}
    </article>
</div>

<style>
    .page-wrap { background: var(--paper-0); padding: 56px 24px 80px; }
    .page-shell { max-width: var(--container-reading); margin: 0 auto; color: var(--text-body); }
    header { margin-bottom: 28px; }
    .head-row { display: flex; align-items: end; justify-content: space-between; gap: 20px; }
    .head-row span { flex: none; padding-bottom: 9px; color: var(--text-faint); font-size: 12px; }
    h1 { margin: 0 0 12px; color: var(--text-strong); font-size: var(--text-display-2); font-weight: 700; line-height: 1.05; letter-spacing: -2px; word-break: keep-all; }
    header p { margin: 0; color: var(--text-muted); }
    section { scroll-margin-top: 80px; padding: 28px 0; border-bottom: 1px solid var(--line); }
    .sec-head { display: flex; align-items: baseline; gap: 12px; margin-bottom: 14px; }
    .sec-num { flex: none; color: var(--text-accent); font-size: 12px; font-weight: 700; letter-spacing: 1.5px; font-variant-numeric: tabular-nums; }
    h2 { margin: 0; color: var(--text-strong); font-size: 20px; font-weight: 700; letter-spacing: -.4px; }
    p { margin: 0; line-height: 1.8; word-break: keep-all; }
    a { color: var(--text-strong); text-underline-offset: 3px; }
    @media (min-width: 541px) { .sec-head + p { padding-left: 38px; } }
    @media (max-width: 520px) { .head-row { align-items: start; flex-direction: column; gap: 0; } }
</style>
