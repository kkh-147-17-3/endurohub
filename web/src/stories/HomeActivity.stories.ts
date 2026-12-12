import type { Meta, StoryObj } from '@storybook/sveltekit';
import { usePreviewClock } from '../../.storybook/freeze-clock';
import CapsulePreview from './CapsulePreview.svelte';
import { referenceDate } from './capsule-fixtures';
import { records, reviews } from './fixtures';
import { homeActivityScenarios } from './home-activity-fixtures';
import { previewRoute } from './preview-navigation';

const meta = {
	id: 'home-activity',
	title: '공개 화면/홈 후기와 완주 기록',
	component: CapsulePreview,
	parameters: { layout: 'fullscreen', ...previewRoute('/#recent-reviews') },
	beforeEach: () => usePreviewClock(referenceDate + 'T03:00:00Z')
} satisfies Meta<typeof CapsulePreview>;

export default meta;
type Story = StoryObj<typeof meta>;

const { emptyActivity, extendedActivity, populatedActivity, recordsOnlyActivity } = homeActivityScenarios({
	recentReviews: reviews, recentRecords: records
});

export const Populated: Story = { name: '기본', args: { activity: populatedActivity } };
export const More: Story = { name: '더보기', args: { activity: extendedActivity } };
export const Empty: Story = { name: '후기와 기록이 없는 경우', args: { activity: emptyActivity } };
export const RecordsOnly: Story = { name: '기록만 있는 경우', args: { activity: recordsOnlyActivity } };
