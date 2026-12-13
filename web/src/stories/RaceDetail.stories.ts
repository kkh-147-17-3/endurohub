import type { Meta, StoryObj } from '@storybook/sveltekit';
import { page } from '$app/state';
import RaceDetailPreview from './RaceDetailPreview.svelte';
import { races } from './fixtures';

const meta = {
	id: 'public-race-detail',
	title: '공개 화면/대회 상세',
	component: RaceDetailPreview,
	parameters: {
		layout: 'fullscreen',
		sveltekit_experimental: {
			state: { page: { url: new URL(races[0].url, 'https://storybook.invalid'), data: {} } },
			navigation: {
				afterNavigate: { from: null, type: 'enter' },
				goto: async (url: string | URL) => {
					Object.assign(page, { url: new URL(url, page.url) });
				}
			}
		}
	}
} satisfies Meta<typeof RaceDetailPreview>;

export default meta;
type Story = StoryObj<typeof meta>;

export const ReviewsAndRecords: Story = {
	name: '참가자 리뷰와 회원 완주 기록'
};

export const EmptyCommunity: Story = {
	name: '리뷰와 완주 기록이 없는 경우',
	args: { empty: true }
};

export const CourseGuide: Story = {
	name: '종목별 참가 안내',
	args: {
		courses: [
			{ name: '하프', distanceMeter: 21097.5, fee: 55000, startTime: '08:00:00', cutoff: '2시간 30분' },
			{ name: '10K', distanceMeter: 10000, fee: 40000, startTime: '08:15', cutoff: '1시간 30분' },
			{ name: '5km 건강 달리기', distanceMeter: 5000, fee: 30000, startTime: '08:30' },
			{ name: '가족 걷기', distanceMeter: 3000, fee: 0, startTime: '09:00' }
		]
	},
	play: ({ canvasElement }) => {
		canvasElement.querySelector('#courses')?.scrollIntoView({ block: 'center' });
	}
};

const nextYear = new Date().getFullYear() + 1;
const nextEdition = {
	...races[0], id: 21, slug: 'han-river-next', title: nextYear + ' 한강 가을 하프 마라톤',
	raceDate: nextYear + '-11-05', registrationEnd: nextYear + '-10-15', daysUntilRegistrationEnd: null
};

export const OpenEdition: Story = {
	name: '다음 회차 접수 중',
	args: { nextEdition }
};

export const ClosedEdition: Story = {
	name: '다음 회차 마감과 인근 대회',
	args: {
		nextEdition: { ...nextEdition, status: 'registration_closed', isRegistrationOpen: false, statusLabel: '접수 마감' },
		nearbyRaces: ['도심 달빛 하프 마라톤', '한강 나눔 달리기', '평화의 공원 하프 마라톤'].map((title, i) => ({
			...nextEdition, id: 22 + i, title, slug: 'nearby-' + i,
			raceDate: nextYear + '-11-' + (12 + i * 7), registrationEnd: nextYear + '-10-' + (14 + i)
		}))
	}
};
