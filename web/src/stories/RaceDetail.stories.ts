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
