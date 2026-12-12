import type { Meta, StoryObj } from '@storybook/sveltekit';
import { tick } from 'svelte';
import OverlayPreview from './OverlayPreview.svelte';
import { member, referenceDate } from './capsule-fixtures';
import { previewRoute } from './preview-navigation';
import { usePreviewClock } from '../../.storybook/freeze-clock';

const meta = {
	id: 'overlays',
	title: '디자인 시스템/모달과 팝오버',
	component: OverlayPreview,
	parameters: {
		layout: 'fullscreen',
		viewport: { options: {
			phone: { name: '모바일 390px', styles: { width: '390px', height: '844px' } },
			small: { name: '소형 320px', styles: { width: '320px', height: '568px' } },
			landscape: { name: '가로 740px', styles: { width: '740px', height: '360px' } }
		} }
	},
	beforeEach: () => usePreviewClock(referenceDate + 'T03:00:00Z')
} satisfies Meta<typeof OverlayPreview>;

export default meta;
type Story = StoryObj<typeof meta>;
const race = '/races/winter-han-river-half';
const post = '/posts/1';
const annual = '/races/year/2026?month=all';
const editor = '/posts/create';
const manage = '[aria-label="게시글 관리"]';
const dialog = 'dialog:modal';
const menu = '[role="menu"]';

// Open the real controls so each example also exercises keyboard focus and dismissal.
function opened(name: string, path: string, steps: string[], expected = dialog, args: Story['args'] = {}): Story {
	return {
		name, args, parameters: previewRoute(path, member),
		async play({ canvasElement, canvas }) {
			await tick();
			if (path === editor) await canvas.findByTitle('링크', {}, { timeout: 15000 });
			for (const step of steps) {
				const trigger = step.startsWith('text=')
					? Array.from(canvasElement.querySelectorAll('button')).find(el => el.textContent?.trim() === step.slice(5))
					: canvasElement.querySelector<HTMLElement>(step);
				if (!trigger) throw new Error(`${name} 열기 실패 (${step})`);
				trigger.scrollIntoView({ block: 'center', behavior: 'instant' });
				trigger.focus({ preventScroll: true });
				trigger.click();
				await tick();
			}
			const panel = canvasElement.querySelector<HTMLElement>(expected);
			if (!panel || !panel.getClientRects().length) throw new Error(`${name} 화면을 확인해 주세요.`);
			if (panel.matches(dialog) && !panel.contains(document.activeElement)) throw new Error(`${name} 초점 이탈`);
		}
	};
}

export const Filter = opened('연간 대회 필터', annual, ['.filter-button']);
export const MobileMenu = {
	...opened('전체 메뉴', annual, ['.eh-tabbar__item[aria-haspopup="dialog"]']),
	globals: { viewport: { value: 'phone', isRotated: false } }
};
export const Account = opened('계정 메뉴', annual, ['.eh-user .v-avatar'], menu);
export const Event = opened('이벤트 안내', '/', []);
export const RaceShare = opened('대회 공유', race, ['.rd-reg__act[aria-haspopup="dialog"]']);
export const RaceImage = opened('대회 이미지', race, ['.rd-map-btn']);
export const Review = opened('참가자 리뷰', race, ['text=리뷰 작성하기']);
export const ReviewDetails = opened('리뷰 추가 정보', race, ['text=리뷰 작성하기', '.review-extra']);
export const Record = opened('완주 기록 등록', '/timeline', ['text=기록 입력']);
export const RecordEdit = opened('완주 기록 수정', '/timeline', ['text=기록 수정']);
export const RecordDelete = opened('완주 기록 삭제', '/timeline', ['text=기록 수정', '.log-delete'], 'dialog:modal:has(.eh-btn--danger)');
export const PostMenu = opened('게시글 관리 메뉴', post, [manage], menu);
export const PostEdit = opened('게시글 수정 확인', post, [manage, '[role="menuitem"]']);
export const PostDelete = opened('게시글 삭제 확인', post, [manage, '.eh-menu__danger']);
export const OwnerDelete = opened('내 게시글 삭제', post, [manage, '.eh-menu__danger'], dialog, { owner: true });
export const CommentDelete = opened('댓글 삭제', post, ['.comments .action-btn.danger']);
export const ReplyDelete = opened('내 답글 삭제', post, ['.replies .action-btn.danger']);
export const PostShare = opened('게시글 공유', post, ['.action-btn[aria-label="공유하기"]']);
export const PostImage = opened('첨부 이미지', post, ['.image-tile']);
export const Link = opened('링크 편집', editor, ['[title="링크"]'], '.link-panel');
export const TextColor = opened('텍스트 색상', editor, ['[title="텍스트 색상"]'], '.color-panel');
export const Highlight = opened('하이라이트', editor, ['[title="하이라이트"]'], '.color-panel');
export const RaceTags = opened('대회 검색', editor, ['[aria-label="대회 검색"]'], '.race-results');
export const Copied = opened('복사 완료', post, ['text=알림 다시 보기'], '[role="status"] p', { notice: 'success' });
export const CopyError = opened('복사 실패', post, ['text=알림 다시 보기'], '[role="status"] p', { notice: 'error' });
export const AdminUnlock = opened('관리자 보호 해제', '/admin/races/sample', ['.lock-badge']);
export const AdminDelete = opened('관리자 이미지 삭제', '/admin/races/sample', ['.del']);
