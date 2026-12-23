import re
from datetime import date

from bs4 import BeautifulSoup, Tag
from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from races.models import Race


def element(page: Tag, selector: str) -> Tag:
    tag = page.select_one(selector)
    assert tag is not None, selector
    return tag


class AdminNavigationTests(TestCase):
    def test_sidebar_links_have_korean_labels(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        response = self.client.get(reverse('admin:races_race_changelist'))
        self.assertEqual(response.status_code, 200)
        sidebar = response.content.decode().split('id="nav-sidebar-apps"', 1)[1].split('</nav>', 1)[0]
        links = dict(re.findall(r'<a href="([^"]+)"[^>]*>\s*([^<]+?)\s*</a>', sidebar))
        self.assertEqual(links[reverse('admin:app_list', args=['races'])], '대회 관리')
        self.assertEqual(links[reverse('admin:races_race_changelist')], '대회 목록')
        self.assertEqual(links[reverse('admin:django_celery_beat_periodictask_changelist')], '주기 작업')
        for url, label in links.items():
            self.assertRegex(label, '[가-힣]', url)

    def test_home_and_sidebar_share_only_permitted_menu_items(self) -> None:
        staff = User.objects.create_user(username='staff', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(content_type__app_label='races', codename='view_race'))
        self.client.force_login(staff)
        response = self.client.get(reverse('admin:index'))
        self.assertContains(response, '대회 목록', count=2)
        self.assertNotContains(response, reverse('admin:races_review_changelist'))

    def test_menu_names_follow_the_user_into_lists_and_forms(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        for view, group, menu in (
            ('races_race_changelist', '대회 관리', '대회 목록'),
            ('accounts_userprofile_add', '회원 관리', '회원 프로필'),
            ('django_celery_beat_periodictask_add', '예약 작업', '주기 작업'),
        ):
            page = self.client.get(reverse('admin:' + view)).content.decode()
            heading = page.split('<h1', 1)[1].split('</h1>', 1)[0]
            self.assertIn(group, heading)
            self.assertIn(menu, heading)
            self.assertRegex(page, r'<title>[^<]*[가-힣][^<]*</title>')

    def test_list_headers_and_filters_keep_sort_and_filter_links(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        Race.objects.create(title='Spring Run', slug='spring', sport='running', source='manual',
                            race_date=date(2027, 3, 1), location='서울', region='서울', organizer='주최사')
        response = self.client.get(reverse('admin:races_race_changelist'))
        page = BeautifulSoup(response.content, 'html.parser')
        date_link = element(page, '.column-race_date a')
        self.assertEqual(date_link.get_text(strip=True), '대회일')
        self.assertIn('o=', date_link['href'])
        self.assertIn('조회수', element(page, '#result_list thead').get_text())
        self.assertIn('Spring Run', element(page, '#result_list tbody').get_text())
        filters = element(page, '#changelist-filter')
        self.assertIn('종목', filters.get_text())
        self.assertEqual(element(filters, 'a[href*="sport=running"]').get_text(strip=True), '러닝')
        self.assertEqual(element(filters, 'a[href*="source=manual"]').get_text(strip=True), '수동 입력')

    def test_race_title_and_date_open_the_same_editor(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        race = Race.objects.create(title='봄 달리기', slug='spring', sport='running',
                                   race_date=date(2027, 3, 1), location='서울', region='서울', organizer='주최사')
        response = self.client.get(reverse('admin:races_race_changelist'))
        page = BeautifulSoup(response.content, 'html.parser')
        for column in ('race_date', 'title_short'):
            link = element(page, f'.field-{column} a')
            self.assertEqual(link['href'], reverse('admin:races_race_change', args=[race.pk]))

    def test_editable_and_readonly_labels_are_local_to_admin_forms(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        for model, field, label in (
            ('accounts_userprofile', 'preferred_regions', '관심 지역'),
            ('posts_post', 'view_count', '조회수'),
            ('notices_notice', 'published_at', '게시일시'),
            ('races_race', 'edition', '회차'),
            ('races_race', 'course_surface', '코스 노면'),
            ('django_celery_beat_periodictask', 'crontab_translation', '실행 주기 설명'),
        ):
            response = self.client.get(reverse(f'admin:{model}_add'))
            page = BeautifulSoup(response.content, 'html.parser')
            selector = f'.field-{field} label'
            if field in ('view_count', 'crontab_translation'):
                selector = '.form-row:has(.readonly) label'
            self.assertIn(label, [el.get_text(strip=True).rstrip('*') for el in page.select(selector)])
        self.assertEqual(Race._meta.get_field('edition').verbose_name, 'edition')

    def test_shared_controls_and_schedule_sections_are_in_korean(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        empty = self.client.get(reverse('admin:posts_post_changelist'))
        self.assertContains(empty, '검색 결과가 없습니다')
        self.assertContains(empty, '필터 초기화')
        self.assertContains(empty, '검색어를 입력하세요')
        task = self.client.get(reverse('admin:django_celery_beat_periodictask_add'))
        for label in ('실행 일정', '실행 인자', '실행 옵션', '우선순위', '크론 일정'):
            self.assertContains(task, label)

    def test_race_form_links_to_each_fieldset(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        response = self.client.get(reverse('admin:races_race_add'))
        page = BeautifulSoup(response.content, 'html.parser')
        links = page.select('nav[aria-label="대회 편집 항목"] a')
        self.assertEqual(len(links), len(page.select('#race_form fieldset')))
        for link in links:
            target = element(page, str(link['href']) + ' h2')
            self.assertEqual(link.get_text(strip=True), target.get_text(strip=True))

    def test_bulk_delete_label_keeps_the_action_value(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        response = self.client.get(reverse('admin:posts_post_changelist'))
        self.assertIn(('delete_selected', '선택한 게시글 삭제'), response.context['action_form'].fields['action'].choices)

    def test_schedule_inline_uses_korean_column_names(self) -> None:
        self.client.force_login(User.objects.create_superuser(username='admin'))
        response = self.client.get(reverse('admin:django_celery_beat_intervalschedule_add'))
        page = BeautifulSoup(response.content, 'html.parser')
        self.assertEqual(element(page, 'th.column-task > span > span').get_text(strip=True), '작업명')
