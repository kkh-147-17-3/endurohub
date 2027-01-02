# EnduroHub 월별 대회 대표 이미지

2027년 4월 [러닝 시안](race-schedule-cover-2027-04-minimal.png)을 공통 참조 이미지로 지정했다. 각 종목은 별도 에이전트가 내장 이미지 생성 도구로 러닝 시안을 한 번씩 편집했다. 한 종목의 결과를 다음 종목에 참조하지 않는다.

완성된 PNG는 2027년 4월에만 사용한다. 다른 달에는 글자 없는 배경을 생성한 뒤 `generate_blog`의 `--background`로 연월을 넣는다. 에이전트가 생성한 시안의 글자와 자동 조판한 Pretendard의 모양은 조금 다를 수 있다.

## 트레일러닝

```text
Use case: precise-object-edit
Image 1 is the exact edit target. Create its TRAIL RUNNING edition. Preserve its full 16:9 framing and exact existing centered two lines of white Korean lettering pixel for pixel, including weight, positions, widths, tracking and whitespace:
2027년 4월
개최 대회
Keep the same minimal, photorealistic composition, slate-blue and navy palette and pale peach dawn light on the right. Keep the sky and distant mountains. Change the water to a mountain valley of soft mist between receding layers of ridges. Replace the flat paved path with a natural rocky mountain ridge climbing gently toward the left. In the same spot as the original runner, x=78% and feet at y=82%, show one clearly defined, small dark side silhouette of a trail runner in a snug hydration vest with a compact pack, running uphill to the left mid-stride, naturally leaning into the climb over the rocks. Keep runner height at 13% of frame. Soft warm mist beyond the ridge silhouettes the athlete. Maintain quiet negative space. No extra people, no additional text, no icon, no graphics, no brand marks or borders.
```

## 사이클

```text
Use case: precise-object-edit
Image 1 is the exact edit target. Create its ROAD CYCLING edition. Preserve its full 16:9 framing and exact existing centered two lines of white Korean lettering pixel for pixel, including weight, positions, widths, tracking and whitespace:
2027년 4월
개최 대회
Keep the exact minimal, photorealistic composition, slate-blue and navy palette, sky, layered mountains, pale peach dawn light on the right, river reflections and flat riverside road. The only change is to replace the original runner with a single dark, sharply defined side silhouette of a helmeted road cyclist riding fast toward the left on a road racing bike. The rider is bent forward in a low aerodynamic position with both hands on the drop bars, legs in a realistic pedaling position, and both thin, perfectly round wheels in full side view on the ground. Keep the cyclist and bicycle small, centered at x=78% at lower right, wheels grounded at y=82%. Overall silhouette height 13% of frame. Maintain quiet negative space. No extra people, no additional text, no icon, no graphics, no brand marks or borders.
```

## 수영

```text
Use case: precise-object-edit. Image 1 is the exact edit target. Preserve the full 16:9 framing. Change only the foreground below the distant shoreline, in the bottom third, to make an open-water swimming edition of this exact sports calendar cover. Remove the runner, path and all foreground land and grass. Continue the same calm lake to the very bottom edge, with the original warm apricot dawn reflected on the right and deep navy blue water at left. At x=78%, y=80%, show a single very distinct dark side-profile silhouette of an adult open-water swimmer in a dark competition swimsuit, swim cap and goggles doing a freestyle front crawl toward the left. Capture a natural high bent elbow and relaxed hand in the air in the recovery phase, head turned sideways for a breath, body horizontal partly submerged, other arm extended underwater, a little sparkling spray, narrow wake trailing right. The athlete and wake span about 20% of the image width. Photorealistic, serene and uncluttered. Keep everything else exactly as in the input, including sky, layered mountain silhouettes, palette, lighting, negative space and the entire existing centered white Korean Gothic headline verbatim. The existing first line reads “2027년 4월” and the second line reads “개최 대회”. Preserve their precise letterforms, sizes, spacing, weights and placement. No other people, text, symbols, boats, buoys, logos or graphic elements.
```

## 철인3종

```text
Use case: precise-object-edit
Image 1 is the exact edit target. Make just one small local edit to this 16:9 Korean sports editorial cover: replace the small lone runner on the path at lower right with a single triathlete RUNNING ON FOOT alongside a triathlon time-trial bike, a classic swim-to-bike transition. Keep the runner's approximate height, same ground line and location (x=78%). Clean dark photoreal side silhouette facing left, wearing an aero helmet and sleeveless one-piece trisuit, arm stretched forward to guide the bicycle by the saddle with one hand. Both feet off the pedals and the legs visibly striding behind the bike. The upright, unmounted time-trial bicycle rolls slightly ahead to the left, two round wheels, deep rims, aero bars, minimal overlap with the legs so the running posture reads at thumbnail size. Maintain the same calm minimalist composition.
Preserve everything else exactly, including the original centered two-line white Korean type, unchanged letter shapes, spacing, size and placement, first line “2027년 4월”, second line “개최 대회”. Preserve the original misty navy mountains, warm dawn glow on the right, water reflection, path, framing, scale and negative space. No extra people, signs, lettering, racing infrastructure, branding, icons or decoration.
```
