import type { Meta, StoryObj } from '@storybook/sveltekit';
import CapsulePreview from './CapsulePreview.svelte';
import { member, referenceDate } from './capsule-fixtures';
import { previewRoute } from './preview-navigation';
import { usePreviewClock } from '../../.storybook/freeze-clock';

const meta = {
	id: 'capsule-tabs',
	title: '공개 화면/캡슐형 탭',
	component: CapsulePreview,
	parameters: { layout: 'fullscreen' },
	beforeEach: () => usePreviewClock(referenceDate + 'T03:00:00Z')
} satisfies Meta<typeof CapsulePreview>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Tools: Story = { name: '러닝 도구', parameters: previewRoute('/tools/pace-calculator') };
export const Calendar: Story = { name: '캘린더 보기', parameters: previewRoute('/calendar?year=2026&month=12&day=13') };
export const RaceDetail: Story = { name: '대회 상세 정보', parameters: previewRoute('/races/winter-han-river-half') };
export const Year: Story = { name: '연간 일정 기간', parameters: previewRoute('/races/year/2026?month=all') };
export const Notices: Story = { name: '공지사항 분류', parameters: previewRoute('/notice') };
export const Training: Story = { name: '훈련 플랜 기준', parameters: previewRoute('/tools/training-plan', member) };

export const MobileMenu: Story = {
	name: '모바일 하단 메뉴',
	parameters: {
		...previewRoute('/notice'),
		viewport: { options: { phone: { name: '모바일 390px', styles: { width: '390px', height: '844px' } } } }
	},
	globals: { viewport: { value: 'phone', isRotated: false } }
};
