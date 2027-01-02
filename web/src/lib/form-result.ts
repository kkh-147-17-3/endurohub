/**
 * For use:enhance callbacks. update() on a request error replaces the page with
 * the error screen and discards what was typed, so return a message instead.
 */
export async function updateUnlessError(result: { type: string }, update: () => Promise<void>): Promise<string> {
	if (result.type === 'error') return '요청을 처리하지 못했습니다. 입력한 내용은 그대로 있습니다. 잠시 후 다시 시도해 주세요.';
	await update();
	return '';
}
