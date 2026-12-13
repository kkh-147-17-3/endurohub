import { planText, type PaceCard } from './race-pace';

const brand = '엔듀로허브';
const font = '"Pretendard Variable", Pretendard, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", system-ui, sans-serif';
export const imageName = 'endurohub-race-plan.png';

function loadIllustration(): Promise<HTMLImageElement | null> {
	return new Promise(resolve => {
		const image = new Image();
		// Slow or unavailable artwork must not block exporting the actual results.
		const timeout = setTimeout(() => resolve(null), 1200);
		image.onload = () => { clearTimeout(timeout); resolve(image); };
		image.onerror = () => { clearTimeout(timeout); resolve(null); };
		image.src = '/images/tools/running.svg';
	});
}

// Wrap supporting copy before choosing the canvas height. The last word can be
// a long Korean compound or a number and its unit, so keep each word together.
function lines(ctx: CanvasRenderingContext2D, text: string, width: number): string[] {
	const result: string[] = [];
	for (const word of text.trim().split(/\s+/)) {
		if (!word) continue;
		const last = result.at(-1);
		if (last && ctx.measureText(last + ' ' + word).width <= width) {
			result[result.length - 1] = last + ' ' + word;
		} else result.push(word);
	}
	return result;
}

export async function resultPng(card: PaceCard): Promise<Blob> {
	const image = await loadIllustration();
	const canvas = document.createElement('canvas');
	const ctx = canvas.getContext('2d');
	if (!ctx) throw new Error('Canvas unavailable');

	const width = 600, pad = 34, right = width - pad, inside = width - 2 * pad;
	const accent = '#9bf0b4';
	const white = '#f6fff9', muted = '#c5dcd5', rule = '#32534a';
	const rowHeight = 54;
	ctx.font = `700 23px ${font}`;
	const title = lines(ctx, card.race, inside);
	ctx.font = `500 19px ${font}`;
	const selected = card.rows[card.highlight];
	const details = [card.course, '목표 ' + card.goal, card.start && '출발 ' + card.start, selected && card.pace + '/km'];
	const caption = lines(ctx, details.filter(Boolean).join(' '), inside);
	const heroTop = 95 + title.length * 32;
	const tableTop = heroTop + 206 + caption.length * 29;
	const tableBottom = tableTop + rowHeight * card.rows.length;
	const height = tableBottom + 72;

	// A fixed 2x scale keeps all exports sharp, including those from 1x displays.
	canvas.width = width * 2;
	canvas.height = height * 2;
	ctx.scale(2, 2);
	ctx.textBaseline = 'middle';
	const background = ctx.createLinearGradient(0, 0, width, height);
	background.addColorStop(0, '#0c3029');
	background.addColorStop(1, '#061d1a');
	ctx.fillStyle = background;
	ctx.fillRect(0, 0, width, height);

	const write = (text: string, x: number, y: number, max: number, size: number, weight: number, color: string, align: 'left' | 'right' = 'left') => {
		ctx.font = `${weight} ${size}px ${font}`;
		const measured = ctx.measureText(text).width;
		if (measured > max) ctx.font = `${weight} ${Math.max(16, Math.floor(size * max / measured))}px ${font}`;
		ctx.textAlign = align;
		ctx.fillStyle = color;
		ctx.fillText(text, x, y, max);
	};
	const line = (y: number) => {
		ctx.fillStyle = rule;
		ctx.fillRect(pad, y, inside, 1);
	};

	write(brand, pad, 46, 126, 21, 800, accent);
	write(card.date, right, 46, inside - 146, 21, 700, white, 'right');
	line(81);
	title.forEach((text, i) => write(text, pad, 112 + i * 32, inside, 23, 700, white));
	if (image) ctx.drawImage(image, 358, heroTop + 3, 224, 140);
	const heroWidth = image ? 310 : inside;
	write(selected ? selected.label + ' 응원 지점' + (selected.expected ? ' 예상 시각' : ' 누적 시간') : '목표 페이스 / km',
		pad, heroTop + 36, heroWidth, 20, 600, muted);
	write(selected ? selected.expected || selected.elapsed : card.pace, pad, heroTop + 90, heroWidth, 57, 800, accent);
	caption.forEach((text, i) => write(text, pad, heroTop + 163 + i * 29, inside, 19, 500, white));

	const middle = card.start ? pad + 268 : right;
	write('지점', pad, tableTop - 25, 130, 17, 600, muted);
	write('누적 시간', middle, tableTop - 25, 145, 17, 600, muted, 'right');
	if (card.start) write('예상 통과 시각', right, tableTop - 25, 230, 17, 600, muted, 'right');
	card.rows.forEach(({ label, elapsed, expected }, index) => {
		const y = tableTop + rowHeight * index;
		const mid = y + rowHeight / 2;
		const active = index === card.highlight;
		if (active) {
			ctx.fillStyle = '#15483b';
			ctx.fillRect(pad - 12, y, inside + 24, rowHeight);
		}
		line(y);
		write((active ? '★ ' : '') + label, pad, mid, 126, 20, 600, active ? accent : muted);
		write(elapsed, middle, mid, 140, 22, 600, white, 'right');
		if (expected) write(expected, right, mid, 234, 22, 700, active ? accent : white, 'right');
	});
	line(tableBottom);
	write('일정한 페이스를 가정한 예상치입니다.', pad, tableBottom + 31, inside, 17, 500, muted);

	return new Promise((resolve, reject) => {
		canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('PNG encoding failed')), 'image/png');
	});
}

type SharePlatform = Partial<Pick<Navigator, 'share' | 'canShare' | 'clipboard'>>;

export function supportsImageShare(platform: SharePlatform = navigator): boolean {
	if (!platform.share || !platform.canShare || typeof File === 'undefined') return false;
	try {
		return platform.canShare({ files: [new File([], 'endurohub.png', { type: 'image/png' })] });
	} catch {
		return false;
	}
}

export async function shareResult(card: PaceCard, png?: Blob, platform: SharePlatform = navigator) {
	const text = planText(card);
	try {
		if (platform.share) {
			// Do not await rendering first. Mobile browsers may expire transient
			// user activation before asynchronous canvas encoding has finished.
			if (png && typeof File !== 'undefined') {
				const files = [new File([png], imageName, { type: 'image/png' })];
				if (platform.canShare?.({ files })) {
					await platform.share({ files });
					return 'shared';
				}
			}
			if (!platform.canShare || platform.canShare({ text })) {
				await platform.share({ text });
				return 'shared';
			}
		}
		if (!platform.clipboard?.writeText) return 'manual';
		await platform.clipboard.writeText(text);
		return 'copied';
	} catch (error) {
		// Cancelling the system share sheet must never copy or share anything else.
		return error instanceof Error && error.name === 'AbortError' ? 'cancelled' : 'manual';
	}
}
