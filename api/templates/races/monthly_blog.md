# {{ title }}

총 {{ count }}개 대회를 종목과 날짜순으로 정리했습니다.

개최 및 접수 일정은 변경될 수 있습니다. 참가 전 대회 상세와 주최 측 공지를 확인해 주세요.
{% for sport, races in sections %}
## {{ sport }}
{% for race in races %}
- {% if race.date %}**{{ race.date }}** {% endif %}[{{ race.title }}]({{ race.url }}){% if race.region %} · {{ race.region }}{% endif %}{% if race.location %} · {{ race.location }}{% endif %}{% if race.distances %} · {{ race.distances }}{% endif %}{% if race.notice %} · {{ race.notice }}{% endif %}
{% endfor %}{% endfor %}
[엔듀로허브에서 해당 월 대회 보기]({{ search_url|safe }})
