<?php
if (!defined('ABSPATH')) {
    exit;
}

function eh_blog_fonts() {
    wp_enqueue_style('eh-blog-fonts', get_theme_file_uri('assets/fonts/fonts.css'), [], '1.3.0');
}
add_action('enqueue_block_assets', 'eh_blog_fonts');

function eh_blog_card($post, $label, $title) {
    $image = get_the_post_thumbnail($post, 'large', ['alt' => '']);
    return '<article class="eh-story">' . $image . '<div><span>' . esc_html($label) .
        '</span><h2><a href="' . esc_url(get_permalink($post)) . '">' .
        esc_html($title) . '</a></h2></div></article>';
}

function eh_blog_training() {
    $sports = [
        'running' => '마라톤',
        'trail_running' => '트레일러닝',
        'cycling' => '사이클',
        'swimming' => '수영',
        'triathlon' => '철인3종',
    ];
    $selected = isset($_GET['sport']) && is_string($_GET['sport']) ? sanitize_key($_GET['sport']) : '';
    if (!isset($sports[$selected])) {
        $selected = '';
    }
    $url = get_category_link(get_queried_object_id());
    $html = '<div class="alignwide eh-training-head"><h1>훈련 팁</h1><nav aria-label="훈련 종목">';
    foreach (['' => '전체'] + $sports as $key => $name) {
        $link = $key ? add_query_arg('sport', $key, $url) : $url;
        $active = $key === $selected ? ' aria-current="page"' : '';
        $html .= '<a href="' . esc_url($link) . '"' . $active . '>' . esc_html($name) . '</a>';
    }
    $html .= '</nav></div><div class="alignwide eh-stories">';
    $posts = get_posts(['category' => get_queried_object_id(), 'numberposts' => -1]);
    $cards = '';
    foreach ($posts as $post) {
        $tags = get_the_tags($post);
        $names = $tags ? wp_list_pluck($tags, 'name') : [];
        $labels = array_intersect($sports, $names);
        if ($selected && !isset($labels[$selected])) {
            continue;
        }
        $cards .= eh_blog_card($post, implode(' / ', $labels), get_the_title($post));
    }
    return $html . ($cards ?: '<p>등록된 훈련 팁이 없습니다.</p>') . '</div>';
}
add_shortcode('eh_training', 'eh_blog_training');

function eh_blog_schedule() {
    $posts = get_posts(['category' => get_queried_object_id(), 'numberposts' => -1]);
    $months = [];
    $other = [];
    foreach ($posts as $post) {
        $title = get_the_title($post);
        if (preg_match('/^([0-9]{4})년\s*(1[0-2]|0?[1-9])월\s*/u', $title, $date)) {
            $months[$date[1]][(int) $date[2]][] = $post;
        } else {
            $other[] = $post;
        }
    }
    krsort($months);
    $year = isset($_GET['race_year']) && is_string($_GET['race_year']) ? $_GET['race_year'] : '';
    if (!isset($months[$year])) {
        $year = array_key_first($months);
    }
    $html = '<div class="alignwide eh-months"><h2>월별 대회 모아보기</h2>';
    if ($year) {
        $html .= '<form method="get" action="' . esc_url(get_category_link(get_queried_object_id())) . '">';
        $html .= '<select name="race_year" aria-label="대회 연도" onchange="this.form.submit()">';
        foreach (array_keys($months) as $option) {
            $html .= '<option value="' . esc_attr($option) . '"' . selected($year, $option, false) . '>' .
                esc_html($option) . '년</option>';
        }
        $html .= '</select><noscript><button type="submit">보기</button></noscript></form>';
    }
    $html .= '</div><div class="alignwide eh-stories">';
    $entries = $months[$year] ?? [];
    krsort($entries);
    foreach ($entries as $month => $items) {
        foreach ($items as $post) {
            $title = get_the_title($post);
            $short = preg_replace('/^[0-9]{4}년\s*\d{1,2}월\s*/u', '', $title);
            $html .= eh_blog_card($post, $month . '월', $short ?: $title);
        }
    }
    if (!$entries) {
        $html .= '<p>등록된 월별 일정이 없습니다.</p>';
    }
    $html .= '</div>';
    if ($other) {
        $html .= '<div class="alignwide eh-months"><h2>다른 대회 일정</h2></div><div class="alignwide eh-stories">';
        foreach ($other as $post) {
            $html .= eh_blog_card($post, '', get_the_title($post));
        }
        $html .= '</div>';
    }
    return $html;
}
add_shortcode('eh_schedule', 'eh_blog_schedule');
