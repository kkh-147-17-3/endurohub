<script lang="ts">
	import SignInForm from '$lib/components/SignInForm.svelte';
	import ShareMeta from '$lib/components/ShareMeta.svelte';
	import { onDestroy } from 'svelte';
	import { formatDate, formatDateShort } from '$lib/date';
	import { COFFEE_EVENT } from '../notices';
	import CommentList from '$lib/components/CommentList.svelte';
	import type { NoticeDetail } from '../notices';

	interface CoffeeEventStatus {
		period: { startsAt: string; endsAt: string };
		review: { completed: boolean; count: number };
		record: { completed: boolean; count: number };
		completed: boolean;
	}

	let { data } = $props();
	const participation = $derived<CoffeeEventStatus | null>(data.participation);
	const notice = $derived<NoticeDetail>(data.notice);
	const ended = $derived(data.phase === '종료');
	const description = $derived(ended
		? '2026년 9월 30일에 종료된 커피 쿠폰 이벤트입니다. 현재 계정에 남아 있는 기간 내 리뷰와 완주 기록을 확인하세요.'
		: '2026년 9월 3일부터 30일까지 참가한 대회의 리뷰와 본인 기록을 함께 남기면 자동 응모됩니다.');
	const active = $derived(data.phase === '진행 중');

	let frameHeight = $state(900);
	let observer: ResizeObserver | undefined;

	function syncHeight(frame: HTMLIFrameElement) {
		observer?.disconnect();

		const doc = frame.contentDocument;
		if (!doc) return;

		const update = () => {
			frameHeight = Math.max(doc.documentElement.scrollHeight, doc.body.scrollHeight);
		};

		update();
		observer = new ResizeObserver(update);
		observer.observe(doc.documentElement);
	}

	onDestroy(() => observer?.disconnect());
</script>

<svelte:head>
	<title>스타벅스 카페 아메리카노 T 이벤트 {data.phase} - 엔듀로허브</title>
	<meta name="description" content={description} />
</svelte:head>

<ShareMeta
	type="article"
	title="스타벅스 카페 아메리카노 T 이벤트 {data.phase}"
	{description}
	image="/images/og-notice.png"
	imageAlt="엔듀로허브 공지사항"
/>

<div class="v-container event-page">
	<nav class="crumb" aria-label="이동 경로">
		<a href="/notice">공지사항</a>
		<span aria-hidden="true">›</span>
		<a href="/notice?tab=event">이벤트</a>
		<span aria-hidden="true">›</span>
		<span class="current">커피 쿠폰 이벤트</span>
	</nav>

	<section class="event-overview" aria-labelledby="event-title">
		<div class="event-overview-copy">
			<div class="event-tags">
				<span class="event-tag event-tag--kind">이벤트</span>
				<span class="event-tag">{data.phase}</span>
				<span class="section-label">2026년 9월 회원 이벤트</span>
			</div>
			<h1 id="event-title">{ended ? '커피 쿠폰 이벤트가 종료됐습니다' : '대회 리뷰와 완주 기록을 남겨 주세요'}</h1>
			<p class="event-lede">
				{#if ended}
					9월 30일에 응모를 마감했습니다. 참여 기간에 같은 대회의 리뷰와 완주 기록을 함께 남기신 분은 한 번씩 자동 응모됐습니다.
				{:else}
					참여 기간에 실제 참가한 대회의 리뷰와 본인 기록을 함께 등록하면 자동 응모됩니다.
					참여한 회원 중 20명을 추첨해 스타벅스 카페 아메리카노 T 모바일 상품권을 드립니다.
				{/if}
			</p>
			<dl class="event-facts">
				<div>
					<dt>참여 기간</dt>
					<dd><time datetime={COFFEE_EVENT.start}>{formatDate(COFFEE_EVENT.start)}</time> ~ <time datetime={COFFEE_EVENT.end}>{formatDateShort(COFFEE_EVENT.end)}</time></dd>
				</div>
				<div>
					<dt>추첨 경품</dt>
					<dd>스타벅스 카페 아메리카노 T</dd>
				</div>
				<div>
					<dt>당첨 인원</dt>
					<dd>20명</dd>
				</div>
			</dl>
		</div>

		<div class="event-how">
			{#if ended}
				<h2>당첨 안내</h2>
				<p class="event-lede">당첨 여부는 회원 인증에 사용한 이메일에서 확인해 주세요.</p>
				<a class="other-events" href="/notice?tab=event">이벤트 목록 보기</a>
			{:else}
				<h2>참여 방법</h2>
				<ol>
					<li>
						<span class="step-number" aria-hidden="true">1</span>
						<div>
							<strong>참가한 대회의 리뷰 열기</strong>
							<p>대회 상세 페이지에서 회원 계정으로 리뷰 작성 버튼을 누릅니다.</p>
						</div>
					</li>
					<li>
						<span class="step-number" aria-hidden="true">2</span>
						<div>
							<strong>종목과 완주 시간 함께 입력</strong>
							<p>리뷰 폼에서 참가 종목과 실제 완주 시간을 입력하면 본인 기록도 함께 등록됩니다.</p>
						</div>
					</li>
				</ol>
				<p class="event-note">
					두 조건을 9월 30일까지 완료하면 회원당 1회 자동 응모됩니다. 이미 리뷰를 작성했다면
					해당 대회의 시즌 타임라인에서 완주 기록만 추가해 주세요.
				</p>
			{/if}
		</div>
	</section>

	{#if active}
		<iframe
			src="/coffee-coupon-event.html"
			title="스타벅스 카페 아메리카노 T 이벤트"
			style:height="{frameHeight}px"
			onload={(event) => syncHeight(event.currentTarget as HTMLIFrameElement)}
		></iframe>
	{/if}

	<section class="participation" aria-labelledby="participation-title">
		<div class="participation-copy">
			<h2 id="participation-title">{ended ? '내 계정에 남아 있는 기록' : '참여 현황을 확인하세요'}</h2>
			{#if ended}
				<p>현재 계정에 남아 있는 9월 이벤트 기간의 리뷰와 완주 기록만 표시합니다. 수정하거나 삭제한 기록은 빠질 수 있어 마감 당시의 응모 여부는 여기서 확인할 수 없습니다.</p>
			{:else}
				<p>참여 기간 중 등록한 리뷰와 같은 대회의 완주 기록을 기준으로 확인합니다.</p>
			{/if}
		</div>

		{#if participation}
			<div class="condition-list">
				<div class:done={participation.review.completed} class="condition">
					<span class="condition-mark" aria-hidden="true">
						{#if participation.review.completed}
							<svg viewBox="0 0 16 16"><path d="m3.5 8.2 3 3 6-6.4" /></svg>
						{:else}1{/if}
					</span>
					<div>
						<strong>대회 리뷰</strong>
						<span>{participation.review.completed ? `${participation.review.count}개 작성 완료` : '기간 내 작성한 리뷰 없음'}</span>
					</div>
				</div>
				<div class:done={participation.record.completed} class="condition">
					<span class="condition-mark" aria-hidden="true">
						{#if participation.record.completed}
							<svg viewBox="0 0 16 16"><path d="m3.5 8.2 3 3 6-6.4" /></svg>
						{:else}2{/if}
					</span>
					<div>
						<strong>대회 기록</strong>
						<span>{participation.record.completed ? `${participation.record.count}개 등록 완료` : '리뷰와 연결된 기록 없음'}</span>
					</div>
				</div>
				<p class:complete={participation.completed} class="result" role="status">
					{#if ended}
						{participation.completed ? '같은 대회의 리뷰와 완주 기록이 남아 있습니다.' : '현재 같은 대회의 리뷰와 완주 기록을 함께 찾을 수 없습니다.'}
					{:else if participation.completed}
						응모 조건을 모두 완료했습니다.
					{:else}
						참여 기간 안에 두 조건을 모두 완료하면 자동으로 응모됩니다.
					{/if}
				</p>
			</div>
		{:else if data.statusUnavailable}
			<p role="status">리뷰와 완주 기록을 불러오지 못했습니다. 잠시 후 다시 확인해 주세요.</p>
		{:else}
			<div class="login-prompt">
				<p>로그인하면 내 리뷰와 대회 기록을 바로 확인할 수 있습니다.</p>
				<SignInForm returnTo={COFFEE_EVENT.href}>
					<button type="submit" class="eh-btn eh-btn--signal eh-btn--md">로그인하고 확인하기</button>
				</SignInForm>
			</div>
		{/if}
	</section>

	<section class="event-comments eh-panel" aria-label="이벤트 공지 댓글">
		<CommentList
			comments={notice.comments || []}
			commentEndpoint={`/notices/${notice.id}/comments/`}
			commentCount={notice.commentCount}
		/>
	</section>
</div>

<style>
	.event-page {
		padding-block: var(--sp-5) var(--sp-12);
	}
	.event-comments { max-width: var(--container-max); margin: var(--sp-6) auto 0; padding: var(--sp-6); }

	.crumb {
		display: flex;
		align-items: center;
		gap: var(--sp-2);
		max-width: var(--container-max);
		margin: 0 auto var(--sp-4);
		color: var(--text-faint);
		font-size: 12px;
	}

	.crumb a {
		color: var(--text-muted);
		text-decoration: none;
	}

	.crumb a:hover {
		color: var(--text-strong);
		text-decoration: underline;
		text-underline-offset: 3px;
	}

	.event-overview {
		display: grid;
		grid-template-columns: minmax(0, 1.25fr) minmax(320px, 0.75fr);
		gap: var(--sp-6);
		max-width: var(--container-max);
		margin: 0 auto var(--sp-6);
		padding: var(--sp-6);
		border: var(--border-hair);
		border-radius: var(--r-panel);
		background: var(--surface-card);
	}
	.event-tags { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2); margin-bottom: var(--sp-3); }
	.event-tag {
		display: inline-flex; align-items: center; padding: 3px 8px; border-radius: var(--r-1);
		background: var(--paper-100); color: var(--text-muted); font-size: var(--text-xs); font-weight: 700;
	}
	.event-tag--kind { background: var(--info-bg); color: var(--info); }

	.event-overview h1 {
		margin: 0;
		color: var(--text-strong);
		font-size: var(--text-h1);
		letter-spacing: -0.045em;
		line-height: 1.08;
	}

	.event-lede {
		max-width: 46em;
		margin: var(--heading-gap) 0 0;
		color: var(--text-muted);
		font-size: 15px;
		line-height: 1.75;
	}

	.event-facts {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		margin: 28px 0 0;
		border-top: var(--border-hair);
	}

	.event-facts > div {
		padding: 16px 14px 0 0;
	}

	.event-facts dt {
		color: var(--text-faint);
		font-size: var(--text-xs);
		font-weight: 700;
	}

	.event-facts dd {
		margin: var(--value-gap) 0 0;
		color: var(--text-strong);
		font-family: var(--font-mono);
		font-size: 13px;
		font-weight: 650;
		line-height: 1.5;
	}

	.event-how {
		align-self: start;
		padding: var(--sp-5);
		background: var(--bg-section);
		border: var(--border-hair);
		border-radius: var(--r-2);
	}

	.event-how h2 {
		margin: 0;
		color: var(--text-strong);
		font-size: 18px;
		letter-spacing: -0.025em;
	}

	.other-events {
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		color: var(--text-accent);
		font-weight: 600;
		text-decoration: underline;
		text-underline-offset: 3px;
	}

	.event-how ol {
		margin: 14px 0 0;
		padding: 0;
		list-style: none;
		border-top: var(--border-hair);
	}

	.event-how li {
		display: grid;
		grid-template-columns: 30px 1fr;
		gap: 14px;
		padding: 16px 0;
		border-bottom: var(--border-hair);
	}

	.step-number {
		display: inline-flex;
		width: 26px;
		height: 26px;
		align-items: center;
		justify-content: center;
		border: 1px solid var(--ink-300);
		border-radius: 50%;
		color: var(--text-faint);
		font-family: var(--font-mono);
		font-size: var(--text-xs);
		font-weight: 800;
	}

	.event-how strong {
		display: block;
		color: var(--text-strong);
		font-size: 14px;
	}

	.event-how li p {
		margin: 4px 0 0;
		color: var(--text-muted);
		font-size: 13px;
		line-height: 1.55;
	}

	.event-note {
		margin: 14px 0 0;
		color: var(--text-accent);
		font-size: 12px;
		font-weight: 700;
		line-height: 1.55;
	}

	.participation {
		display: grid;
		grid-template-columns: minmax(0, 0.85fr) minmax(380px, 1.15fr);
		gap: var(--sp-6);
		max-width: var(--container-max);
		margin: var(--sp-6) auto 0;
		padding: var(--sp-6);
		border: var(--border-hair);
		border-radius: var(--r-panel);
		background: var(--surface-card);
	}

	.section-label {
		margin: 0;
		color: var(--text-muted);
		font-size: 12px;
		font-weight: 600;
	}

	.participation h2 {
		margin: 0;
		color: var(--text-strong);
		font-size: var(--text-h3);
		letter-spacing: -0.04em;
		line-height: 1.15;
	}

	.participation-copy > p:last-child {
		max-width: 34em;
		margin: 16px 0 0;
		color: var(--text-muted);
		font-size: 14px;
		line-height: 1.65;
	}

	.condition-list {
		border-top: var(--border-hair);
	}

	.condition {
		display: grid;
		grid-template-columns: 34px 1fr;
		gap: 14px;
		align-items: center;
		padding: 18px 0;
		border-bottom: var(--border-hair);
	}

	.condition-mark {
		display: inline-flex;
		width: 28px;
		height: 28px;
		align-items: center;
		justify-content: center;
		box-sizing: border-box;
		border: 1px solid var(--ink-300);
		border-radius: 50%;
		color: var(--text-faint);
		font-family: var(--font-mono);
		font-size: 12px;
		font-weight: 800;
		line-height: 1;
		font-variant-numeric: tabular-nums;
	}

	.condition-mark svg {
		display: block;
		width: 15px;
		height: 15px;
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	.condition.done .condition-mark {
		border-color: var(--positive);
		color: var(--positive);
		background: var(--positive-bg);
	}

	.condition strong {
		display: block;
		color: var(--text-strong);
		font-size: 15px;
	}

	.condition div span {
		margin-top: 3px;
		color: var(--text-muted);
		font-size: 13px;
	}

	.result {
		margin: 18px 0 0;
		color: var(--text-muted);
		font-size: 14px;
		font-weight: 650;
	}

	.result.complete {
		color: var(--positive);
	}

	.login-prompt {
		align-self: center;
		padding: var(--sp-5);
		background: var(--bg-section);
		border: var(--border-hair);
		border-radius: var(--r-2);
	}

	.login-prompt p {
		margin: 0 0 var(--sp-4);
		color: var(--text-muted);
		font-size: 14px;
	}

	.current {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	iframe {
		display: block;
		width: 100%;
		min-height: 900px;
		border: 0;
		background: white;
	}

	@media (max-width: 640px) {
		.event-page {
			padding-block: var(--sp-3) var(--sp-8);
		}

		.event-comments {
			padding: var(--sp-4);
		}


		.event-overview {
			grid-template-columns: 1fr;
			gap: var(--sp-8);
			margin: 0 0 var(--sp-5);
			padding: var(--sp-4);
		}

		.event-facts {
			grid-template-columns: 1fr;
		}

		.event-facts > div {
			display: grid;
			grid-template-columns: 90px 1fr;
			gap: 12px;
			padding: 12px 0;
			border-bottom: var(--border-hair);
		}

		.event-facts dd {
			margin: 0;
		}

		.participation {
			grid-template-columns: 1fr;
			margin: var(--sp-5) 0 0;
			padding: 24px 20px;
		}
	}

	@media (min-width: 641px) and (max-width: 900px) {
		.event-overview,
		.participation {
			grid-template-columns: 1fr;
		}
	}
</style>
