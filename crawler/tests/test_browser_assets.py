from playwright.sync_api import sync_playwright, Error
import pytest

from crawler import enrich


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Error:
            b = pw.chromium.launch(channel="chrome")
        yield b
        b.close()


@pytest.fixture
def page(browser):
    with browser.new_context(offline=True) as ctx:
        yield ctx.new_page()


def test_image_uses_document_base_and_real_lazy_source(page):
    page.set_content("""<base href="https://assets.example.org/events/2027/">
        <img alt="코스" width="500" height="400" data-src="../maps/a.png" src="blank.jpg">""")
    assert enrich._course_image_urls(page) == ["https://assets.example.org/events/maps/a.png"]


def test_external_image_from_verified_guide_goes_to_classifier(page, monkeypatch):
    page.set_content('<img alt="코스 지도" width="640" height="480" src="https://cdn.example.org/map.png">')
    reads = []
    monkeypatch.setattr(enrich, "_download_image", lambda url, ref: reads.append(url) or ("map.png", b"map", "image/png"))
    monkeypatch.setattr(enrich, "classify_image", lambda *_: "course")
    state = {"downloads": {}}
    enrich._classify_images(page, {"title": "대회", "raceDate": "2027-01-10", "identity": "x"},
                            {"course_images"}, state, {})
    assert reads == ["https://cdn.example.org/map.png"]
    assert state["downloads"]["course"][0][1] == b"map"



def test_course_maps_use_their_own_event_card_before_download(page, monkeypatch):
    page.set_content("""
        <base href="https://events.example/2024/uploads/">
        <a href="/old"><h3>2025.05.17 제2회 GO대관령 노르딕워킹 페스티벌</h3>
          <img alt="코스" width="500" height="400" src="nordic.jpg"></a>
        <article><h3>2027.01.30 새해 마라톤</h3>
          <img alt="코스" width="500" height="400" src="other.jpg"></article>
        <figure><img alt="코스" width="500" height="400" src="winter.jpg">
          <figcaption>2027.01.30 대관령 시리즈 겨울편</figcaption></figure>""")
    race = dict(title="2027 대관령 시리즈 겨울편", raceDate="2027-01-30", identity="winter")
    reads = []
    monkeypatch.setattr(enrich, "_page_image", lambda p, url: reads.append(url) or ("map.jpg", b"map", "image/jpeg"))
    monkeypatch.setattr(enrich, "classify_image", lambda *_: "course")
    state = {"downloads": {}}
    enrich._classify_images(page, race, {"course_images"}, state, {})
    assert reads == ["https://events.example/2024/uploads/winter.jpg"]
    assert len(state["downloads"]["course"]) == 1
    assert enrich._course_image_urls(page, race) == reads


def test_gift_card_keeps_its_own_label_and_cell_but_not_a_nested_organizer_notice(page, monkeypatch):
    page.set_content("""
        <base href="https://club.example/photos/">
        <table><tr><td>
          <table><tr><td>우리 트레일런 공통 완주품 안내</td></tr></table>
          <img src="gift.jpg" alt="완주기념품" width="440" height="400">
          <img src="other.jpg" alt="다른 마라톤 기념품" width="440" height="400">
        </td><td>
          <table><tr><td>기념품 안내</td></tr></table>
          <span>지난 마라톤</span><img src="past.jpg" alt="완주기념품" width="440" height="400">
        </td></tr></table>""")
    race = dict(title="2027 한강 트레일", raceDate="2027-04-12", identity="spring")
    reads = []
    monkeypatch.setattr(enrich, "_page_image", lambda p, url: reads.append(url) or ("gift.jpg", b"photo", "image/jpeg"))
    monkeypatch.setattr(enrich, "classify_image", lambda *_: "giveaway")
    enrich._classify_images(page, race, {"giveaway_images"}, {"downloads": {}}, {})
    assert reads == ["https://club.example/photos/gift.jpg"]


def test_block_private_destinations_on_every_hop(monkeypatch):
    from crawler import public_assets
    from types import SimpleNamespace
    calls = []
    def fetch(url, host, addr, headers, limit):
        calls.append(addr)
        return SimpleNamespace(status=302, headers={"location": "http://127.0.0.1/map.jpg"}, data=b"")
    monkeypatch.setattr(public_assets, "_fetch", fetch)
    assert enrich._download_image("https://8.8.8.8/path", "https://example.org") is None
    assert calls == ["8.8.8.8"]



def test_inline_canvas_and_css_and_same_origin_frame(page, monkeypatch):
    page.set_content("""<base href="https://cdn.example.org/photos/">
        <div style="background-image:url(../course.jpg);width:600px;height:400px">코스 지도</div>
        <iframe srcdoc='<img alt="기념품" src="gift.png" width=480 height=640>'></iframe>
        <canvas width="640" height="480" aria-label="코스 지도"></canvas>
        <img width="400" height="600" alt="코스" id="inline">
        <img width="400" height="600" alt="기념품" id="blob">
        <script>
          const c=document.querySelector("canvas");
          document.querySelector("#inline").src=c.toDataURL();
          c.toBlob(b=>document.querySelector("#blob").src=URL.createObjectURL(b))
        </script>""")
    page.wait_for_function("document.querySelector('#blob').src.startsWith('blob:')")
    candidates = enrich.image_candidates(page)
    urls = [i['src'] for i in candidates]
    assert 'https://cdn.example.org/course.jpg' in urls
    assert 'https://cdn.example.org/photos/gift.png' in urls
    assert sum(bool(i.get("inline")) for i in candidates) >= 3



def test_saved_fields_require_actual_changes_or_uploads():
    race = {"missing":["course_images", "distances", "giveaways"],"lockedFields":["giveaways"]}
    result = enrich.field_results(race, {"identity":"a","detailUrl":"https://example.org"}, {},
                                  {"changed":[],"pending":["distances"]})
    assert result == {"course_images":"NO_CANDIDATE", "distances":"PENDING_REVIEW", "giveaways":"LOCKED"}
    assert "SAVED" not in result.values()



def test_dynamic_nested_disclosures_and_non_link_tabs(page):
    page.route("https://club.example/**", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body="""
        <button aria-expanded="false" onclick="this.ariaExpanded='true';guide.hidden=false">메뉴 열기</button>
        <button aria-expanded="false" id="guide" hidden onclick="this.ariaExpanded='true';
             this.insertAdjacentHTML('afterend','<a href=/overview>대회요강</a>')">대회안내</button>
        <button role="tab" onclick="document.body.insertAdjacentHTML('beforeend','<a href=/map>코스도</a>')">코스 안내</button>
        <button onclick="document.body.innerHTML='신청완료'">참가신청</button>"""))
    page.goto("https://club.example/")
    urls = enrich._candidate_links(page, {"course_images"}, page.url, {"title":"마라톤","raceDate":"2027-03-01"})
    assert set(urls) == {"https://club.example/overview", "https://club.example/map"}
    assert "신청완료" not in page.inner_text("body")



def test_generic_poster_supplies_identity_and_categories(page, monkeypatch):
    from crawler import guides
    page.route("https://club.example/**", lambda r: r.fulfill(content_type="text/html;charset=utf-8", body="""
        <img src="https://cdn.example.org/guide.png" alt="대회 요강 포스터" width="800" height="1200">"""))
    race = {"officialUrl":"https://club.example/2027", "identity":"race", "title":"2027 봄 마라톤",
            "raceDate":"2027-03-01", "slug":"spring", "location":"서울시청", "sportLabel":"마라톤",
            "missing":["distances","giveaways"]}
    monkeypatch.setattr(enrich, "_download_image", lambda *_: ("guide.png",b"poster","image/png"))
    monkeypatch.setattr(guides, "read", lambda *_: guides.Guide(
        title=race["title"], date=race["raceDate"], venue="서울시청", start="09:00", gathering="08:00",
        entries=[dict(distance="5K", option="일반", price=25000, general=True,
                      gifts=["완주메달"], cutoff="1시간")]))
    data, _ = enrich.enrich_race(page, race, {})
    assert data["distances"][0]["fee"] == 25000
    assert data["giveaways"] == ["완주메달"]
    # A matching official edition and day can correct an old unverified venue.
    changed, _ = enrich.enrich_race(page, dict(race, location="광주시청"), {})
    assert changed["location"] == "서울시청"
    assert enrich.enrich_race(page, dict(race, raceDate="2027-03-02"), {}) == ({}, {})
    assert enrich.enrich_race(page, dict(race, location="광주시청", missing=["course_images"]), {}) == ({}, {})



def test_discover_linked_pdf_before_clicking_download(page, monkeypatch):
    from crawler import guides
    from crawler.public_assets import Asset
    from crawler import official_documents
    page.route("https://club.example/**", lambda r: r.fulfill(content_type="text/html; charset=utf-8",
               body='<a href="docs/info.pdf">대회 요강 PDF</a>'))
    race = {"officialUrl":"https://club.example/2027/", "identity":"race", "title":"봄 마라톤",
            "raceDate":"2027-03-01", "slug":"spring", "location":"서울시청", "sportLabel":"마라톤",
            "missing":["distances"]}
    monkeypatch.setattr(enrich, "read_public", lambda *a,**kw: Asset(b"%PDF-test",{"Content-Type":"application/pdf"}))
    monkeypatch.setattr(official_documents, "read_document", lambda *a: ("", (b"poster",)))
    monkeypatch.setattr(guides, "read", lambda *_: guides.Guide(
        title=race["title"], date=race["raceDate"], venue="서울시청", start=None, gathering=None,
        entries=[dict(distance="5K", option="일반", price=25000, general=True, gifts=[], cutoff=None)]))
    data, _ = enrich.enrich_race(page, race, {})
    assert data["detailUrl"] == "https://club.example/2027/docs/info.pdf"
    assert data["distances"][0]["fee"] == 25000



def test_named_kit_beats_banners_and_repeated_registration_cards(page, monkeypatch):
    page.set_content("""
        <base href="https://club.example/">
        <section>코스 기념품 참가신청
          <img src="runners.jpg" width="1280" height="800">
          <img src="crowd.jpg" width="1200" height="600">
        </section>
        <hr>
        <div>
          <img alt="스페셜 에디션 자켓 앞면과 뒷면" src="a.jpg" width="358" height="192">
          <img alt="티셔츠 앞면과 뒷면" src="b.jpg" width="358" height="198">
        </div>
        <section>하프 기념품 <img src="entry.png" width="246" height="272"></section>
        <section>10K 기념품 <img src="./entry.png" width="246" height="272"></section>
        <section>5K 기념품 <img src="/entry.png" width="246" height="272"></section>
        <img alt="코스 지도" src="route.jpg" width="320" height="200">
        <img alt="추첨 경품 자켓" src="prize.jpg" width="1200" height="1000">
        <hr>
        <figure><img src="ad.jpg" width="500" height="500"></figure>
    """)
    reads = []

    def download(url, _):
        name = url.rsplit("/", 1)[1]
        reads.append(name)
        return name, name.encode(), "image/jpeg"

    monkeypatch.setattr(enrich, "_download_image", download)
    kinds = {b"a.jpg": "giveaway", b"b.jpg": "giveaway", b"route.jpg": "course"}
    monkeypatch.setattr(enrich, "classify_image", lambda data, *_: kinds.get(data, "scenery"))
    state = {"downloads": {}}
    enrich._classify_images(page, {"title": "봄 마라톤", "raceDate": "2027-01-10", "identity": "kit"},
                            {"course_images", "giveaway_images"}, state, {})
    assert len(reads) == len(set(reads)) == 6
    assert reads.count("entry.png") == 1 and "prize.jpg" not in reads
    assert {r[0] for r in state["downloads"]["giveaway"]} == {"a.jpg", "b.jpg"}
    assert [r[0] for r in state["downloads"]["course"]] == ["route.jpg"]


def test_image_budget_is_per_source_and_classification_cache_is_reusable(monkeypatch):
    from unittest.mock import MagicMock
    page = MagicMock(url='https://example.org/')
    page.eval_on_selector_all.return_value=[dict(meta='course',context='',w=500,h=500,
                                               src=f'img{i}.jpg') for i in range(9)]
    monkeypatch.setattr(enrich, "_download_image", lambda u,r: ("img.jpg",u.encode(),"image/jpeg"))
    classify = MagicMock(return_value="course")
    monkeypatch.setattr(enrich, "classify_image", classify)
    race = dict(title='테스트', raceDate='2027-01-10',identity='event')
    cache = {}
    for _ in range(2):
        state = {"downloads":{}}
        enrich._classify_images(page, race, {"course_images"}, state, cache)
        assert len(state["downloads"]["course"]) == 6
    assert classify.call_count == 6



def test_html_options_use_explicit_conditions_not_local_discount(page, monkeypatch):
    from crawler import guides
    text = "대회명 봄 마라톤 대회일시 2027-03-01 장소 서울시청 참가비 5km 군민 15,000원 일반 25,000원"
    page.route("https://club.example/**", lambda r: r.fulfill(content_type="text/html;charset=utf-8",body=text))
    race = {"officialUrl":"https://club.example/", "identity":"race", "title":"봄 마라톤",
            "raceDate":"2027-03-01", "slug":"spring", "location":"서울시청", "sportLabel":"마라톤",
            "missing":["distances"]}
    monkeypatch.setattr(enrich, "extract_text", lambda *a: None)
    monkeypatch.setattr(guides,"read_text",lambda *_: guides.Guide(
        title="봄 마라톤", date=race["raceDate"], venue="서울시청", start=None, gathering=None,
        entries=[dict(distance="5km", option=n, price=p, general=g, gifts=[], cutoff=None)
                 for n,p,g in [("군민",15000,False),("일반",25000,True)]]))
    data, _ = enrich.enrich_race(page, race, {})
    assert data["distances"][0]["fee"] == 25000
    assert len(data["distances"][0]["feeOptions"]) == 2



def test_site_with_intermediate_menu_and_deadline_notice(page, monkeypatch):
    pages = {
        "/":'<a href="/info">대회 안내</a>',
        "/info":'<a href="/guide">대회요강</a>',
        "/guide":'대회명 봄 마라톤 대회일시 2027-03-01 장소 서울시청 <a href="/news">최종 접수 마감 안내</a>',
        "/news":"<h1>최종 접수 마감 안내</h1><p>참가 신청 최종 마감 2027년 2월 10일 오전 11시</p>"
    }
    from urllib.parse import urlsplit
    page.route("https://club.example/**", lambda r:r.fulfill(content_type="text/html;charset=utf-8",
               body=pages[urlsplit(r.request.url).path]))
    race = {"officialUrl":"https://club.example/", "identity":"race", "title":"봄 마라톤",
            "raceDate":"2027-03-01","slug":"spring","location":"서울시청","sportLabel":"마라톤",
            "missing":["course_images"]}
    data, _ = enrich.enrich_race(page, race, {})
    assert data["detailUrl"].endswith("/guide")
    assert data["registrationEnd"] == "2027-02-10"
    assert data["registrationEndTime"] == "11:00"



def test_tiny_decoration_is_not_an_image_read_failure(page, monkeypatch):
    from types import SimpleNamespace

    url = "https://cdn.example.org/card.webp"
    page.set_content(f'<img width="246" height="272" alt="기념품 접수" src="{url}">')
    page._race_images = {url: SimpleNamespace(headers={"content-type": "image/webp", "content-length": "3048"})}
    monkeypatch.setattr(enrich, "_download_image", lambda *_: None)
    report = {}
    enrich._classify_images(page, {}, {"giveaway_images", "course_images"},
                            {"report": report, "downloads": {}}, {})
    assert report == {}


def test_preparing_notice_is_distinct_from_failed_image(page,monkeypatch):
    page.set_content('<img width="500" height="450" alt="코스" src="https://cdn.example.org/x.png">')
    monkeypatch.setattr(enrich,"_download_image",lambda *args: None)
    report={}
    enrich._classify_images(page,{},{"course_images"},{"report":report, "downloads":{}}, {})
    assert report['course_images'] == 'IMAGE_DOWNLOAD_FAILED'
    from crawler import extraction_api
    waiting = extraction_api._RaceImage(
        kind="placeholder", has_map=False, has_route=False, edition_year=None, is_bib=False,
    )
    assert waiting.kind == "placeholder"



def test_browser_network_guard_blocks_internal_requests_and_form_posts():
    from crawler import public_assets
    assert not public_assets.browser_allowed("http://127.0.0.1/course.png", "GET")
    assert not public_assets.browser_allowed("http://[::1]/image", "GET")
    assert not public_assets.browser_allowed("https://8.8.8.8/apply", "POST")
    assert public_assets.browser_allowed("https://8.8.8.8/course.png", "GET")



def test_verified_event_uses_normalized_organizer_title_not_a_substring():
    from crawler import kma
    data = dict(nameKr="2027 머니투데이방송 3·1절 마라톤대회", startDate="2027-03-01", region="서울광장")
    race = dict(title="2027 머니투데이방송 삼일절 마라톤", raceDate="2027-03-01", location="서울 광장")
    assert kma.matches(race,data)
    assert not kma.matches(dict(race, title="2027 다른 마라톤"), data)



def test_fee_conditions_take_precedence_over_incorrect_model_flag():
    from crawler import guides

    guide = guides.Guide(title=None, date=None, venue=None, start=None, gathering=None, entries=[
        guides.Entry(distance="5km", option=label, price=fee, general=True, gifts=[], cutoff=None)
        for label, fee in [("군민 할인", 15000), ("일반", 25000)]
    ])
    row, = guides.prices(guide)
    assert row["fee"] == 25000
    assert [item["general"] for item in row["feeOptions"]] == [False, True]



def test_selectable_item_uses_organizer_souvenir_name_without_product_allowlist():
    from crawler import guides

    guide = guides.Guide(title=None, date=None, venue=None, start=None, gathering=None, entries=[
        guides.Entry(distance="10K", option="일반", price=70000, general=True, gifts=[], cutoff=None)
    ])
    offers = [
        {"distance": "10km", "name": name, "amount": amount, "souvenirs": [{"name": gift}]}
        for name, amount, gift in [
            ("일반", 70000, "메달"), ("러닝 모자", 50000, "러닝 모자-품절:XL"), ("군민 모자", 30000, "군민 모자"),
            ("특별 A", 10000, "양말"),
        ]
    ]
    row, = guides.prices(guide, offers)
    assert row["fee"] == 50000
    assert [item["general"] for item in row["feeOptions"]] == [True, True, False, False]


def test_hover_only_race_guide_discovered_without_clicking_or_entering_a_form(page):
    from crawler.navigation import expanded_links

    page.set_content("""
        <base href="https://race.example/">
        <header><ul>
          <li id="guide" onmouseenter="this.querySelector('div').innerHTML='<a href=/info/overview>대회요강</a>'"
              onclick="document.title='clicked'"><span>대회안내</span><div></div></li>
          <li><form><span onmouseenter="document.title='form'">대회정보</span></form></li>
        </ul></header>
        <a href="/info/overview">더보기</a>
        <a href="/community/faq">FAQ</a>""")
    items = expanded_links(page)
    assert any(item["text"] == "대회요강" and item["href"] == "https://race.example/info/overview" for item in items)
    assert not page.title()


def test_related_pages_may_omit_but_never_mix_registration_numbers():
    base = "https://example.org/event?csno=123&opp=456"
    shared = "https://example.org/info?csno=123"
    assert enrich._related_page(base, shared)
    assert enrich._related_page(shared, base)
    assert not enrich._related_page(base, shared + "&opp=789")
    assert not enrich._related_page(shared, base + "&opp=789")
    assert not enrich._related_page("https://example.org/", base + "&csno=321")
