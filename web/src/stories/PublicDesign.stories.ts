import type { Meta, StoryObj } from '@storybook/sveltekit';
import { page } from '$app/state';
import PublicDesignPreview from './PublicDesignPreview.svelte';

const meta = {
	title: '공개 화면/개편 시안',
	component: PublicDesignPreview,
	parameters: { layout: 'fullscreen' }
} satisfies Meta<typeof PublicDesignPreview>;

export default meta;
type Story = StoryObj<typeof meta>;

export const YearSchedule: Story = {
	name: '연간 일정',
	args: { view: 'year' },
	parameters: {
		sveltekit_experimental: {
			state: { page: { url: new URL('https://storybook.invalid/races/year/2026?month=all') } },
			navigation: {
				goto: async (url: string | URL) => {
					Object.assign(page, { url: new URL(url, page.url) });
				}
			}
		}
	}
};

export const PaceCalculator: Story = {
	name: '페이스 계산기',
	args: { view: 'pace' }
};
