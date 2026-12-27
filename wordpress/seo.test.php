<?php
// Run in disposable WordPress Playground only, with the EnduroHub theme active.
require '/wordpress/wp-load.php';
function eh_seo_check($ok, $message) {
    if (!$ok) {
        echo "FAIL: $message\n";
        exit(1);
    }
}
wp_set_current_user(1);
$category = wp_insert_term('대회 일정', 'category', ['slug' => 'race-schedule']);
$cover = wp_insert_attachment(['post_title' => 'Cover', 'post_name' => 'endurohub-races-2027-04-cover',
    'post_mime_type' => 'image/jpeg',
    'guid' => home_url('/cover.jpg')], '/tmp/cover.jpg');
function eh_create_schedule($slug, $title) {
    global $category, $cover;
    $request = new WP_REST_Request('POST', '/wp/v2/posts');
    $request->set_body_params([
        'title' => $title, 'status' => 'draft', 'slug' => $slug,
        'categories' => [$category['term_id']], 'featured_media' => $cover,
        'meta' => ['_eh_home_title' => '4월 마라톤 가이드',
            '_eh_home_excerpt' => '4월 10일, 서울에서 만나는 마라톤. 코스는 10km입니다.'],
    ]);
    $result = rest_do_request($request);
    eh_seo_check($result->get_status() === 201, 'draft creation ' . wp_json_encode($result->get_data()));
    return $result->get_data();
}
$title = '2027년 4월 대회 일정';
$draft = eh_create_schedule('endurohub-races-2027-04', $title);
$monthly_id = $draft['id'];
eh_seo_check(get_post_meta($monthly_id, 'rank_math_focus_keyword', true) === $title, 'monthly focus keyword');
eh_seo_check(!metadata_exists('post', $monthly_id, 'rank_math_seo_score'), 'fake score');
eh_seo_check(get_post_thumbnail_id($monthly_id) === $cover, 'featured media setup');
eh_seo_check(get_post_meta($cover, '_wp_attachment_image_alt', true) === $title . ' 대표 이미지', 'missing cover alt');
eh_seo_check(($draft['eh_monthly_seo_ready'] ?? false) === true, 'missing REST confirmation');
eh_seo_check(!isset(rest_do_request('/wp/v2/posts/' . $monthly_id)->get_data()['eh_monthly_seo_ready']), 'public SEO flag');
update_post_meta($cover, '_wp_attachment_image_alt', '직접 작성한 설명');
$other = eh_create_schedule('other-post', $title);
eh_seo_check(!metadata_exists('post', $other['id'], 'rank_math_focus_keyword'), 'unrelated draft');
eh_seo_check(!isset($other['eh_monthly_seo_ready']), 'unrelated REST response');
$scoped = eh_create_schedule('endurohub-races-2027-04-abcdef012345', $title . ' | 마라톤 · 서울');
eh_seo_check(count(array_unique([$monthly_id, $other['id'], $scoped['id']])) === 3, 'distinct fixture IDs');
eh_seo_check(get_post_meta($cover, '_wp_attachment_image_alt', true) === '직접 작성한 설명', 'overwrote cover alt');
foreach ([$draft, $scoped] as $item) {
    $original = get_post($item['id'])->post_title;
    eh_seo_check(get_post_meta($item['id'], 'rank_math_title', true) === $original . ' | 엔듀로허브', 'SEO title');
    eh_seo_check(get_post_meta($item['id'], 'rank_math_description', true) ===
        $original . '. ' . $item['meta']['_eh_home_excerpt'], 'SEO description');
    eh_seo_check(get_post_meta($item['id'], 'rank_math_focus_keyword', true) === $title, 'scope changed keyword');
}
update_post_meta($monthly_id, 'rank_math_title', '편집한 제목');
$update = new WP_REST_Request('POST', '/wp/v2/posts/' . $monthly_id);
$update->set_param('title', '편집한 글');
eh_seo_check(rest_do_request($update)->get_status() === 200 &&
    get_post_meta($monthly_id, 'rank_math_title', true) === '편집한 제목', 'overwrote edited SEO');
function eh_sitemap_label($id) {
    $states = apply_filters('display_post_states', [], get_post($id));
    return $states['eh_sitemap'] ?? '';
}
function eh_check_times($id) {
    return array_map(static function ($minute) use ($id) {
        return wp_next_scheduled('eh_check_monthly_sitemap', [$id, $minute]);
    }, [1, 5, 15]);
}
$none = [false, false, false];
eh_seo_check(eh_check_times($monthly_id) === $none && eh_sitemap_label($monthly_id) === '', 'checked draft');
wp_publish_post($other['id']);
eh_seo_check(eh_check_times($other['id']) === $none, 'checked unrelated post');
$future = gmdate('Y-m-d H:i:s', time() + DAY_IN_SECONDS);
wp_update_post(['ID' => $scoped['id'], 'post_status' => 'future', 'edit_date' => true,
    'post_date' => get_date_from_gmt($future), 'post_date_gmt' => $future]);
eh_seo_check(get_post_status($scoped['id']) === 'future', 'future setup ' . get_post_status($scoped['id']));
eh_seo_check(eh_check_times($scoped['id']) === $none, 'checked future post');
foreach ([$monthly_id, $scoped['id']] as $article) {
    $start = time();
    wp_publish_post($article);
    $times = eh_check_times($article);
    foreach ([1, 5, 15] as $i => $minute) {
        $base = $times[$i] - $minute * MINUTE_IN_SECONDS;
        eh_seo_check($base >= $start && $base <= time(), "schedule after $minute min");
    }
    eh_seo_check(eh_sitemap_label($article) === '사이트맵 확인 대기', 'pending state');
    // No wall-clock day elapsed in this test. Keep the simulated publication date in the past.
    wp_update_post(['ID' => $article, 'post_title' => '발행 후 제목 수정',
        'post_date' => current_time('mysql'), 'post_date_gmt' => current_time('mysql', true)]);
    eh_seo_check(get_post_status($article) === 'publish' && eh_check_times($article) === $times,
        'reset on editing ' . $article . ' ' . get_post_status($article) . ' ' . wp_json_encode(eh_check_times($article)));
}
wp_update_post(['ID' => $scoped['id'], 'post_status' => 'draft']);
eh_seo_check(eh_check_times($scoped['id']) === $none && eh_sitemap_label($scoped['id']) === '', 'unpublished');
// Simulate cron callbacks against a paginated Rank Math index, without public HTTP.
eh_seo_check(get_post_status($monthly_id) === 'publish', 'publication lost ' .
    wp_json_encode([$monthly_id, $other['id'], $scoped['id'], $article, get_post_status($monthly_id)]));
$index = home_url('/sitemap_index.xml');
$first = home_url('/post-sitemap1.xml');
$second = home_url('/post-sitemap2.xml');
$link = esc_xml(get_permalink($monthly_id));
$maps = [
    $index => '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' .
        '<sitemap><loc>https://outside.invalid/post-sitemap.xml</loc></sitemap>' .
        "<sitemap><loc>$first</loc></sitemap><sitemap><loc>$second</loc></sitemap></sitemapindex>",
    $first => "<urlset><url><loc>{$link}-other</loc></url></urlset>",
    $second => '<urlset/>',
];
$hits = [];
add_filter('pre_http_request', static function ($response, $args, $url) use (&$maps, &$hits) {
    $hits[] = $url;
    return isset($maps[$url]) ? ['response' => ['code' => 200], 'body' => $maps[$url]] : new WP_Error('offline');
}, PHP_INT_MAX, 3);
function eh_run_sitemap($id, $minute) {
    wp_clear_scheduled_hook('eh_check_monthly_sitemap', [$id, $minute]);
    do_action('eh_check_monthly_sitemap', $id, $minute);
}
eh_run_sitemap($monthly_id, 1);
eh_seo_check($hits === [$index, $first, $second] && eh_sitemap_label($monthly_id) === '사이트맵 확인 대기',
    'first attempt ' . wp_json_encode([$hits, $monthly_id, get_post_status($monthly_id), eh_sitemap_label($monthly_id)]));
$maps[$second] = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' .
    "<url><loc>$link</loc></url></urlset>";
eh_run_sitemap($monthly_id, 5);
eh_seo_check(eh_sitemap_label($monthly_id) === '사이트맵 포함' && eh_check_times($monthly_id) === $none, 'found but still scheduled');
$before = $hits;
eh_run_sitemap($monthly_id, 15);
eh_seo_check($hits === $before, 'stale event retried');
foreach (['<urlset/>' => '누락', '<html>down</html>' => '조회 실패', 'offline' => '조회 실패'] as $body => $expected) {
    wp_update_post(['ID' => $monthly_id, 'post_status' => 'draft']);
    wp_publish_post($monthly_id);
    $maps[$second] = $body;
    if ($body === 'offline') {
        unset($maps[$second]);
    }
    foreach ([1, 5, 15] as $minute) {
        eh_run_sitemap($monthly_id, $minute);
    }
    eh_seo_check(eh_sitemap_label($monthly_id) === '사이트맵 ' . $expected && get_post_status($monthly_id) === 'publish',
        "wrong result for $body");
}
