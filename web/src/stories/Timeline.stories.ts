import type { Meta, StoryObj } from '@storybook/sveltekit';
import { tick } from 'svelte';
import { usePreviewClock } from '../../.storybook/freeze-clock';
import CapsulePreview from './CapsulePreview.svelte';
import { member } from './fixtures';
import { previewRoute } from './preview-navigation';
import { timelineRaces, timelineToday } from './timeline-fixtures';

const meta = {
	id: 'public-timeline',
	title: '공개 화면/시즌 타임라인',
	component: CapsulePreview,
	parameters: {
		layout: 'fullscreen',
		viewport: { options: { phone: { name: '모바일 390px', styles: { width: '390px', height: '844px' } } } }
	},
	beforeEach: () => usePreviewClock(timelineToday + 'T03:00:00Z'),
	args: { toolDate: timelineToday, sportRaces: timelineRaces }
} satisfies Meta<typeof CapsulePreview>;

export default meta;
type Story = StoryObj<typeof meta>;
const route = (path = '/timeline') => previewRoute(path, member, timelineToday);

const unsaved = timelineRaces.map(race => ({ ...race, isFavorited: false }));

export const Guest: Story = {
	name: '로그인 전', parameters: previewRoute('/timeline', null, timelineToday),
	args: { sportRaces: unsaved }
};
export const Member: Story = { name: '내 시즌', parameters: route() };
export const Mobile: Story = {
	name: '내 시즌 모바일', parameters: route(), globals: { viewport: { value: 'phone', isRotated: false } }
};
export const Empty: Story = { name: '저장한 대회 없음', parameters: route(), args: { seasonScenario: 'empty', sportRaces: unsaved } };
export const Unavailable: Story = {
	name: '불러오기 실패 후 재시도', parameters: route(), args: { seasonScenario: 'unavailable' }
};
export const PreviousYear: Story = { name: '지난 시즌', parameters: route('/timeline?year=2025') };
export const NextYear: Story = { name: '다음 시즌', parameters: route('/timeline?year=2027') };

function openEditor(name: string): Story {
	return {
		parameters: route(),
		async play({ canvasElement }) {
			await tick();
			const trigger = Array.from(canvasElement.querySelectorAll('button'))
				.find(button => button.textContent?.trim() === name);
			if (!trigger) throw new Error(name + ' 버튼을 찾을 수 없습니다.');
			trigger.scrollIntoView({ block: 'center', behavior: 'instant' });
			trigger.focus({ preventScroll: true });
			trigger.click();
			await tick();
			if (!canvasElement.querySelector('dialog:modal form')) throw new Error(name + ' 화면을 열지 못했습니다.');
		}
	};
}

export const Record: Story = { ...openEditor('기록 입력'), name: '기록 입력' };
export const EditRecord: Story = { ...openEditor('기록 수정'), name: '기록 수정' };
