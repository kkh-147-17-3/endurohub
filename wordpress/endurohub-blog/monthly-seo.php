<?php
defined('ABSPATH') || exit;

// The generator creates drafts through REST, with an optional sport/region hash.
add_action('rest_after_insert_post', static function ($post, $request, $creating) {
    if (!$creating || $post->post_status !== 'draft' ||
        !preg_match('/^endurohub-races-(\d{4})-(0[1-9]|1[0-2])(?:-[a-f0-9]{12})?$/D', $post->post_name, $month) ||
        !has_category('race-schedule', $post)) {
        return;
    }
    $keyword = sprintf('%s년 %d월 대회 일정', $month[1], $month[2]);
    $title = sanitize_text_field($post->post_title);
    $excerpt = get_post_meta($post->ID, '_eh_home_excerpt', true);
    $fields = [
        '_eh_monthly_schedule' => '1',
        'rank_math_focus_keyword' => $keyword,
        'rank_math_title' => $title . ' | 엔듀로허브',
        'rank_math_description' => trim($title . '. ' . $excerpt),
    ];
    foreach ($fields as $key => $value) {
        if (get_post_meta($post->ID, $key, true) === '') {
            update_post_meta($post->ID, $key, wp_slash($value));
        }
    }

    $cover = get_post_thumbnail_id($post);
    if ($cover && current_user_can('edit_post', $cover) && wp_attachment_is_image($cover) &&
        trim(get_post_meta($cover, '_wp_attachment_image_alt', true)) === '') {
        update_post_meta($cover, '_wp_attachment_image_alt', wp_slash($title . ' 대표 이미지'));
    }

    // Acknowledge this creation request only. Keep Rank Math metadata private.
    add_filter('rest_prepare_post', static function ($response, $saved, $current) use ($request, $fields, $cover) {
        if ($current === $request) {
            $ready = $cover && trim(get_post_meta($cover, '_wp_attachment_image_alt', true)) !== '';
            foreach ($fields as $key => $value) {
                $ready = $ready && get_post_meta($saved->ID, $key, true) === $value;
            }
            $response->data['eh_monthly_seo_ready'] = $ready;
        }
        return $response;
    }, 10, 3);
}, 10, 3);

const EH_SITEMAP_MINUTES = [1, 5, 15];

function eh_cancel_sitemap_checks($id) {
    foreach (EH_SITEMAP_MINUTES as $minute) {
        wp_clear_scheduled_hook('eh_check_monthly_sitemap', [$id, $minute]);
    }
}

add_action('transition_post_status', static function ($new, $old, $post) {
    if ($old === $new || $post->post_type !== 'post' || !get_post_meta($post->ID, '_eh_monthly_schedule', true)) {
        return;
    }
    if ($old === 'publish') {
        eh_cancel_sitemap_checks($post->ID);
        delete_post_meta($post->ID, '_eh_sitemap_status');
    }
    if ($new === 'publish') {
        $start = time();
        $pending = false;
        foreach (EH_SITEMAP_MINUTES as $minute) {
            // Distinct arguments prevent WP-Cron from treating close retries as duplicates.
            $scheduled = wp_schedule_single_event($start + $minute * MINUTE_IN_SECONDS,
                'eh_check_monthly_sitemap', [$post->ID, $minute]);
            $pending = $scheduled || $pending;
        }
        update_post_meta($post->ID, '_eh_sitemap_status', $pending ? 'pending' : 'error');
    }
}, 10, 3);

add_filter('display_post_states', static function ($states, $post) {
    $labels = ['pending' => '사이트맵 확인 대기', 'included' => '사이트맵 포함',
        'missing' => '사이트맵 누락', 'error' => '사이트맵 조회 실패'];
    $status = get_post_meta($post->ID, '_eh_sitemap_status', true);
    if (isset($labels[$status])) {
        $states['eh_sitemap'] = $labels[$status];
    }
    return $states;
}, 10, 2);

// Read only direct <loc> elements. A URL inside an image or a link prefix isn't a match.
function eh_sitemap_locations($url, $root) {
    $response = wp_safe_remote_get($url, ['timeout' => 6, 'redirection' => 0, 'limit_response_size' => 5242880]);
    if (wp_remote_retrieve_response_code($response) !== 200 || !function_exists('simplexml_load_string')) {
        return null;
    }
    $body = wp_remote_retrieve_body($response);
    if (stripos($body, '<!DOCTYPE') !== false) {
        return null;
    }
    $xml = @simplexml_load_string($body, 'SimpleXMLElement', LIBXML_NONET);
    if ($xml === false || $xml->getName() !== $root) {
        return null;
    }
    $entry = $root === 'sitemapindex' ? 'sitemap' : 'url';
    $nodes = $xml->xpath('./*[local-name()="' . $entry . '"]/*[local-name()="loc"]');
    return is_array($nodes) ? array_map('trim', $nodes) : null;
}

function eh_monthly_sitemap_result($permalink) {
    $index = eh_sitemap_locations(home_url('/sitemap_index.xml'), 'sitemapindex');
    if ($index === null) {
        return 'error';
    }
    $result = 'missing';
    foreach ($index as $page) {
        // Only follow Rank Math post sitemaps on this WordPress site.
        $file = basename($page);
        if (!preg_match('/^post-sitemap[0-9]*\.xml$/D', $file) || $page !== home_url('/' . $file)) {
            continue;
        }
        $locations = eh_sitemap_locations($page, 'urlset');
        if ($locations === null) {
            $result = 'error';
        } elseif (in_array(untrailingslashit($permalink), array_map('untrailingslashit', $locations), true)) {
            return 'included';
        }
    }
    return $result;
}

add_action('eh_check_monthly_sitemap', static function ($id, $minute) {
    if (get_post_status($id) !== 'publish' || get_post_meta($id, '_eh_sitemap_status', true) !== 'pending') {
        return;
    }
    $result = eh_monthly_sitemap_result(get_permalink($id));
    if ($result !== 'included') {
        foreach (EH_SITEMAP_MINUTES as $later) {
            if ($later > $minute && wp_next_scheduled('eh_check_monthly_sitemap', [$id, $later])) {
                return;
            }
        }
    }
    if (get_post_status($id) === 'publish' && update_post_meta($id, '_eh_sitemap_status', $result, 'pending')) {
        eh_cancel_sitemap_checks($id);
    }
}, 10, 2);
