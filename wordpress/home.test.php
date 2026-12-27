<?php
// Run only in a disposable WordPress Playground with this theme active.
require '/wordpress/wp-load.php';
function eh_expect($condition, $message) {
    if (!$condition) {
        throw new Exception($message);
    }
}
eh_expect(get_stylesheet() === 'endurohub-blog', 'theme inactive');
wp_set_current_user(1);
$id = wp_insert_post(['post_title'=>'Original title', 'post_excerpt'=>'Original excerpt',
    'post_content'=>'Body', 'post_status'=>'publish']);
$permalink = get_permalink($id);
function eh_edit_home($id, $meta) {
    $request = new WP_REST_Request('POST', '/wp/v2/posts/' . $id);
    $request->set_param('meta', $meta);
    return rest_do_request($request);
}
$result = eh_edit_home($id, ['_eh_home_title'=>'  Spring & summer  ']);
eh_expect($result->get_status() === 200 && get_post_meta($id, '_eh_home_title', true) === 'Spring & summer',
    'Home title not saved independently');
eh_expect(get_the_title($id) === 'Original title' && get_permalink($id) === $permalink, 'Original changed');
eh_edit_home($id, ['_eh_home_excerpt'=>'Home introduction']);
$GLOBALS['post'] = get_post($id);
$GLOBALS['wp_query']->is_home = true;
update_option('show_on_front', 'posts');
function eh_test_render($type, $marked = true) {
    return render_block(['blockName'=>'core/post-' . $type,
        'attrs'=>['isLink'=>true, 'className'=>$marked ? 'eh-home-text' : ''],
        'innerHTML'=>'', 'innerContent'=>[], 'innerBlocks'=>[]]);
}
eh_expect(str_contains(eh_test_render('title'), '>Spring &amp; summer</a>'), 'Home title not rendered');
eh_expect(str_contains(eh_test_render('excerpt'), '>Home introduction</p>'), 'Home excerpt not rendered');
eh_expect(str_contains(eh_test_render('title', false), 'Original title'), 'Unmarked block changed');
$GLOBALS['wp_query']->is_home = false;
eh_expect(str_contains(eh_test_render('title'), 'Original title'), 'Non-home title changed');
$GLOBALS['wp_query']->is_home = true;
wp_set_current_user(0);
eh_expect(eh_edit_home($id, ['_eh_home_title'=>'Anonymous'])->get_status() >= 400, 'Anonymous accepted');
wp_set_current_user(1);
$_POST = ['eh_home_nonce'=>'invalid', '_eh_home_title'=>'Blocked'];
wp_update_post(['ID'=>$id]);
eh_expect(get_post_meta($id,'_eh_home_title',true) === 'Spring & summer', 'Invalid nonce accepted');
$_POST = ['eh_home_nonce'=>wp_create_nonce('eh_save_home_' . $id), '_eh_home_title'=>' <b>Short</b> '];
wp_update_post(['ID'=>$id]);
eh_expect(get_post_meta($id,'_eh_home_title',true) === 'Short', 'Editor update failed');
$_POST['_eh_home_title'] = '   ';
wp_update_post(['ID'=>$id]);
eh_expect(str_contains(eh_test_render('title'), 'Original title'), 'Empty title fallback failed');
eh_expect(get_post_meta($id,'_eh_home_excerpt',true) === 'Home introduction', 'Missing field removed');
eh_expect(get_post($id)->post_excerpt === 'Original excerpt', 'Original excerpt changed');

$review = ['blockName'=>'core/post-title', 'attrs'=>['isLink'=>true, 'className'=>'eh-review-title'],
    'innerHTML'=>'', 'innerContent'=>[], 'innerBlocks'=>[]];
$GLOBALS['wp_query']->is_home = false;
eh_expect(str_contains(render_block($review), '>Original title</a>'), 'Missing mobile fallback');
update_post_meta($id, '_eh_home_title', 'Short & sweet');
$html = render_block($review);
eh_expect(str_contains($html, 'class="full-title">Original title</span>') &&
    str_contains($html, 'class="mobile-title">Short &amp; sweet</span>') &&
    substr_count($html, '<a ') === 1, 'Expected both review titles in one link');
eh_expect(!str_contains(eh_test_render('title', false), 'Short'), 'Unmarked title changed');

// A prepared race review replaces only the single post's main content.
$_POST = [];
$cat = wp_insert_term('Reviews', 'category', ['slug'=>'race-review']);
wp_set_post_categories($id, [$cat['term_id']]);
$GLOBALS['wp_query'] = new WP_Query(['p'=>$id]);
$GLOBALS['post'] = get_post($id);
$single = get_theme_file_path('templates/single.html');
function eh_test_main($file) {
    foreach (parse_blocks(file_get_contents($file)) as $block) {
        if (($block['attrs']['tagName'] ?? '') === 'main') return render_block($block);
    }
    throw new Exception('Missing main');
}
$fresh = eh_test_main($single);
eh_expect(str_contains($fresh, 'class="race-article"') && str_contains($fresh, 'Original title') &&
    str_contains($fresh, 'Original excerpt') && substr_count($fresh, 'Body') === 1, 'New review missing automatic layout');
eh_expect(!str_contains($fresh, 'class="jump"') && !str_contains($fresh, 'class="facts"') &&
    !str_contains($fresh, '<figure>') && !str_contains($fresh, 'AI'), 'Empty review fields exposed');
$data = [
    'source'=>hash('sha256', get_post($id)->post_content), 'title'=>'Race & fun', 'deck'=>'First run',
    'sport'=>'trail_running', 'date'=>'2026.01.03', 'place'=>'Hill', 'distance'=>'8km',
    'sections'=>array_fill(0,4,['nav'=>'Part','heading'=>'Chapter','body'=>'<p onclick="bad()">Review</p>']),
];
$result = eh_edit_home($id, ['_eh_review_layout'=>wp_json_encode($data)]);
$html = eh_test_main($single);
eh_expect(str_contains($html,'class="race-article"'), 'Missing review article');
eh_expect(str_contains($html,'Race &amp; fun') && str_contains($html,'sport=trail_running') &&
    !str_contains($html,'onclick=') && substr_count($html,'<p>Review</p>')===4, 'Review markup invalid');
foreach (['start','course','verdict','tips'] as $anchor) {
    eh_expect(str_contains($html,'href="#'.$anchor.'"') && str_contains($html,'id="'.$anchor.'"'), 'Missing chapter');
}
wp_set_post_categories($id, [1]);
eh_expect(!str_contains(eh_test_main($single),'race-article'), 'Other category changed');
wp_set_post_categories($id, [$cat['term_id']]);
wp_update_post(['ID'=>$id, 'post_content'=>'Revised story']);
$changed = eh_test_main($single);
eh_expect(str_contains($changed,'race-article') && str_contains($changed,'Revised story') &&
    !str_contains($changed,'<p>Review</p>'), 'Edited body lost review layout');

// The editor remains authoritative, including arbitrary H2 counts and manual anchors.
$chapters = '<p>Before</p><h2 id="custom">First <em>hill</em></h2><p>Climb</p>'
    .'<h3>Lookout</h3><h2>Finish</h2><p>After</p>';
wp_update_post(['ID'=>$id,'post_content'=>$chapters,'post_title'=>'Updated title','post_excerpt'=>'New intro']);
$GLOBALS['post'] = get_post($id);
$native = eh_test_main($single);
eh_expect(str_contains($native,'Updated title') && str_contains($native,'New intro') &&
    str_contains($native,'href="#custom"') && str_contains($native,'First hill</a>') &&
    substr_count($native,'href="#')===2 && substr_count($native,'Climb')===1 &&
    str_contains($native,'<h3>Lookout</h3>'), 'Missing live heading navigation');

$info = ['_eh_review_sport'=>'swimming','_eh_review_date'=>'2027.02.03','_eh_review_place'=>'Pool'];
eh_expect(eh_edit_home($id, $info)->get_status() === 200, 'Facts REST failed');
$view = eh_test_main($single);
eh_expect(str_contains($view,'sport=swimming') && str_contains($view,'Pool') && !str_contains($view,'<dt>종목'), 'Optional facts failed');
$_POST = ['eh_review_nonce'=>'invalid', '_eh_review_place'=>'Invalid location'];
wp_update_post(['ID'=>$id]);
eh_expect(get_post_meta($id,'_eh_review_place',true)==='Pool','Nonce guard failed');
$_POST = ['eh_review_nonce'=>wp_create_nonce('eh_review_'.$id),'_eh_review_place'=>'<i>Sea</i>','_eh_review_date'=>''];
wp_update_post(['ID'=>$id]);
eh_expect(get_post_meta($id,'_eh_review_place',true)==='Sea' && get_post_meta($id,'_eh_review_date',true)==='' &&
    get_post_meta($id,'_eh_review_sport',true)==='swimming', 'Editor facts failed');
$_POST = [];
wp_update_post(['ID'=>$id,'post_content'=>'<!-- wp:heading --><h2 class="wp-block-heading">Same</h2><!-- /wp:heading -->' .
    str_repeat('<h2>Same</h2><p>Line</p>',5)]);
$view = eh_test_main($single);
eh_expect(substr_count($view,'href="#')===6 && str_contains($view,'href="#eh-chapter-6"') &&
    str_contains($view,'id="eh-chapter-6"'), 'Duplicate headings or fixed chapter count');
wp_update_post(['ID'=>$id,'post_password'=>'private']);
eh_expect(!str_contains(eh_test_main($single),'race-article'), 'Protected review exposed');

function eh_test_header() {
    return do_blocks(file_get_contents(get_theme_file_path('parts/header.html')));
}
$bar = eh_test_header();
eh_expect(substr_count($bar,'aria-current="location"') === 1 &&
    preg_match('~<a(?=[^>]*href="/category/race-review/")(?=[^>]*aria-current="location")[^>]*>~',$bar),
    'Review menu is not marked as current');
eh_expect(str_contains($bar, '<dialog') && str_contains($bar,'aria-haspopup="dialog"') &&
    str_contains($bar,'검색 닫기') && substr_count($bar,'name="s"') === 1, 'Missing search dialog');

$GLOBALS['wp_query'] = new WP_Query(['s'=>'UniqueEnduroNeedle']);
$results = do_blocks(file_get_contents(get_theme_file_path('templates/search.html')));
eh_expect(!str_contains(eh_test_header(), '<dialog') && substr_count($results,'name="s"')===1 &&
    str_contains($results,'UniqueEnduroNeedle') && str_contains($results,'검색 결과가 없습니다'),
    'Search must show one populated field and an empty state');

// Only the public main search excludes pages, including the page used as Home.
$term = 'EnduroSearchScopeCheck';
$page_id = wp_insert_post(['post_type'=>'page','post_status'=>'publish','post_title'=>$term.' Home']);
$post_id = wp_insert_post(['post_type'=>'post','post_status'=>'publish','post_title'=>$term.' Story']);
wp_set_current_user(0);
$GLOBALS['wp_query'] = $GLOBALS['wp_the_query'] = new WP_Query();
$main = $GLOBALS['wp_query'];
$main->query(['s'=>$term,'posts_per_page'=>1]);
eh_expect((int)$main->found_posts===1 && (int)$main->max_num_pages===1 &&
    (int)$main->posts[0]->ID===$post_id,'Public search must only count posts');
$other = new WP_Query(['s'=>$term,'post_type'=>'page']);
eh_expect((int)$other->posts[0]->ID===$page_id,'Secondary page search changed');
