"""관리자 응답의 표시 이름만 번역한다. 공유 모델과 API에서 사용하는 이름은 유지한다."""
from copy import copy
from typing import Any

from django.http import HttpRequest
from django.template.response import TemplateResponse
from django.utils.deprecation import MiddlewareMixin

FIELD_NAMES = {
    'id': '번호', 'created_at': '등록일시', 'updated_at': '수정일시', 'user': '회원',
    'event_type': '이벤트 유형', 'race_date': '대회일', 'region': '지역', 'sport': '종목',
    'view_count': '조회수', 'source': '출처', 'field_name': '변경 항목', 'rating': '평점',
    'platform': '플랫폼', 'subscribed_sports': '구독 종목', 'subscribed_regions': '구독 지역',
    'status': '상태', 'planned_codes': '참가 예정 코스', 'main_goal': '주요 목표',
    'review': '대회 후기', 'ip_hash_short': '아이피 해시', 'post': '게시글',
    'nickname': '닉네임', 'email_verified': '이메일 인증', 'email_updates_opt_in': '소식 수신 동의',
    'distance': '거리', 'is_personal_best': '개인 최고 기록', 'is_public': '공개 여부',
    'record_date': '기록일', 'provider': '로그인 서비스', 'email': '이메일', 'code': '인증 코드',
    'policies_agreed_at': '약관 동의일시', 'terms_version': '동의한 이용약관',
    'privacy_version': '동의한 개인정보처리방침', 'failed_attempts': '코드 오입력 횟수',
    'is_used': '사용 여부', 'expires_at': '만료일시', 'verification_expires_at': '인증 만료일시',
    'category': '분류', 'pinned': '상단 고정', 'published_at': '게시일시', 'notice': '공지사항',
    'scheduler': '실행 일정', 'interval': '반복 간격', 'one_off': '한 번만 실행',
    'clocked_time': '실행 시각', 'human_readable': '실행 주기', 'task': '작업명',
    'properties': '속성', 'item_id': '항목 식별자', 'item_type': '항목 유형', 'session_id': '세션 식별자',
    'race': '대회', 'title': '제목', 'slug': '주소 식별자', 'content': '내용', 'password': '비밀번호',
    'parent': '원댓글', 'ip_hash': '아이피 해시', 'author': '작성자', 'attachments': '첨부파일',
    'related_race': '관련 대회', 'note': '메모', 'token': '토큰', 'profile_image': '프로필 이미지',
    'email_registration_open': '접수 시작 알림', 'email_race_changes': '대회 변경 알림',
    'email_race_eve': '대회 전날 알림', 'email_registration_closing': '접수 마감 알림',
    'email_record_reminder': '기록 입력 알림', 'email_season_recap': '시즌 결산 알림',
    'preferred_sports': '관심 종목', 'preferred_regions': '관심 지역',
    'onboarding_completed': '초기 설정 완료', 'welcome_email_sent': '환영 메일 발송 완료',
    'provider_uid': '서비스 회원 식별자', 'access_token': '접근 토큰', 'refresh_token': '갱신 토큰',
    'extra_data': '추가 정보', 'verification_code': '인증 코드', 'course_code': '코스 코드',
    'duration_seconds': '기록(초)', 'edition': '회차', 'course_surface': '코스 노면',
    'course_difficulty': '코스 난이도', 'aid_stations': '급수대', 'timing_method': '기록 측정 방식',
    'parking': '주차 안내', 'ai_summary': 'AI 한줄평', 'reviewed_by': '검토자', 'reviewed_at': '검토일시',
    'comment': '후기 내용', 'completion_time': '완주 기록', 'operation_satisfaction': '운영 만족도',
    'recommendation_tags': '추천 태그', 'crontab_translation': '실행 주기 설명',
}

APP_NAMES = {
    'accounts': '회원 관리',
    'core': '이용 분석',
    'notices': '공지 관리',
    'posts': '커뮤니티',
    'races': '대회 관리',
    'django_celery_beat': '예약 작업',
}

MODEL_NAMES = {
    'accounts.EmailVerification': '이메일 인증',
    'accounts.PendingSocialLogin': '소셜 로그인 대기',
    'accounts.RaceRecord': '대회 기록',
    'accounts.SocialAccount': '소셜 계정',
    'accounts.UserProfile': '회원 프로필',
    'core.AnalyticsEvent': '이용 이벤트',
    'notices.NoticeComment': '공지 댓글',
    'notices.Notice': '공지사항',
    'notices.Popup': '팝업 배너',
    'posts.PostComment': '게시글 댓글',
    'posts.PostLike': '게시글 좋아요',
    'posts.Post': '게시글',
    'races.DeviceToken': '기기 토큰',
    'races.RaceFavorite': '관심 대회',
    'races.RaceParticipation': '대회 참가 계획',
    'races.RacePendingChange': '대회 변경 검토',
    'races.Race': '대회 목록',
    'races.ReviewLike': '후기 좋아요',
    'races.Review': '대회 후기',
    'races.InstagramRaceReview': '인스타그램 대회 검토',
    'django_celery_beat.ClockedSchedule': '일회성 일정',
    'django_celery_beat.CrontabSchedule': '크론 일정',
    'django_celery_beat.IntervalSchedule': '반복 간격',
    'django_celery_beat.PeriodicTask': '주기 작업',
    'django_celery_beat.SolarSchedule': '태양 기준 일정',
}


def korean_menu(apps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Django가 권한별로 구성한 메뉴의 표시 이름만 번역한다."""
    result = []
    for app in apps:
        name = APP_NAMES.get(app['app_label'], app['name'])
        models = [
            {**item, 'name': MODEL_NAMES.get(item['model']._meta.label, item['name'])}
            for item in app['models']
        ]
        result.append({**app, 'name': name, 'models': models})
    return result


def localize_form(form: Any, fields: dict[str, Any]) -> None:
    # 읽기 전용 항목은 폼 필드 대신 Meta.labels를 참조한다.
    form._meta = copy(form._meta)
    labels = {**FIELD_NAMES, **(form._meta.labels or {})}
    if form._meta.model._meta.label == 'accounts.RaceRecord':
        labels['name'] = '대회명'
    form._meta.labels = labels
    for key, field in fields.items():
        if key in labels and str(field.label).isascii():
            field.label = labels[key]


class AdminLabelsMiddleware(MiddlewareMixin):
    def process_template_response(self, request: HttpRequest, response: TemplateResponse) -> TemplateResponse:
        match = request.resolver_match
        if not match or match.namespace != 'admin' or not response.context_data:
            return response
        context = response.context_data
        for key in ('app_list', 'available_apps'):
            if context.get(key):
                context[key] = korean_menu(context[key])
        if context.get('app_label') in APP_NAMES:
            context['title'] = APP_NAMES[context['app_label']]

        opts = context.get('opts')
        if not opts or opts.label not in MODEL_NAMES:
            return response

        menu = MODEL_NAMES[opts.label]
        name = '대회' if opts.label == 'races.Race' else menu
        local = copy(opts)
        local.verbose_name = name
        local.verbose_name_plural = menu
        context.update(opts=local, module_name=menu)
        if cl := context.get('cl'):
            cl.opts = local
            context['title'] = menu
            if actions := context.get('action_form'):
                field = actions.fields['action']
                field.choices = [
                    (key, f'선택한 {name} 삭제' if key == 'delete_selected' else label)
                    for key, label in field.choices
                ]
            for spec in cl.filter_specs:
                if spec.template == 'admin/filter.html':
                    spec.template = 'admin/menu_filter.html'
                    spec.title = FIELD_NAMES.get(getattr(spec, 'field_path', ''), spec.title)
        elif adminform := context.get('adminform'):
            action = '변경' if context['has_change_permission'] else '보기'
            context['title'] = f"{name} {'추가' if context['add'] else action}"
            localize_form(adminform.form, adminform.form.fields)
            for inline in context.get('inline_admin_formsets', []):
                # Django는 각 요청에서 인라인 폼 클래스를 새로 생성한다.
                form = inline.formset.form
                localize_form(form, form.base_fields)
        return response
