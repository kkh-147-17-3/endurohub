<?php
if (!defined('ABSPATH')) {
    exit;
}

require_once __DIR__ . '/review.php';
require_once __DIR__ . '/search-ui.php';
require_once __DIR__ . '/brand.php';
require_once __DIR__ . '/monthly-seo.php';

function eh_blog_fonts() {
    wp_enqueue_style('eh-blog-fonts', get_theme_file_uri('assets/fonts/fonts.css'), [], '1.3.0');
}
add_action('enqueue_block_assets', 'eh_blog_fonts');

function eh_blog_home_fields() {
    return ['_eh_home_title' => '홈 제목', '_eh_home_excerpt' => '대표 글 소개문'];
}

add_action('init', static function () {
    foreach (eh_blog_home_fields() as $key => $label) {
        register_post_meta('post', $key, [
            'type' => 'string',
            'single' => true,
            'description' => $label,
            'show_in_rest' => true,
            'sanitize_callback' => 'sanitize_text_field',
            'auth_callback' => static function ($allowed, $meta_key, $post_id, $user_id) {
                return user_can($user_id, 'edit_post', $post_id);
            },
        ]);
    }
});

add_action('add_meta_boxes_post', static function () {
    add_meta_box('eh-home-copy', '블로그 홈 문구', 'eh_blog_home_box', 'post', 'side');
});

function eh_blog_home_box($post) {
    wp_nonce_field('eh_save_home_' . $post->ID, 'eh_home_nonce');
    foreach (eh_blog_home_fields() as $key => $label) {
        $value = get_post_meta($post->ID, $key, true);
        echo '<p><label for="' . esc_attr($key) . '">' . esc_html($label) . '</label>';
        if ($key === '_eh_home_title') {
            echo '<input type="text" class="widefat" id="_eh_home_title" name="_eh_home_title" value="' . esc_attr($value) . '">';
        } else {
            echo '<textarea class="widefat" rows="4" id="_eh_home_excerpt" name="_eh_home_excerpt">' . esc_textarea($value) . '</textarea>';
        }
        echo '</p>';
    }
    echo '<p class="description">홈 제목은 모바일 대회 후기 목록에서도 사용합니다. 소개문은 홈 대표 글에만 표시합니다. 비워 두면 원래 제목과 요약을 사용합니다.</p>';
}

add_action('save_post_post', static function ($id) {
    $nonce = $_POST['eh_home_nonce'] ?? null;
    if (!is_string($nonce) || !wp_verify_nonce(wp_unslash($nonce), 'eh_save_home_' . $id) ||
        wp_is_post_autosave($id) || wp_is_post_revision($id) || !current_user_can('edit_post', $id)) {
        return;
    }
    foreach (eh_blog_home_fields() as $key => $label) {
        if (!isset($_POST[$key]) || !is_string($_POST[$key])) {
            continue;
        }
        $value = sanitize_text_field(wp_unslash($_POST[$key]));
        if ($value === '') {
            delete_post_meta($id, $key);
        } else {
            update_post_meta($id, $key, wp_slash($value));
        }
    }
});

// The review list reuses the short home title only at mobile widths.
function eh_blog_home_text($html, $block, $instance) {
    $classes = explode(' ', $block['attrs']['className'] ?? '');
    $id = $instance->context['postId'] ?? 0;
    $title = $block['blockName'] === 'core/post-title';
    $review = $title && in_array('eh-review-title', $classes, true);
    $home = in_array('eh-home-text', $classes, true) && is_front_page();
    if (!$id || (!$home && !$review) ||
        post_password_required($id) || get_post_type($id) !== 'post') {
        return $html;
    }
    $text = get_post_meta($id, $title ? '_eh_home_title' : '_eh_home_excerpt', true);
    if (!is_string($text) || trim($text) === '') {
        return $html;
    }
    // Preserve the block wrapper, heading level, permalink and accessibility attributes.
    if ($review) {
        return preg_replace_callback('~(<a\b[^>]*>)(.*?)(</a>)~is', static function ($match) use ($text) {
            return $match[1] . '<span class="full-title">' . $match[2] . '</span>' .
                '<span class="mobile-title">' . esc_html($text) . '</span>' . $match[3];
        }, $html, 1) ?? $html;
    }
    $pattern = $title ? '~(<a\b[^>]*>).*?(</a>)~is' : '~(<p\b[^>]*>).*?(</p>)~is';
    return preg_replace_callback($pattern, static function ($match) use ($text) {
        return $match[1] . esc_html($text) . $match[2];
    }, $html, 1) ?? $html;
}
add_filter('render_block_core/post-title', 'eh_blog_home_text', 10, 3);
add_filter('render_block_core/post-excerpt', 'eh_blog_home_text', 10, 3);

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
