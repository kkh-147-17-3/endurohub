from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


FONT = Path(__file__).resolve().parent.parent / 'fonts' / 'Pretendard-Bold.otf'
SIZE = (1536, 864)
SCENES = {
    'running': (
        'An exceptionally spare wide shot across a still river. A single tiny runner in dark side-profile '
        'silhouette, about 12% of frame height, at the lower right on a thin, plain riverside path. '
        'Two soft bands of distant navy hills fading into mist and a faint peach glow off to the right. '
        'Smooth water, low contrast, no visible sun, buildings, trees, flowers, grass or foreground clutter.'
    ),
    'trail_running': (
        'Extreme wide landscape view deep in a vast misty cedar forest. Towering vertical trunks, '
        'deep green haze and a narrow forest trail climbing along the far left edge, rim-lit by a shaft of dawn light. '
        'A small distant trail runner in a hydration vest seen from behind, entirely in the lower left, '
        'centered 15% from the left edge, full body just 20% of frame height, feet 80% down the frame. '
        'Keep the runner and sunbeams within the leftmost fifth. The middle is uninterrupted dark forest mist. '
        'No open skyline or close-up.'
    ),
    'cycling': (
        'High oblique drone view of a helmeted road cyclist leaning into a sweeping S-bend at upper right. '
        'Charcoal asphalt, a thin white edge line and a long shadow in low sunlight. No horizon.'
    ),
    'swimming': (
        'Wide aerial photograph looking straight down at a lap pool. Deep navy water fills the entire frame. '
        'Two thin dark blue horizontal lane ropes close to the top and bottom edges. '
        'One tiny distant freestyle swimmer moving right in the lower left, body length just 20% of frame width, '
        'from 17% to 37% across, 79% down from the top. Keep the entire swimmer, arms, spray and short wake '
        'below the 70% line. The middle half of the frame is completely empty calm dark water, free of glare.'
    ),
    'triathlon': (
        'Very wide elevated coastal landscape looking down at a triathlon swim exit from far away. '
        'An expanse of deep teal sea, a single small orange race buoy at upper right, a thin diagonal line '
        'of surf along the bottom edge. No sky or horizon. A distant triathlete in a black wetsuit, coral cap '
        'and goggles runs out of the shallows onto wet sand in the lower left. Full body from head to feet '
        'just 30% of frame height, centered 14% from the left, feet 84% down the frame. '
        'Keep the athlete and splashes entirely within the leftmost fifth. Only dark water in the center.'
    ),
}


def monthly_cover_prompt(month: int, sports: list[str]) -> str:
    season = ('winter', 'spring', 'summer', 'autumn')[month % 12 // 3]
    scene = next((SCENES[s] for s in sports if s in SCENES), SCENES['running'])
    return (
        f'Minimalist 16:9 editorial sports photograph in Korea, quiet {season} dawn. '
        f'{scene} '
        'One athlete, muted cool tones with subtle warm natural light. '
        'Use generous negative space and broad simple shapes. Keep the center dark with very little detail. '
        'No other people, collage, event signage, text, logos, watermarks or overlays.'
    )


def render_monthly_cover(background: bytes, year: int, month: int, output: Path) -> None:
    """Typeset the schedule date independently of the image provider."""
    try:
        with Image.open(BytesIO(background)) as source:
            photo = ImageOps.fit(ImageOps.exif_transpose(source).convert('RGB'), SIZE, Image.Resampling.LANCZOS)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError('대표 이미지 배경을 읽을 수 없습니다.') from exc

    # Keep the title inside the central square, including two-digit months.
    width, height = SIZE
    cover = Image.blend(photo, Image.new('RGB', SIZE, '#071422'), 0.23)
    draw = ImageDraw.Draw(cover)
    date = f'{year}년 {month}월'
    font = ImageFont.truetype(FONT, 144)
    if font.getlength(date) > width * 0.48:
        font = font.font_variant(size=int(144 * width * 0.48 / font.getlength(date)))
    subtitle = ImageFont.truetype(FONT, 92)
    lines = [(date, font, 2), ('개최 대회', subtitle, 1)]
    # Measure the visible letterforms so month length doesn't change the line gap.
    gap = 22
    boxes = [draw.textbbox((0, 0), label, font=face, stroke_width=stroke) for label, face, stroke in lines]
    y = (height - sum(bottom - top for _, top, _, bottom in boxes) - gap) // 2
    for (label, face, stroke), (left, top, right, bottom) in zip(lines, boxes):
        position = ((width - right - left) // 2, y - top)
        draw.text(position, label, font=face, fill='white', stroke_width=stroke)
        y += bottom - top + gap
    output.parent.mkdir(parents=True, exist_ok=True)
    cover.save(output, quality=90)
