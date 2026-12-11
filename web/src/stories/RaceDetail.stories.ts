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
