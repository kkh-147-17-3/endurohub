/**
 * Detect if content contains HTML tags.
 */
function isHtml(content: string): boolean {
	return /<[a-z][\s\S]*>/i.test(content);
}

/**
 * Escape HTML special characters for safe rendering.
 */
export function escapeHtml(text: string): string {
	return text
		.replace(/&/g, '&amp;')
		.replace(/</g, '&lt;')
		.replace(/>/g, '&gt;')
		.replace(/"/g, '&quot;')
		.replace(/'/g, '&#039;');
}

/**
 * Strip all HTML tags from a string.
 */
export function stripHtml(html: string): string {
	return html.replace(/<[^>]*>/g, '');
}

export function postExcerpt(text: string): string {
	const cleaned = stripHtml(text).replace(/^\s*[-*]\s+/gm, '').replace(/\s+/g, ' ').trim();
	if (cleaned === 'ㅈㄱㄴ') return '본문 없음 (제목 질문)';
	return cleaned.length > 160 ? `${cleaned.slice(0, 160)}…` : cleaned;
}

/**
 * Format post content for rendering.
 * - HTML content: render as-is (already sanitized server-side)
 * - Plain text (legacy): escape HTML entities and convert newlines to <br>
 */
export function formatPostContent(content: string): string {
	if (!content) return '';
	const lines = content.trim().split(/\r?\n/);
	if (lines.every(line => /^\s*[-*]\s+/.test(line))) {
		return `<ul>${lines.map(line => `<li>${escapeHtml(line.replace(/^\s*[-*]\s+/, ''))}</li>`).join('')}</ul>`;
	}
	if (isHtml(content)) {
		return content;
	}
	return escapeHtml(content).replace(/\n/g, '<br>');
}
