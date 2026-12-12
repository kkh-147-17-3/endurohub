export type Notice = { message: string; tone: 'success' | 'error' };
export const noticeEvent = 'endurohub:notice';

export function notify(message: string, tone: Notice['tone'] = 'success') {
	window.dispatchEvent(new CustomEvent<Notice>(noticeEvent, { detail: { message, tone } }));
}

export async function copyWithNotice(url: string, success = '링크가 복사되었습니다.') {
	try {
		await navigator.clipboard.writeText(url);
		notify(success);
		return true;
	} catch {
		notify('링크를 복사하지 못했습니다. 주소창에서 복사해 주세요.', 'error');
		return false;
	}
}
