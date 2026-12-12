import type { Meta, StoryObj } from '@storybook/sveltekit';
import type { AuthUser } from '$lib/types';
import type { LayoutData } from '../routes/$types';
import ErrorPreview from './ErrorPreview.svelte';

const meta = {
	id: 'public-errors',
	title: '공개 화면/오류 페이지',
	component: ErrorPreview,
	parameters: { layout: 'fullscreen' }
} satisfies Meta<typeof ErrorPreview>;

export default meta;
type Story = StoryObj<typeof meta>;

const member: AuthUser = {
	id: 1, email: 'runner@example.test', nickname: '테스트러너', profileImage: '',
	emailVerified: true, emailUpdatesOptIn: false, preferredSports: [], preferredRegions: [],
	onboardingCompleted: true, needsNickname: false, needsEmailVerification: false, needsOnboarding: false
};

function errorParameters(status: number, path: string, user: AuthUser | null = null) {
	const url = new URL(path, 'https://storybook.invalid');
	const race = url.pathname.startsWith('/races/');
	const page = {
		url, status, error: { message: '요청을 완료할 수 없습니다.' },
		params: race ? { slug: url.pathname.slice('/races/'.length) } : {},
		route: { id: race ? '/races/[slug]' : null }, state: {}, form: null,
		data: {
			appName: '엔듀로허브', appUrl: url.origin, currentYear: 2026, currentMonth: 12,
			isAdmin: false, user, popup: null, feedbackFormUrl: '', googleAnalyticsId: '',
			kakaoJsKey: '', naverMapClientId: ''
		} satisfies LayoutData
	};
	return {
		sveltekit_experimental: {
			stores: { page, navigating: null, updated: false },
			state: { page }
		}
	};
}

export const NotFound: Story = {
	name: '404 · 없는 페이지', parameters: errorParameters(404, '/missing-public-page')
};
export const RaceNotFound: Story = {
	name: '404 · 찾을 수 없는 대회',
	parameters: errorParameters(404, '/races/missing-race?calendar=%2Fcalendar%3Fmonth%3D11%26day%3D7')
};
export const SignInRequired: Story = {
	name: '401 · 로그인 필요', parameters: errorParameters(401, '/races/fixture-401')
};
export const Forbidden: Story = {
	name: '403 · 접근 권한 필요', parameters: errorParameters(403, '/races/fixture-403', member)
};
export const RateLimited: Story = {
	name: '429 · 요청 횟수 초과', parameters: errorParameters(429, '/races/fixture-429')
};
export const ServerError: Story = {
	name: '500 · 일시적인 오류', parameters: errorParameters(500, '/races/fixture-500')
};
export const Unavailable: Story = {
	name: '503 · 서비스 이용 불가', parameters: errorParameters(503, '/races/fixture-503')
};
export const BadRequest: Story = {
	name: '400 · 요청 오류', parameters: errorParameters(400, '/races/fixture-400')
};
