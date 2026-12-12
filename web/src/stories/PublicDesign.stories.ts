import type { Meta, StoryObj } from '@storybook/sveltekit';
import { previewRoute } from './preview-navigation';
import { comparisonDate } from './fixtures';
import PublicDesignPreview from './PublicDesignPreview.svelte';

const meta = {
	title: '공개 화면/개편 시안',
	component: PublicDesignPreview,
	parameters: { layout: 'fullscreen' }
} satisfies Meta<typeof PublicDesignPreview>;

export default meta;
type Story = StoryObj<typeof meta>;

function publicRoute(path: string) {
	return previewRoute(path, null, comparisonDate.slice(0, 10));
}

export const YearSchedule: Story = {
	name: '연간 일정',
	args: { view: 'year' },
	parameters: publicRoute('/races/year/2026?month=all')
};

export const PaceCalculator: Story = {
	name: '간편 페이스 계산기',
	args: { view: 'pace' }
};

export const ToolsHub: Story = {
	name: '러닝 도구',
	args: { view: 'tools' },
	parameters: publicRoute('/tools')
};

export const PaceCalculatorPage: Story = {
	name: '페이스 계산기',
	args: { view: 'pace-page' },
	parameters: publicRoute('/tools/pace-calculator')
};

export const VdotCalculator: Story = {
	name: 'VDOT 계산기',
	args: { view: 'vdot' },
	parameters: publicRoute('/tools/vo2max')
};

export const RacePredictor: Story = {
	name: '대회 기록 예측',
	args: { view: 'predictor' },
	parameters: publicRoute('/tools/race-predictor')
};

export const TrainingPlan: Story = {
	name: '훈련 플랜',
	args: { view: 'plan' },
	parameters: publicRoute('/tools/training-plan')
};

export const RunningGlossary: Story = {
	name: '러닝 용어 사전',
	args: { view: 'glossary' },
	parameters: publicRoute('/running-terms')
};
