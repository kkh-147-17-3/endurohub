"""Run explicitly with Django's test settings and the crawler dependencies.

Each case starts a fresh browser at the URL returned by the target API. The
control observations are posted unchanged. Variants exercise review states in
the isolated database, without changing the documents or the model's answers.
"""
from copy import deepcopy
from datetime import date
import json
from unittest.mock import patch

import pytest
from django.db import connection
from django.test import Client
from django.utils import timezone
from djangorestframework_camel_case.util import underscoreize

from crawler.tests.identity_replay import FIXTURES, RACES, Replay, replay_browser
from crawler.tests.kma_replay import DATA as KMA, replay_kma
from races.constants import SPORT_LABELS
from races.listing_cache import invalidate_listings
from races.models import Race
from races.services.marathon_crawler import MarathonCrawlerService

SNAPSHOT = json.loads((FIXTURES / "fees.json").read_text(encoding="utf8"))
PRICES = {"21.0975km": 50000, "10km": 50000, "5km": 50000}
ADMIN = "/api/v1/admin/races/"
PUBLIC = "/api/v1/races/"


class FeeReplay(Replay):
    def read(self, digest):
        self.seen.add(digest)
        return super().read(digest)


class Run:
    def __init__(self, number, live, prepare=None):
        source = SNAPSHOT["races"][number]
        seed = underscoreize(deepcopy(source["registered"]))
        label = seed.pop("sport_label")
        sport = next(code for code, name in SPORT_LABELS.items() if name == label)
        for field in ("course", "giveaway"):
            seed[field + "_images"] = [f"https://example.invalid/{field}/{i}.png"
                                        for i in range(source[field + "Images"])]
        if prepare:
            prepare({r["name"]: r for r in seed["distances"]})
        self.race = race = Race.objects.create(
            sport=sport, region="충북" if number == "725" else "서울", source="crawl", external_id=number,
            source_url=f"http://www.roadrun.co.kr/schedule/view.php?no={number}", **seed,
        )
        race.refresh_from_db()
        self.client = Client(HTTP_AUTHORIZATION="Bearer local-fixture", HTTP_USER_AGENT="EnduroHub replay crawler")
        self.pending = race.pending_changes.filter(status="pending", field_name="distances")
        target, = self.client.get(ADMIN + "enrich-targets/", {
            "version": 2, "schedule": 1, "ids": number,
        }).json()["targets"]
        registered = KMA["races"][number] if number == "725" else RACES[number]
        assert target["officialUrl"] == race.official_url == registered["officialUrl"]
        assert target["id"] == race.pk == int(number)
        fields = target.pop("missing")
        assert "distances" in fields
        with replay_browser() as bundle:
            if number == "725":
                self.payload, _, pages, calls = replay_kma(
                    bundle[0], dict(target, missing=fields), live=live, expected_poster=source["guideChecksum"],
                )
                assert self.payload["identity"] == target["identity"]
                assert "Guide" in calls and self.payload["detailUrl"] in pages[1:]
                assert {r["name"]: r["fee"] for r in self.payload["distances"]} == {**PRICES, "5km": 35000}
                print(f"race={number} localDocuments={len(set(pages))} live={live} calls={calls}")
                return
            session = FeeReplay(*bundle, live=live)
            session.seen = set()
            self.payload, _ = session.crawl(number, fields=fields, **target)
        assert not session.errors and not session.missing and not session.undiscovered
        assert session.pages[0] == race.official_url
        assert self.payload.get("detailUrl") in session.pages[1:]
        assert source["guideChecksum"] in session.seen and "Guide" in session.calls
        assert self.payload["identity"] == target["identity"]
        assert {r["name"]: r.get("fee") for r in self.payload["distances"]} == PRICES
        for row in self.payload["distances"]:
            option, = row["feeOptions"]
            assert option["general"] and option["price"] == 50000
            assert option["name"] in {"일반", "기본"}
            assert any("티셔츠" in g for g in option["giveaways"])
            assert any("메달" in g for g in option["giveaways"])
        if race.schedule_under_review:
            assert self.payload.get("corroboratingUrl") in session.pages[1:]
            assert session.calls.count("Guide") >= 2
        print(f"race={number} localDocuments={len(set(session.pages))} live={live} calls={session.calls}")

    def seed_review(self, proposed):
        """The previous merger stored disputed confirmations with a name only."""
        before = self.race.distances
        dispute = [a["name"] for a, b in zip(before, proposed) if a != b]
        assert dispute and len(before) == len(proposed)
        info = {"identity": self.payload["identity"], "url": self.payload["detailUrl"]}
        proposal = self.race.pending_changes.create(
            source="organizer", field_name="distances", organizer_data=info,
            old_value=json.dumps(before, ensure_ascii=False), new_value=json.dumps(proposed, ensure_ascii=False),
        )
        self.race.official_evidence = {
            **info, "snapshot": before, "proposal": proposal.pk, "disputed": dispute,
            "courses": [{"name": r["name"]} if r["name"] in dispute else r for r in before],
        }
        if self.race.schedule_under_review:
            self.race.official_evidence.update(
                corroborating_url=self.payload["corroboratingUrl"], registration_end=str(self.race.registration_end),
                registration_end_time="12:00",
            )
        self.race.save(update_fields=["official_evidence"])
        return proposal

    def submit(self):
        response = self.client.post(ADMIN + self.race.slug + "/enrichment/", self.payload,
                                    content_type="application/json")
        assert response.status_code == 200, response.content
        self.race.refresh_from_db()
        return response.json()

    def check_public(self, prices=PRICES):
        race = self.race
        detail = self.client.get(PUBLIC + race.slug + "/").json()["race"]
        listing, = self.client.get(PUBLIC, {"name": race.title}).json()["results"]
        annual, = self.client.get(PUBLIC + f"year/{race.race_date.year}/").json()["races"][str(race.race_date.month)]
        for view, result in (("detail", detail), ("list", listing), ("year", annual)):
            assert result["slug"] == race.slug
            assert {r["name"]: r.get("fee") for r in result["distances"]} == prices, view
            assert {r["distance"]: int(r["fee"]) for r in result["entryFee"] or []} == {
                name: fee for name, fee in prices.items() if fee
            }
        if race.schedule_under_review:
            assert detail["scheduleUnderReview"]
            proof = detail["officialConfirmation"]
            assert {r["name"]: r.get("fee") for r in proof["courses"]} == prices
            assert proof["corroboratingUrl"] == self.payload["corroboratingUrl"]
            assert proof["registrationEndTime"] == "12:00"
        for rows in [detail["distances"], listing["distances"], annual["distances"],
                     detail.get("officialConfirmation", {}).get("courses", [])]:
            for row in rows:
                if prices[row["name"]] is None:
                    assert not row.get("feeOptions")
                else:
                    saved = next(c for c in race.distances if c["name"] == row["name"])
                    assert row["feeOptions"] == saved["fee_options"]
        return detail


@pytest.fixture
def crawl(transactional_db, pytestconfig, settings):
    # Real commits are needed to exercise the listing cache's on_commit hook.
    assert connection.vendor == "sqlite" and connection.is_in_memory_db()
    settings.ADMIN_SECRET = "local-fixture"
    invalidate_listings()
    with patch.object(timezone, "localdate", return_value=date.fromisoformat(SNAPSHOT["checked"])):
        yield lambda number, prepare=None: Run(number, pytestconfig.getoption("--live-ai"), prepare)
    invalidate_listings()


@pytest.mark.parametrize("number", ["794", "812"], ids=["01-yeouido", "02-seoul-spring"])
def test_public_fees_from_registered_root(crawl, number):
    run = crawl(number)
    stored = deepcopy(run.race.distances)
    observed = {row["name"]: row["feeOptions"][0] for row in run.payload["distances"]}
    # A missing brand is a real gift discrepancy. It must be reviewed even
    # when the single general price is unchanged. The whole proposal is checked.
    expected = deepcopy(stored)
    for row in expected:
        option, = row["fee_options"]
        reading = observed[row["name"]]
        if option["giveaways"] != reading["giveaways"]:
            row["fee_options"] = [reading]
    for_review = expected != stored
    proposal_id = None
    for _ in range(2):
        run.submit()
        assert run.race.distances == stored
        run.check_public()
        if for_review:
            change = run.pending.get()
            assert json.loads(change.old_value) == stored
            assert json.loads(change.new_value) == expected
            assert proposal_id is None or proposal_id == change.pk
            proposal_id = change.pk
        else:
            assert not run.pending.exists()
    print(f"race={number} giftReview={for_review} prices={PRICES}")


def test_03_unlabelled_official_fee_keeps_existing_default_label(crawl):
    run = crawl("794")
    # Make the label the sole difference, even if this reading spells a brand differently.
    observed = {row["name"]: row["feeOptions"][0] for row in run.payload["distances"]}
    for row in run.race.distances:
        option = observed[row["name"]]
        assert option["name"] == "일반"
        row["fee_options"] = [dict(option, name="기본")]
    run.race.save()
    run.submit()
    detail = run.check_public()
    assert all(row["feeOptions"][0]["name"] == "기본" for row in detail["distances"])
    assert not run.pending.exists()


def test_04_historic_alias_review_and_unrelated_roadrun_proposals(crawl):
    run = crawl("812")
    race = run.race
    before = deepcopy(race.distances)
    proposal = deepcopy(before)
    for row in proposal:
        row["fee_options"][0]["name"] = "기본"
    change = run.seed_review(proposal)
    history = (change.old_value, change.new_value, change.organizer_data)
    for field in ("title", "official_url"):
        race.pending_changes.create(field_name=field, source="roadrun", old_value=getattr(race, field),
                                    new_value=getattr(race, field) + "2")
    roadrun = race.pending_changes.filter(source="roadrun", status="pending").order_by("pk")
    original = list(roadrun.values("pk", "field_name", "old_value", "new_value"))
    for _ in range(2):
        run.submit()
        run.check_public()
    change.refresh_from_db()
    assert (change.status, change.reviewed_by) == ("superseded", "system")
    assert history == (change.old_value, change.new_value, change.organizer_data)
    assert not change.approve("stale")
    service = MarathonCrawlerService()
    service.save_detailed_race(dict(
        external_id=race.external_id, source_url=race.source_url, official_url=race.official_url,
        title=race.title, race_date=race.race_date, location=race.location, region=race.region,
        distances=service.parse_distances("하프,10km,5km"),
    ))
    race.refresh_from_db()
    assert race.distances == before and race.schedule_under_review
    assert not run.pending.exists()
    assert list(roadrun.values("pk", "field_name", "old_value", "new_value")) == original
    run.check_public()


def test_05_default_label_and_different_gifts_keep_review(crawl):
    def different_gift(rows):
        option, = rows["5km"]["fee_options"]
        option.update(name="기본", giveaways=["티셔츠", "메달"])

    run = crawl("812", different_gift)
    run.submit()
    change = run.pending.get()
    new = next(row for row in json.loads(change.new_value) if row["name"] == "5km")
    assert new["fee"] == 50000 and new["fee_options"][0]["giveaways"] != ["티셔츠", "메달"]
    run.submit()
    assert run.pending.get().new_value == change.new_value
    run.check_public()


def test_06_mixed_historic_increase_waits_for_explicit_approval(crawl):
    run = crawl("812")
    proposed = deepcopy(run.race.distances)
    rows = {r["name"]: r for r in proposed}
    rows["21.0975km"]["fee_options"][0]["name"] = "기본"
    rows["5km"]["fee"] = rows["5km"]["fee_options"][0]["price"] = 55000
    change = run.seed_review(proposed)
    run.submit()
    assert run.pending.get().new_value == change.new_value
    run.check_public()
    assert change.approve("reviewer")
    run.race.refresh_from_db()
    run.check_public({**PRICES, "5km": 55000})


def test_07_lower_price_is_reviewed_without_replacing_last_published_fee(crawl):
    def prior_rate(rows):
        rows["5km"]["fee"] = rows["5km"]["fee_options"][0]["price"] = 55000

    run = crawl("794", prior_rate)
    for _ in range(2):
        run.submit()
        run.check_public({**PRICES, "5km": 55000})
    change = run.pending.get()
    assert next(row["fee"] for row in json.loads(change.new_value) if row["name"] == "5km") == 50000
    assert change.reject("reviewer")
    run.race.refresh_from_db()
    run.check_public({**PRICES, "5km": 55000})


def test_08_changed_eligibility_hides_only_affected_course(crawl):
    run = crawl("812")
    proposed = deepcopy(run.race.distances)
    row = next(r for r in proposed if r["name"] == "5km")
    row["fee_options"][0].update(name="군민", general=False)
    change = run.seed_review(proposed)
    run.submit()
    assert run.pending.get().new_value == change.new_value
    run.check_public({**PRICES, "5km": None})


def test_09_multi_price_review_and_changed_product_are_separate(crawl):
    run = crawl("725")
    # Match the actual extracted product labels. Simulate two independent
    # historical differences, without rewriting the price table or AI output.
    actual = {r["name"]: underscoreize(deepcopy(r)) for r in run.payload["distances"]}
    for name in ("21.0975km", "10km"):
        options = actual[name]["fee_options"]
        assert {o["price"] for o in options if o["general"]} == {50000, 99000}
        shoe = next(o for o in options if o["price"] == 99000)
        if name == "10km":
            shoe["price"] = 109000
        else:
            shoe["name"] = "기존 배낭 패키지"
    run.race.distances = list(actual.values())
    run.race.save()
    run.submit()
    proposal = {r["name"]: r for r in json.loads(run.pending.get().new_value)}
    assert {o["price"] for o in proposal["10km"]["fee_options"]} == {50000, 99000}
    detail = run.check_public({"21.0975km": None, "10km": 50000, "5km": 35000})
    row = next(r for r in detail["distances"] if r["name"] == "10km")
    assert {o["price"] for o in row["feeOptions"]} == {50000, 109000}


def test_10_open_conflicting_official_sources_override_generic_label_match(crawl):
    run = crawl("794")
    race = run.race
    ticket = race.pending_changes.create(
        source="organizer", field_name="organizer_notices",
        organizer_data={"identity": run.payload["identity"], "fee_conflicts": ["5km"]},
        new_value=json.dumps(["5km 50,000원 / 55,000원"]),
    )
    race.official_evidence = {
        "identity": run.payload["identity"], "url": run.payload["detailUrl"], "snapshot": race.distances,
        "fee_review": {"proposal": ticket.pk, "disputed": ["5km"]},
    }
    race.save(update_fields=["official_evidence"])
    run.submit()
    run.check_public({**PRICES, "5km": None})
    ticket.refresh_from_db()
    assert ticket.status == "pending"
