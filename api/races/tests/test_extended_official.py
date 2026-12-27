from django.core.management.base import CommandError
from django.test import SimpleTestCase

from races.services.official_import import candidate


class ExtendedSourceTests(SimpleTestCase):
    def test_approved_public_guides_only(self) -> None:
        for sport, url in (
            ('swimming', 'https://www.gwswim.or.kr/bbs/board.php?bo_table=501&wr_id=42'),
            ('swimming', 'https://www.2000sf.or.kr/game/game.php'),
            ('swimming', 'https://ccswim.or.kr/_CONTENTS/index.php?Sm_uid=10&BOARD_PAGE=view&B_uid=2'),
            ('swimming', 'https://ulsanswimming.com/board/notice/5000664'),
            ('swimming', 'https://www.djswimming.or.kr/default/mp2/mp2_sub3.php?com_board_basic=read_form&com_board_idx=118&com_board_id=17'),
            ('cycling', 'https://www.xcworks.com/sub/race.html?type=view&wrNo=20'),
            ('cycling', 'https://www.binggraegranfondo.com/sub/event.html'),
            ('cycling', 'https://jtvplus.com/page/01.php'),
            ('trail_running', 'https://www.osk.run/46'),
            ('trail_running', 'https://korea50k.com/ccinfo'),
            ('trail_running', 'https://www.jejutrail.com/'),
        ):
            event = dict(title='공식 대회', discipline=sport, region='경기', event_date='2027-04-10',
                         location='경기', amateur_evidence='일반부', event_evidence='대회 안내', registration_status='unknown')
            self.assertEqual(candidate(dict(event=event, source_url=url, sources=[url], organizer='연맹')).sport, sport)
            bad = url + '/unreviewed'
            with self.assertRaises(CommandError):
                candidate(dict(event=event, source_url=bad, sources=[bad], organizer='연맹'))
