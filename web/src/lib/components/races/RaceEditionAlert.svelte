<script lang="ts">
	import { page } from '$app/state';
	import { clientApiFetch, ClientApiError } from '$lib/api.client';
	import { loginHref } from '$lib/auth-return';
	import { raceCanonicalPath } from '$lib/seo/race-url';
	import { Button } from '$lib/components/eh';

	interface Props {
		slug: string;
		subscribed: boolean;
		editionStatus: 'waiting' | 'announced' | 'paused';
		onlogin: (event: MouseEvent) => void;
	}

	let { slug, subscribed, editionStatus, onlogin }: Props = $props();

	let saved = $state<boolean | null>(null);
	let busy = $state(false);
	let failure = $state('');
	const active = $derived(saved ?? subscribed);
	const user = $derived(page.data.user);

	async function change() {
		if (busy) return;
		busy = true;
		failure = '';
		const next = !active;
		try {
			const result = await clientApiFetch<{ subscribed: boolean }>(
				`${raceCanonicalPath(slug)}/edition-alert/`, { method: next ? 'PUT' : 'DELETE' },
			);
			if (result.subscribed !== next) throw new Error('Unexpected subscription response');
			saved = next;
		} catch (error) {
			failure = error instanceof ClientApiError ? error.message : '알림을 변경하지 못했습니다. 잠시 후 다시 시도해 주세요.';
		} finally {
			busy = false;
		}
	}
</script>

<div id="edition-alert">
	{#if active && user}
		<Button variant="secondary" disabled={busy} onclick={change}>다음 회차 알림 해지</Button>
	{:else if editionStatus === 'waiting'}
		{#if !user}
			<Button variant="secondary" href={loginHref(`${page.url.pathname}#edition-alert`)} onclick={onlogin}>다음 회차 알림 받기</Button>
		{:else if !user.emailVerified || !user.email}
			<Button variant="secondary" href="/auth/onboarding">이메일 인증 후 알림 신청</Button>
		{:else if !user.emailUpdatesOptIn}
			<Button variant="secondary" href="/mypage#email-settings">이메일 수신 설정</Button>
		{:else}
			<Button variant="secondary" disabled={busy} onclick={change}>다음 회차 알림 받기</Button>
		{/if}
	{/if}
	<p role="status">
		{#if busy}
			알림을 변경하고 있습니다.
		{:else if saved === false}
			다음 회차 알림을 해지했습니다.
		{:else if user && !user.emailUpdatesOptIn}
			{active ? '전체 이메일 수신이 꺼져 있어 알림이 중단됐습니다.' : '전체 이메일 수신에 동의한 뒤 이 대회의 알림을 신청하세요.'}
		{:else if active && editionStatus === 'paused'}
			대회 상태가 변경되어 알림 발송이 중단됐습니다.
		{:else if active && editionStatus === 'announced'}
			다음 회차가 확인됐습니다. 오전 9시에 이메일로 한 번 알려드립니다.
		{:else if editionStatus === 'waiting'}
			{active ? '알림 신청 완료. ' : ''}다음 회차가 확인되면 오전 9시에 이메일로 한 번 알려드립니다.
		{/if}
	</p>
	{#if failure}<p role="alert">{failure}</p>{/if}
</div>

<style>
	#edition-alert {
		display: flex; align-items: center; flex-wrap: wrap; gap: var(--sp-2) var(--sp-3);
		scroll-margin-top: calc(var(--header-height) + var(--sp-4)); margin-top: var(--sp-2);
	}
	#edition-alert :global(.eh-btn) { min-width: var(--archive-action-width); min-height: 46px; padding-inline: 12px; }
	p { flex: 1 1 210px; font-size: 13px; color: var(--text-muted); word-break: keep-all; text-wrap: pretty; }
	p[role="alert"] { flex-basis: 100%; color: var(--danger); }
</style>
