<script lang="ts">
	import currentComponents from '$lib/styles/eh-components.css?raw';
	import type { AuthUser } from '$lib/types';
	import { member } from './fixtures';
	import AuthShell from '../routes/auth/+layout.svelte';
	import Login from '../routes/auth/login/+page.svelte';
	import Callback from '../routes/auth/[provider]/callback/+page.svelte';
	import Onboarding from '../routes/auth/onboarding/+page.svelte';

	type View = 'login' | 'login-error' | 'callback' | 'email' | 'code-error'
		| 'nickname' | 'nickname-error' | 'sports' | 'regions' | 'records' | 'complete';

	interface Props {
		view: View;
	}

	let { view }: Props = $props();

	const layoutData = {
		appName: '엔듀로허브',
		appUrl: 'https://storybook.invalid',
		currentYear: 2026,
		currentMonth: 11,
		kakaoJsKey: '',
		naverMapClientId: '',
		googleAnalyticsId: '',
		feedbackFormUrl: '',
		isAdmin: false,
		user: null,
		popup: null
	};
	const profile: AuthUser = {
		...member,
		nickname: '한강러너',
		preferredSports: ['running'],
		preferredRegions: ['서울'],
		onboardingCompleted: false,
		needsOnboarding: true
	};

	const startStep = $derived(
		view === 'nickname' || view === 'nickname-error' ? 1
			: view === 'sports' ? 2 : view === 'regions' ? 3 : view === 'records' ? 4 : view === 'complete' ? 5 : 0
	);
	const onboarding = $derived({
		...layoutData,
		startStep,
		user: startStep === 0 ? null
			: startStep === 1 ? { ...profile, nickname: view === 'nickname-error' ? '한강러너' : '', needsNickname: true }
				: profile,
		pendingEmail: profile.email,
		returnTo: '/calendar', race: null
	});
</script>

{@html `<style data-public-preview>${currentComponents}</style>`}

<AuthShell>
	{#if view === 'login' || view === 'login-error'}
		<Login data={{ ...layoutData, returnTo: '/calendar', race: null }} form={view === 'login-error' ? { error: '소셜 계정에 연결할 수 없습니다. 다시 시도해 주세요.' } : null} />
	{:else if view === 'callback'}
		<Callback data={{ ...layoutData, error: '소셜 로그인이 취소되었습니다.', returnTo: '/calendar', providerName: '카카오', retryHref: '/auth/login?next=%2Fcalendar' }} />
	{:else}
		<Onboarding data={onboarding} form={
			view === 'nickname-error' ? { action: 'setNickname', nicknameErrors: { nickname: ['이미 사용 중인 닉네임입니다.'] } }
				: view === 'code-error' ? { action: 'verifyEmail', verifyErrors: { code: ['인증 코드가 일치하지 않습니다.'] } }
					: null
		} />
	{/if}
</AuthShell>
