<?php
defined('ABSPATH') || exit;

// Keep the link editable and use the active block palette for the outlined letters.
add_filter('render_block_core/paragraph', static function ($html, $block) {
    if (!in_array('eh-brand', explode(' ', $block['attrs']['className'] ?? ''), true)) {
        return $html;
    }
    static $logo;
    if (!isset($logo)) {
        $logo = file_get_contents(__DIR__ . '/assets/brand/endurohub-logo-color.svg');
    }
    if (!$logo) {
        return $html;
    }
    // Each instance needs its own gradient IDs, including in saved template parts.
    $svg = str_replace(['#12252F', 'eh-logo-color-'], ['currentColor', wp_unique_id('eh-ribbon-') . '-'], $logo);
    return preg_replace_callback('~(<a\b[^>]*>)\s*(?:EnduroHub|ENDURO<span>/</span>HUB)~',
        static function ($match) use ($svg) { return $match[1] . $svg; }, $html, 1) ?? $html;
}, 10, 2);

// Early monthly guides have a separate dark header saved in the article.
// Upgrade only that logo on display, without editing the post or its links.
add_filter('the_content', static function ($html) {
    $old = 'class="eh-logo" href="https://blog.endurohub.kr/">ENDURO<span>/</span>HUB';
    $new = 'class="eh-logo" href="https://blog.endurohub.kr/">' .
        '<img src="https://www.endurohub.kr/brand/endurohub-logo-reverse.svg" width="1876" height="327" alt="EnduroHub">';
    return str_replace($old, $new, $html);
}, 12);

// Use core's icon tags and URL API without overwriting the Media Library setting.
add_filter('get_site_icon_url', static function ($url, $size, $blog_id) {
    if ($blog_id && (int) $blog_id !== get_current_blog_id()) {
        return $url;
    }
    $file = $size === 180 ? 'apple-touch-icon.png' :
        ($size <= 32 ? 'favicon-32.png' : ($size <= 192 ? 'favicon-192.png' : 'favicon-512.png'));
    return get_theme_file_uri('assets/brand/' . $file);
}, 10, 3);

add_filter('site_icon_meta_tags', static function ($tags) {
    $tags[] = '<link rel="icon" type="image/svg+xml" sizes="any" href="' .
        esc_url(get_theme_file_uri('assets/brand/favicon.svg')) . '" />';
    return $tags;
});

function eh_blog_share_image() {
    return [
        'url' => get_theme_file_uri('assets/brand/og-blog.png'),
        'width' => 1200, 'height' => 630, 'type' => 'image/png',
        'alt' => '엔듀로허브 블로그 · 대회 후기와 일정, 훈련 팁',
    ];
}

// Rank Math selects post-specific photos before it tries the site default.
function eh_blog_rank_math_image($image) {
    $path = wp_parse_url($image['url'] ?? '', PHP_URL_PATH);
    if (is_front_page() || !$path || preg_match('~/2026/02/og-image(?:-\d+x\d+)?\.png$~i', $path)) {
        return eh_blog_share_image();
    }
    return $image;
}
add_filter('rank_math/opengraph/facebook/image_array', 'eh_blog_rank_math_image');
add_filter('rank_math/opengraph/twitter/image_array', 'eh_blog_rank_math_image');

// Standalone installs also need a card. Leave tag output to active SEO plugins.
add_action('wp_head', static function () {
    if (defined('RANK_MATH_VERSION') || defined('WPSEO_VERSION') || defined('AIOSEO_VERSION')) {
        return;
    }
    $photo = is_singular() && !is_front_page() ? get_the_post_thumbnail_url(get_queried_object_id(), 'full') : false;
    $default = eh_blog_share_image();
    $url = esc_url($photo ?: $default['url']);
    echo '<meta property="og:image" content="' . $url . '" />' . "\n";
    echo '<meta name="twitter:card" content="summary_large_image" />' . "\n";
    echo '<meta name="twitter:image" content="' . $url . '" />' . "\n";
    if (!$photo) {
        foreach (['width', 'height', 'type', 'alt'] as $key) {
            echo '<meta property="og:image:' . $key . '" content="' . esc_attr($default[$key]) . '" />' . "\n";
        }
        echo '<meta name="twitter:image:alt" content="' . esc_attr($default['alt']) . '" />' . "\n";
    }
});
