<?php
// Only run inside a disposable WordPress Playground with the theme active.
require '/wordpress/wp-load.php';
function eh_check_brand($ok, $message) {
    if (!$ok) {
        echo "FAIL $message\n";
        exit(1);
    }
}

foreach (['header', 'footer'] as $part) {
    $html = do_blocks(file_get_contents(get_theme_file_path("parts/$part.html")));
    eh_check_brand(str_contains($html, 'aria-label="EnduroHub"') &&
        str_contains($html, 'fill="currentColor"') && str_contains($html, 'linearGradient'),
        "$part must use the theme-aware ribbon");
    eh_check_brand(!str_contains($html, 'ENDURO<span>'), 'old wordmark');
}
echo "PASS ribbon\n";

// Already published monthly guides hide the theme header and provide their own.
$old_link = '<a class="eh-logo" href="https://blog.endurohub.kr/">ENDURO<span>/</span>HUB <b>블로그</b></a>';
$guide = '<!-- wp:html --><div class="eh-bar">' . $old_link . '</div><!-- /wp:html -->';
$rendered = apply_filters('the_content', $guide);
eh_check_brand(str_contains($rendered, 'endurohub-logo-reverse.svg') &&
    str_contains($rendered, 'href="https://blog.endurohub.kr/"') &&
    str_contains($rendered, '블로그') && !str_contains($rendered, 'ENDURO<span>'), 'legacy guide header');
eh_check_brand(substr_count(apply_filters('the_content', $rendered), 'endurohub-logo-reverse.svg') === 1,
    'no duplicate logo');
eh_check_brand(str_contains(apply_filters('the_content', '<p>ENDURO<span>/</span>HUB</p>'), 'ENDURO<span>'),
    'ordinary article text is unchanged');
echo "PASS legacy header\n";

ob_start();
wp_site_icon();
$icons = ob_get_clean();
foreach (['favicon-32.png', 'favicon-192.png', 'apple-touch-icon.png', 'favicon.svg'] as $file) {
    eh_check_brand(str_contains($icons, "/assets/brand/$file"), "Missing icon $file");
}
eh_check_brand(str_ends_with(get_site_icon_url(512), '/assets/brand/favicon-512.png'), 'site icon');
echo "PASS favicon\n";

$card = get_theme_file_uri('assets/brand/og-blog.png');
$photo = ['url' => home_url('/wp-content/uploads/finish.jpg'), 'width' => 960, 'height' => 540];
$legacy = ['url' => home_url('/wp-content/uploads/2026/02/og-image-1024x538.png')];
update_option('show_on_front', 'posts');
foreach (['facebook', 'twitter'] as $network) {
    $filter = "rank_math/opengraph/$network/image_array";
    $GLOBALS['wp_query']->is_home = true;
    $home = apply_filters($filter, $legacy);
    eh_check_brand($home['url'] === $card && $home['width'] === 1200 && $home['height'] === 630, "$network home");
    $GLOBALS['wp_query']->is_home = false;
    eh_check_brand(apply_filters($filter, $photo) === $photo, "$network explicit image");
    eh_check_brand(apply_filters($filter, '')['url'] === $card, "$network missing image");
    eh_check_brand(apply_filters($filter, $legacy)['url'] === $card, "$network old default");
}
ob_start();
do_action('wp_head');
$head = ob_get_clean();
eh_check_brand(substr_count($head, 'property="og:image" content="'.$card.'"') === 1 &&
    substr_count($head, 'name="twitter:image" content="'.$card.'"') === 1, 'no-plugin fallback');
define('RANK_MATH_VERSION', 'test');
ob_start();
do_action('wp_head');
eh_check_brand(!str_contains(ob_get_clean(), 'og:image'), 'duplicate OG tags');
echo "PASS shares\n";
