<?php
defined('ABSPATH') || exit;

// Restrict the front-end search before WordPress calculates totals and pagination.
add_action('pre_get_posts', static function ($query) {
    if (is_admin() || (defined('REST_REQUEST') && REST_REQUEST) ||
        !$query->is_main_query() || !$query->is_search() || $query->is_feed()) {
        return;
    }
    $query->set('post_type', 'post');
});

add_filter('render_block_core/group', static function ($html, $block) {
    if (($block['attrs']['className'] ?? '') !== 'eh-links') return $html;
    $single = is_singular('post');
    if (!$single && !is_category()) return $html;
    $nav = new WP_HTML_Tag_Processor($html);
    while ($nav->next_tag('a')) {
        $path = wp_parse_url((string)$nav->get_attribute('href'), PHP_URL_PATH);
        if (!preg_match('~/category/([^/]+)/?$~', (string)$path, $match)) continue;
        if ($single ? in_category($match[1], get_queried_object_id()) : is_category($match[1])) {
            $nav->set_attribute('aria-current', $single ? 'location' : 'page');
            break;
        }
    }
    return $nav->get_updated_html();
}, 10, 2);

add_action('wp_enqueue_scripts', static function () {
    wp_enqueue_script('eh-search-ui', get_theme_file_uri('assets/search.js'), [], wp_get_theme()->get('Version'), true);
});

function eh_search_icon() {
    return '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="7.2"/><path d="m16 16 5 5"/></svg>';
}

function eh_search_form($query = '') {
    return '<form role="search" class="eh-query-form" method="get" action="' . esc_url(home_url('/')) . '">' .
        eh_search_icon() . '<input id="eh-query" type="search" name="s" aria-label="블로그 검색어" placeholder="대회명, 지역, 종목 검색" value="' .
        esc_attr($query) . '" required><button type="submit">검색</button></form>';
}

function eh_search_terms() {
    $html = '<div class="eh-keywords"><span>추천 검색어</span>';
    foreach (['마라톤', '트레일러닝', '한강', '거제'] as $term) {
        $html .= '<a href="' . esc_url(add_query_arg('s', rawurlencode($term), home_url('/'))) . '">' . esc_html($term) . '</a>';
    }
    return $html . '</div>';
}
add_shortcode('eh_search_terms', 'eh_search_terms');

add_filter('render_block_core/search', static function ($html, $block) {
    $classes = explode(' ', $block['attrs']['className'] ?? '');
    if (in_array('eh-result-search', $classes, true)) {
        global $wp_query;
        $query = get_search_query(false);
        $count = $query !== '' ? '<span>' . esc_html(number_format_i18n($wp_query->found_posts)) . '건</span>' : '';
        return '<div class="alignwide eh-results-head"><h1>' . ($query === '' ? '블로그 검색' : '검색 결과') . $count .
            '</h1>' . eh_search_form($query) . '</div>';
    }
    if (!in_array('eh-header-search', $classes, true)) return $html;
    $on_results = is_search();
    $target = $on_results ? '#eh-query' : esc_url(home_url('/?s='));
    $props = $on_results ? '' : ' aria-haspopup="dialog" aria-controls="eh-search-panel"';
    $trigger = '<a class="eh-search-toggle wp-block-search__button" href="' . $target .
        '" aria-label="블로그 검색"' . $props . '>' . eh_search_icon() . '</a>';
    if ($on_results) return $trigger;
    return $trigger . '<dialog id="eh-search-panel" class="eh-search-panel" aria-labelledby="eh-search-title">' .
        '<div class="eh-search-inner"><div class="eh-search-top"><h2 id="eh-search-title">블로그 검색</h2>' .
        '<button type="button" class="eh-search-close" aria-label="검색 닫기">' .
        '<svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>' .
        eh_search_form() . eh_search_terms() . '</div></dialog>';
}, 10, 2);
