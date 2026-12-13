import type { Meta, StoryObj } from '@storybook/sveltekit';
import type { Race } from '$lib/types';
import CapsulePreview from './CapsulePreview.svelte';
import { comparisonDate, races } from './fixtures';
import { previewRoute } from './preview-navigation';
import { usePreviewClock } from '../../.storybook/freeze-clock';

const today = comparisonDate.slice(0, 10);
const trail = races.find(race => race.sport === 'trail_running')!;
const extra: Race[] = [
	{ ...trail, id: 301, slug: 'yangpyeong', title: '양평 가을 트레일런', raceDate: '2026-11-08' },
	{ ...trail, id: 302, slug: 'jirisan', title: '지리산 능선 달리기', region: '전남',
		raceDate: '2026-11-21', raceEndDate: '2026-11-22' },
	{ ...trail, id: 303, slug: 'gangneung', title: '강릉 바다숲 트레일', region: '강원', raceDate: '2026-11-28' },
	{ ...trail, id: 304, slug: 'seoul', title: '서울 겨울 산길 달리기', region: '서울',
		raceDate: '2027-01-03', scheduleUnderReview: true }
];

const meta = {
	id: 'public-sport-landing',
	title: '공개 화면/종목별 대회',
	component: CapsulePreview,
	parameters: { layout: 'fullscreen' },
	beforeEach: () => usePreviewClock(comparisonDate),
	args: { toolDate: today, sportRaces: [...races, ...extra] }
} satisfies Meta<typeof CapsulePreview>;

export default meta;
type Story = StoryObj<typeof meta>;
const route = (path: string) => previewRoute(path, null, today);

export const TrailRunning: Story = { name: '트레일러닝', parameters: route('/trail-running') };
export const Running: Story = { name: '마라톤', parameters: route('/running') };
export const Swimming: Story = { name: '수영', parameters: route('/swimming') };
export const Cycling: Story = { name: '자전거', parameters: route('/cycling') };
export const Triathlon: Story = { name: '철인3종', parameters: route('/triathlon') };
export const Empty: Story = {
	name: '예정 대회가 없는 경우', parameters: route('/swimming'),
	args: { sportRaces: races.map(race => race.sport === 'swimming' ? {
		...race, raceDate: '2026-10-10', status: 'finished', statusLabel: '종료', isRegistrationOpen: false
	} : race) }
};
