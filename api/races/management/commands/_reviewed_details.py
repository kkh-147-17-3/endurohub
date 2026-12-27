"""Reviewed public field values only. Each entry pins the edition, old values, correction and source."""
from datetime import date, time
from decimal import Decimal
from typing import Any

REVIEW: dict[int, tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]] = {
    33: (
        dict(
            slug='경주-남산트레일런',
            title='경주 남산트레일런',
            race_date=date(2026, 6, 20),
            race_end_date=None,
            sport='trail_running',
            source='crawl',
            location='서남산주차장 삼릉입구',
        ),
        dict(
            distances=[{'name': '15km', 'distance_meter': 15000}],
        ),
        dict(
            distances=[{'name': '15km', 'distance_meter': 15000}, {'name': '10km 프리런', 'distance_meter': 10000}],
        ),
        'http://www.mtrailrun.kr/run/1000.asp?T=3&wgu=1&wma=322',
    ),
    41: (
        dict(
            slug='2026-구미-박정희-마라톤',
            title='2026 구미 박정희 마라톤',
            race_date=date(2026, 3, 1),
            race_end_date=None,
            sport='running',
            source='crawl',
        ),
        dict(
            location='구미시민운동장',
            address='경상북도 구미시 박정희로 375-22',
            latitude=Decimal('36.1114487'),
            longitude=Decimal('128.3524292'),
        ),
        dict(
            location='낙동강체육공원',
            address=None,
            latitude=None,
            longitude=None,
        ),
        'https://www.gumi.go.kr/portal/board/post/view.do?bcIdx=211&idx=833198&mid=0504020000',
    ),
    47: (
        dict(
            slug='2026-예천군민-마스터즈',
            title='2026 예천군민 마스터즈',
            race_date=date(2026, 3, 8),
            race_end_date=None,
            sport='running',
            source='crawl',
            location='예천청소년수련관',
        ),
        dict(
            start_time=time(11, 30),
        ),
        dict(
            start_time=time(11, 35),
        ),
        'https://www.ycg.kr/open.content/bomun/news/notice/?i=176321',
    ),
    86: (
        dict(
            slug='2026-진주남강-마라톤',
            title='2026 진주남강 마라톤',
            race_date=date(2026, 4, 5),
            race_end_date=None,
            sport='running',
            source='crawl',
            location='공군교육사령부 및 남강둔치 일원',
        ),
        dict(
            distances=[{'name': '21.0975km', 'distance_meter': 21098},
             {'name': '10km', 'distance_meter': 10000},
             {'name': '5km', 'distance_meter': 5000}],
        ),
        dict(
            distances=[{'name': '21.0975km', 'distance_meter': 21098, 'start_time': '09:30'},
             {'name': '10km', 'distance_meter': 10000, 'start_time': '09:45'},
             {'name': '5km', 'distance_meter': 5000, 'start_time': '10:00'}],
        ),
        'https://gnmarathon.co.kr/ko/sub1_2.html',
    ),
    96: (
        dict(
            slug='제11회-서울트레일런',
            title='제11회 서울트레일런',
            race_date=date(2026, 4, 17),
            race_end_date=date(2026, 4, 18),
            sport='trail_running',
            source='crawl',
            location='시청 덕수궁돌담길',
        ),
        dict(
            distances=[{'name': '109.50.30.20.15'}],
            address='서울 중구 서소문로 138 대한일보 905호',
            latitude=Decimal('37.5636696'),
            longitude=Decimal('126.9763070'),
        ),
        dict(
            distances=[{'name': '109km', 'distance_meter': 109000},
             {'name': '50km', 'distance_meter': 50000},
             {'name': '30km', 'distance_meter': 30000},
             {'name': '20km', 'distance_meter': 20000},
             {'name': '15km', 'distance_meter': 15000}],
            address=None,
            latitude=None,
            longitude=None,
        ),
        'http://surally2406.webmaker21.kr/competition/course?ca_id=01&wm_id=19',
    ),
    147: (
        dict(
            slug='2026-jtbc-마라톤',
            title='2026 jtbc 마라톤',
            race_date=date(2026, 11, 1),
            race_end_date=None,
            sport='running',
            source='crawl',
        ),
        dict(
            location='상암동 평화의 광장',
            start_time=time(8, 0),
            gathering_time=None,
            address='서울특별시 마포구 월드컵로 251',
            latitude=Decimal('37.5659053'),
            longitude=Decimal('126.8964648'),
        ),
        dict(
            location='풀코스 광화문광장 / 10km 상암월드컵공원',
            start_time=time(7, 30),
            gathering_time=time(6, 30),
            address=None,
            latitude=None,
            longitude=None,
        ),
        'https://marathon.jtbc.com/49/?bmode=view&idx=175063425',
    ),
    212: (
        dict(
            slug='2026-청계산인릉산trailrunn',
            title='2026 청계산.인릉산 TrailRunn',
            race_date=date(2026, 7, 19),
            race_end_date=None,
            sport='trail_running',
            source='crawl',
        ),
        dict(
            location='(사)한국산악마라톤연맹',
            address='서울 서초구 양재대로12길 25 (우)06803복사펼치기 신분당양재시민의숲역 4번 출구에서 899m도보 20분',
        ),
        dict(
            location='양재동 화물터미널',
            address='서울 서초구 양재대로12길 25',
        ),
        'http://www.koreatrail.net/home/main.php?link=docview&csno=20190812093657&doc=20240626149379_pc10',
    ),
    283: (
        dict(
            slug='제30회-제주관광마라톤-축제',
            title='제30회 제주관광마라톤 축제',
            race_date=date(2026, 6, 7),
            race_end_date=None,
            sport='running',
            source='crawl',
        ),
        dict(
            location='구좌종합운동장',
            start_time=time(8, 0),
            distances=[{'name': '42.195km', 'distance_meter': 42195},
             {'name': '21.0975km', 'distance_meter': 21098},
             {'fee': 40000, 'name': '10km', 'distance_meter': 10000}],
            address='제주특별자치도 제주시 구좌읍 김녕로 209',
            latitude=Decimal('33.5551689'),
            longitude=Decimal('126.7627563'),
        ),
        dict(
            location='풀·하프 제주구좌종합운동장 / 10km 성산 일출고성운동장',
            start_time=time(7, 30),
            distances=[{'name': '42.195km', 'distance_meter': 42195, 'start_time': '07:30'},
             {'name': '21.0975km', 'distance_meter': 21098, 'start_time': '07:30'},
             {'fee': 40000, 'name': '10km', 'distance_meter': 10000, 'start_time': '08:00'}],
            address=None,
            latitude=None,
            longitude=None,
        ),
        'http://jejumarathon.com/menu1/04',
    ),
    333: (
        dict(
            slug='제16회-태종대혹서기전국마라톤',
            title='제16회 태종대혹서기전국마라톤',
            race_date=date(2026, 7, 19),
            race_end_date=None,
            sport='running',
            source='crawl',
            location='태종대공원',
        ),
        dict(
            distances=[{'name': '21.0975km', 'distance_meter': 21098},
             {'name': '10km', 'distance_meter': 10000},
             {'name': '7km', 'distance_meter': 7000}],
        ),
        dict(
            distances=[{'name': '21km', 'distance_meter': 21000},
             {'name': '14km', 'distance_meter': 14000},
             {'name': '7km', 'distance_meter': 7000}],
        ),
        'http://www.bsama.co.kr/board/1020.asp?SFILENAME=9001&wno=3431&wbimil=0',
    ),
    359: (
        dict(
            slug='2026-서울레이스',
            title='2026 서울레이스',
            race_date=date(2026, 10, 11),
            race_end_date=None,
            sport='running',
            source='manual',
        ),
        dict(
            location='서울광장',
            distances=[{'name': '21.0975km', 'distance_meter': 21098}, {'name': '10km', 'distance_meter': 10000}],
        ),
        dict(
            location='청계광장 앞 세종대로',
            distances=[{'name': '21.0975km', 'distance_meter': 21098, 'fee': 80000},
             {'name': '11km', 'distance_meter': 11000, 'fee': 70000}],
        ),
        'https://www.seoul-race.co.kr/58',
    ),
    427: (
        dict(
            slug='2026-문경새재-그란폰도',
            title='2026 문경새재 그란폰도',
            race_date=date(2026, 9, 5),
            race_end_date=None,
            sport='cycling',
            source='manual',
            location='문경시민운동장',
        ),
        dict(
            distances=[{'fee': 70000, 'name': '그란폰도 152km', 'distance_meter': 152000},
             {'fee': 70000, 'name': '메디오폰도 107km', 'distance_meter': 107000}],
        ),
        dict(
            distances=[{'name': '그란폰도 152.5km', 'distance_meter': 152500, 'fee': 70000},
             {'name': '메디오폰도 107.6km', 'distance_meter': 107600, 'fee': 70000}],
        ),
        'https://speedagency.kr/parti_more.html?game_code=106',
    ),
    437: (
        dict(
            slug='제107회-전국체육대회-트라이애슬론-생활체육',
            race_date=date(2026, 10, 16),
            race_end_date=date(2026, 10, 18),
            sport='triathlon',
            source='manual',
            location='구좌읍 김녕리 김녕해수욕장',
        ),
        dict(
            title='제107회 전국체육대회 (트라이애슬론 생활체육)',
            official_url='https://triathlon.or.kr/events/tour/',
            distances=[{'name': '생활체육 스탠다드'}, {'name': '슈퍼스프린트 혼성릴레이'}],
        ),
        dict(
            title='제107회 전국체육대회 (트라이애슬론 전문체육)',
            official_url='https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2051',
            distances=[{'name': '일반부 스탠다드'}, {'name': '슈퍼스프린트 혼성릴레이'}, {'name': '18세 이하부 남자 스프린트'}],
        ),
        'https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2051&page=1&sYear=all&vType=list&field=&keyword=',
    ),
    706: (
        dict(
            slug='마르-백야드울트라6',
            title='마르 백야드울트라6',
            race_date=date(2026, 11, 22),
            race_end_date=None,
            sport='running',
            source='crawl',
            location='제주시 월각로 783',
        ),
        dict(
            distances=[{'name': '42.195km', 'distance_meter': 42195},
             {'name': '21.0975km', 'distance_meter': 21098},
             {'name': '10km', 'distance_meter': 10000},
             {'name': '5km', 'distance_meter': 5000},
             {'name': '6.704km', 'distance_meter': 6704},
             {'name': '루프'}],
        ),
        dict(
            distances=[{'name': '백야드 울트라 6라운드 (라운드당 6.704km)', 'distance_meter': 40224}],
        ),
        'https://events.maar-adv.com/backyardultra/guide',
    ),
    708: (
        dict(
            slug='2026금산-송년-무료-초청-마라톤-축제',
            title='2026금산 송년 무료 초청 마라톤 축제',
            race_date=date(2026, 12, 19),
            race_end_date=None,
            sport='running',
            source='crawl',
            location='금산세계인삼엑스포주차장',
        ),
        dict(
            address='충청남도 청양군 운곡면 신대길 42',
            latitude=Decimal('36.5281203'),
            longitude=Decimal('126.8511655'),
        ),
        dict(
            address=None,
            latitude=None,
            longitude=None,
        ),
        'https://mara1080.com/event/48ef8481-d64a-4806-85ed-27293c4ea478',
    ),
    799: (
        dict(
            slug='2027-무안-해안-노을길-걷기-및-마라톤',
            title='2027 무안 해안 노을길 걷기 및 마라톤',
            race_date=date(2027, 4, 17),
            race_end_date=None,
            sport='running',
            source='crawl',
            location='무안 낙지공원',
        ),
        dict(
            official_url='http://https://mara1080.com/event/8f263431-f721-425d-b16a-e20727c3e11e',
        ),
        dict(
            official_url='https://mara1080.com/event/8f263431-f721-425d-b16a-e20727c3e11e',
        ),
        'https://mara1080.com/event/8f263431-f721-425d-b16a-e20727c3e11e',
    ),
}
