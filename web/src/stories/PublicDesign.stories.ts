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
	name: '간편 페이스 계산기',
	args: { view: 'pace' }
};

function toolRoute(pathname: string) {
	return { sveltekit_experimental: { state: { page: { url: new URL(pathname, 'https://storybook.invalid') } } } };
}

export const ToolsHub: Story = {
	name: '러닝 도구',
	args: { view: 'tools' },
	parameters: toolRoute('/tools')
};

export const PaceCalculatorPage: Story = {
	name: '페이스 계산기',
	args: { view: 'pace-page' },
	parameters: toolRoute('/tools/pace-calculator')
};

export const VdotCalculator: Story = {
	name: 'VDOT 계산기',
	args: { view: 'vdot' },
	parameters: toolRoute('/tools/vo2max')
};

export const RacePredictor: Story = {
	name: '대회 기록 예측',
	args: { view: 'predictor' },
	parameters: toolRoute('/tools/race-predictor')
};

export const TrainingPlan: Story = {
	name: '훈련 플랜',
	args: { view: 'plan' },
	parameters: toolRoute('/tools/training-plan')
};

export const RunningGlossary: Story = {
	name: '러닝 용어 사전',
	args: { view: 'glossary' },
	parameters: toolRoute('/running-terms')
};
