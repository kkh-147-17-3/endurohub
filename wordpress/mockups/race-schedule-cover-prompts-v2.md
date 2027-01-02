# EnduroHub 월별 대회 대표 이미지 2차 시안

러닝은 기존 시안을 유지한다. 나머지 네 종목은 에이전트가 내장 이미지 생성 도구에 각각 독립적인 프롬프트를 입력해 생성했다. 기존 이미지는 입력하지 않았다. 공통 요소는 차분한 색감과 여백, 두 줄 제목이다.

이 파일의 프롬프트는 2027년 4월 시안용이다. 완성된 이미지는 `--cover`로 지정한다. `generate_blog`의 자동 생성에서는 글자 없는 배경을 요청한 뒤 대상 연월과 ‘개최 대회’를 Pretendard로 넣는다.

## 트레일러닝

```text
Use case: photorealistic-natural
Generate a new premium sports editorial cover, full bleed wide 16:9 photograph. Deep inside a misty Korean cedar forest in April, no sky. Tall straight tree trunks rise out of frame. Muted dark teal-green woods, deep soft haze, a narrow diagonal shaft of warm dawn light filtering in from the upper left through the trees over a tiny earthy trail climbing uphill on the left. A single distant but clearly defined trail runner wearing a close-fitting hydration vest and shorts, seen from behind running up the path in a natural mid-stride pose, rim-lit on the left at x=18%, feet around y=78%, 19% of image height. Center is deliberately very simple dark atmospheric negative space. Quiet, low saturation, authentic photographic detail, cinematic light and restrained natural color grading. No horizon, no view of mountain ridges, no sky, river or water, no other people.
Overlay exactly these two lines of white Korean typography, preserving spaces:
2027년 4월
개최 대회
Set the two lines as a single center-aligned group at the exact center x=50% y=50%. Top line “2027년 4월” large, modern Pretendard ExtraBold Gothic sans-serif, spanning 43% of the full image width. Second line “개최 대회” in Pretendard Bold Korean sans-serif at 57% of the top line's font size. Gap between lines one quarter of the height of the top line's letters. Precise crisp solid white. No quotation marks, no other text, icons, branding, logos, lines, frames, text boxes or ornaments.
```

## 수영

```text
Use case: photorealistic-natural. Wide 16:9 magazine cover. From a high drone, looking vertically down at a deep navy blue swimming pool, an expansive quiet plane of water fills the whole frame. One distant, SMALL swimmer in the lower-left quadrant with a short white wake. Athlete must take up only one fifth of the width, from x=24% to x=44%, centered at y=78%. Adult athlete with plain unmarked swim cap, goggles and dark racing suit, doing front crawl heading to the right. Tiny glints on the ripples, beautiful photographic detail and a very subtle warm dawn reflection at upper right. Two simple thin dark blue lane dividers run horizontally close to the top and bottom edges at 6% and 94% of height, all central water is quiet and clear dark blue, no glare. No land, sky, other swimmers, graphics or logos. Understated premium sports photography, generous negative space.
In the exact center place this two-line pure white Korean headline:
2027년 4월
개최 대회
First line in Pretendard ExtraBold Korean Gothic, span 43% of the frame width. Second line in Pretendard Bold at 57% font size. Center the type block at x=50% y=50%, centered alignment, small comfortable line gap. No other text or marks. Keep the swimmer small, well below the headline.
```

## 철인3종

```text
Use case: ads-marketing
Minimalist sports magazine cover, wide 16:9 photograph. At dawn, viewed from a moderately elevated angle, looking down at a dark teal ocean and a single breaking wave washing diagonally across the bottom of the image on a sliver of wet sand. A tiny orange triangular race buoy catches first light far away at the upper right. No sky or horizon. Rich open dark water and generous quiet space.
Left side at 16 percent of canvas width, one full-body adult triathlete running through shallow surf out of an open-water swim, facing slightly to the right and toward camera, arms swinging, legs clearly separated in mid-stride and small silvery splashes below the knees. Black wetsuit, coral swim cap, goggles. Medium-long shot of this athlete, head level with the middle of the title and feet close to bottom at the surf line, athlete occupies approximately one third of image height. Full silhouette visible entirely to the left of all text.
Large pure white center-aligned Korean type centered on the canvas x=50%, y=50%, two lines only:
2027년 4월
개최 대회
First line “2027년 4월” in Pretendard ExtraBold modern Korean Gothic sans serif occupying 43% of image width. Second line “개최 대회” directly beneath, Pretendard Bold at 57% of first line font size. No other text, no logos or decorative elements. No bicycles, no helmets, no mountains, no roads, no riverside, no extra people.
```

## 사이클

```text
Use case: photorealistic-natural
Generate a new premium minimal road cycling editorial cover, a full bleed wide 16:9 high-angle drone photograph looking steeply down on a mountain road in Korea. A striking broad diagonal S-curve of dark gray asphalt sweeps from bottom left toward top right, simple clean white edge lines hugging the outside of the curves. Frame quite close so the center is a large expanse of uncluttered dark smooth tarmac. A single clearly visible road cyclist in an off-white helmet, muted warm-toned jersey and dark cycling shorts leans gracefully through the curve on a thin-wheeled drop-bar racing bicycle in the upper-right at x=82%, y=26%, bicycle length approximately 12% of the full frame width. Low warm dawn sunlight rakes across this bend and casts an elegant long shadow of the bicycle and rider onto the road. Restrained dark forest foliage at the very edges only, muted low saturation, deep charcoal and soft golden natural light, crisp photographic realism. No horizon, no mountain panorama, no sky, no water, no center stripe, no vehicles, no other people or signage.
Overlay exactly these two lines of white Korean typography, preserving spaces:
2027년 4월
개최 대회
Set the two lines as a single center-aligned group at the exact center x=50% y=50%. Top line “2027년 4월” large, modern Pretendard ExtraBold Gothic sans-serif, spanning 43% of the full image width. Second line “개최 대회” in Pretendard Bold Korean sans-serif at 57% of the top line's font size. Gap between lines one quarter of the height of the top line's letters. Precise crisp solid white. No quotation marks, no other text, icons, branding, logos, frames, text boxes or ornaments.
```
