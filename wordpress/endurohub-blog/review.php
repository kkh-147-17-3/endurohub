<?php
defined('ABSPATH') || exit;

function eh_review_fields() {
    return [
        '_eh_review_date'=>'개최일', '_eh_review_place'=>'장소',
        '_eh_review_distance'=>'종목·거리', '_eh_review_sport'=>'대회 찾기 종목',
    ];
}

function eh_review_sports() {
    return [
        'running'=>'러닝', 'trail_running'=>'트레일러닝', 'cycling'=>'사이클',
        'swimming'=>'수영', 'triathlon'=>'철인3종', 'festival'=>'스포츠 페스타',
    ];
}

function eh_review_field_value($value, $key) {
    $text = is_string($value) ? sanitize_text_field($value) : '';
    return $key === '_eh_review_sport' && !isset(eh_review_sports()[$text]) ? '' : $text;
}

add_action('init', static function () {
    foreach (eh_review_fields() as $key=>$label) {
        register_post_meta('post', $key, [
            'type'=>'string', 'single'=>true, 'show_in_rest'=>true, 'description'=>$label,
            'sanitize_callback'=>'eh_review_field_value',
            'auth_callback'=>static function ($allowed, $key, $id, $user) {
                return user_can($user, 'edit_post', $id);
            },
        ]);
    }
});

add_action('add_meta_boxes_post', static function () {
    add_meta_box('eh-review-facts', '대회 후기 정보', 'eh_review_box', 'post', 'side');
});

function eh_review_box($post) {
    wp_nonce_field('eh_review_' . $post->ID, 'eh_review_nonce');
    echo '<p>대회 후기 카테고리에서 사용합니다. 소개는 글 요약에, 목차는 본문 제목 2(H2)에 작성하세요.</p>';
    foreach (eh_review_fields() as $key=>$label) {
        $value = get_post_meta($post->ID, $key, true);
        printf('<p><label for="%s">%s</label>', esc_attr($key), esc_html($label));
        if ($key === '_eh_review_sport') {
            echo '<select class="widefat" id="_eh_review_sport" name="_eh_review_sport">';
            foreach ([''=>'전체 종목'] + eh_review_sports() as $slug=>$name) {
                printf('<option value="%s"%s>%s</option>', esc_attr($slug), selected($value, $slug, false), esc_html($name));
            }
            echo '</select>';
        } else {
            printf('<input class="widefat" id="%1$s" name="%1$s" value="%2$s">', esc_attr($key), esc_attr($value));
        }
        echo '</p>';
    }
    echo '<p class="description">빈 항목은 표시하지 않습니다. 개최일은 2027.01.03 (일)처럼 입력하세요.</p>';
}

add_action('save_post_post', static function ($id) {
    $nonce = $_POST['eh_review_nonce'] ?? '';
    if (!is_string($nonce) || !wp_verify_nonce(wp_unslash($nonce), 'eh_review_' . $id) ||
        wp_is_post_autosave($id) || wp_is_post_revision($id) || !current_user_can('edit_post', $id)) return;
    foreach (eh_review_fields() as $key=>$label) {
        if (!isset($_POST[$key]) || !is_string($_POST[$key])) continue;
        $text = eh_review_field_value(wp_unslash($_POST[$key]), $key);
        if ($text !== '') update_post_meta($id, $key, wp_slash($text));
        else delete_post_meta($id, $key);
    }
});

add_action('init', static function () {
    register_post_meta('post', '_eh_review_layout', [
        'single' => true, 'type' => 'string', 'description' => '대회 후기 편집본',
        'show_in_rest' => ['schema' => ['context' => ['edit']]],
        'auth_callback' => static function ($allowed, $key, $id, $user) {
            return user_can($user, 'edit_post', $id);
        },
    ]);
});

// Read headings from WordPress's rendered HTML so blocks, shortcodes and classic
// content stay intact. Only add IDs/classes to the response, never to saved HTML.
function eh_review_chapters($html, $labels) {
    $processor = new WP_HTML_Tag_Processor($html);
    $toc = [];
    $ids = [];
    while ($processor->next_tag('H2')) {
        $num = count($toc) + 1;
        $anchor = $processor->get_attribute('id');
        if (!is_string($anchor) || $anchor === '' || isset($ids[$anchor])) {
            $anchor = 'eh-chapter-' . $num;
            while (isset($ids[$anchor])) $anchor .= '-2';
            $processor->set_attribute('id', $anchor);
        }
        $ids[$anchor] = true;
        $processor->add_class('eh-chapter');
        $text = '';
        while ($processor->next_token()) {
            if ($processor->get_tag() === 'H2' && $processor->is_tag_closer()) break;
            if ($processor->get_token_type() === '#text') $text .= $processor->get_modifiable_text();
        }
        $text = trim(preg_replace('/\s+/u', ' ', $text));
        $saved = $labels[$anchor] ?? null;
        if (is_array($saved) && ($saved[0] ?? null) === $text && is_string($saved[1] ?? null)) {
            $text = $saved[1];
        }
        $toc[] = ['id'=>$anchor, 'nav'=>$text !== '' ? $text : '구간 ' . $num];
    }
    return [$processor->get_updated_html(), $toc];
}

function eh_review_data() {
    $id = get_queried_object_id();
    if (!is_singular('post') || !$id || !in_category('race-review', $id) || post_password_required($id)) {
        return null;
    }
    $post = get_post($id);
    $raw = get_post_meta($id, '_eh_review_layout', true);
    $meta = is_string($raw) ? json_decode($raw, true) : null;
    if (!is_array($meta)) $meta = [];

    // Preserve the published 1.4.2 view until each post is converted to native blocks.
    if (isset($meta['source'], $meta['sections']) && is_array($meta['sections']) &&
        array_keys($meta['sections']) === [0,1,2,3] && $meta['source'] === hash('sha256', $post->post_content)) {
        foreach (['title','deck','date','place','distance','sport'] as $key) {
            if (!is_string($meta[$key] ?? null)) return null;
        }
        foreach ($meta['sections'] as $section) {
            foreach (['nav','heading','body'] as $key) {
                if (!is_string($section[$key] ?? null)) return null;
            }
        }
        return $meta;
    }

    $short = ($meta['original_title'] ?? null) === $post->post_title && is_string($meta['title'] ?? null);
    $data = [
        'title'=>$short ? $meta['title'] : $post->post_title,
        'deck'=>$post->post_excerpt,
        'sections'=>[], 'nav'=>is_array($meta['nav'] ?? null) ? $meta['nav'] : [],
        'cover'=>(int)($meta['cover'] ?? 0),
    ];
    foreach (eh_review_fields() as $key=>$label) {
        $data[substr($key, strlen('_eh_review_'))] = get_post_meta($id, $key, true);
    }
    return $data;
}

add_action('wp_enqueue_scripts', static function () {
    if (!eh_review_data()) return;
    $version = wp_get_theme()->get('Version');
    wp_enqueue_style('eh-review', get_theme_file_uri('assets/review.css'), [], $version);
    wp_enqueue_script('eh-review', get_theme_file_uri('assets/review.js'), [], $version, true);
});

add_filter('pre_render_block', static function ($output, $block) {
    if ($output !== null || $block['blockName'] !== 'core/group' ||
        ($block['attrs']['className'] ?? '') !== 'eh-single' || !($data = eh_review_data())) return $output;

    $id = get_queried_object_id();
    $category = get_category_link(get_category_by_slug('race-review'));
    $anchors = ['start', 'course', 'verdict', 'tips'];
    $content = '';
    if ($data['sections']) {
        $toc = [];
        foreach ($data['sections'] as $index=>$section) {
            $toc[] = ['id'=>$anchors[$index], 'nav'=>$section['nav']];
        }
    } else {
        $rendered = apply_filters('the_content', get_the_content(null, false, $id));
        [$content, $toc] = eh_review_chapters($rendered, $data['nav']);
    }
    $type = eh_review_sports()[$data['sport']] ?? '';
    $sport = $data['sport'] === 'festival' ? '' : $type;
    $url = 'https://www.endurohub.kr/races?status=registration_open&period=upcoming';
    if ($sport) $url = add_query_arg('sport', $data['sport'], $url);
    $label = $sport ? $sport . ' 대회' : '대회';
    $date = preg_split('/ (?=\([월화수목금토일]\)$)/u', $data['date'], 2);
    $related = get_posts(['category_name'=>'race-review', 'post__not_in'=>[$id], 'numberposts'=>2, 'has_password'=>false]);
    ob_start();
    ?>
    <main class="race-article" id="top">
    <article>
    <header class="intro">
        <div class="summary">
            <div class="rmeta"><a href="<?= esc_url($category) ?>">대회 후기</a>
                <?php if ($type) : ?><span><?= esc_html($type) ?></span><?php endif; ?>
                <time datetime="<?= esc_attr(get_the_date('Y-m-d', $id)) ?>"><?= esc_html(get_the_date('Y.m.d', $id)) ?> 발행</time>
            </div>
            <h1><?= esc_html($data['title']) ?></h1>
            <?php if ($data['deck']) : ?><p class="deck"><?= esc_html($data['deck']) ?></p><?php endif; ?>
        </div>
        <?php if (has_post_thumbnail($id)) : ?>
        <figure><?= get_the_post_thumbnail($id, 'full', ['loading'=>'eager','fetchpriority'=>'high']) ?></figure>
        <?php endif; ?>
        <?php if ($data['date'] || $data['place'] || $data['distance']) : ?>
        <dl class="facts">
            <?php if ($data['date']) : ?><div><dt>개최일</dt><dd><?= esc_html($date[0]) ?> <span><?= esc_html($date[1] ?? '') ?></span></dd></div><?php endif; ?>
            <?php if ($data['place']) : ?><div><dt>장소</dt><dd><?= esc_html($data['place']) ?></dd></div><?php endif; ?>
            <?php if ($data['distance']) : ?><div><dt>종목</dt><dd><?= esc_html($data['distance']) ?></dd></div><?php endif; ?>
        </dl>
        <?php endif; ?>
    </header>
    <div class="reading">
        <aside>
            <?php if ($toc) : ?>
            <nav aria-label="후기 목차"><strong>이 글의 목차</strong><div class="jump">
            <?php foreach ($toc as $n=>$section) : ?>
                <a href="#<?= esc_attr($section['id']) ?>"<?= $n === 0 ? ' aria-current="location"' : '' ?>><?= esc_html($section['nav']) ?></a>
            <?php endforeach; ?>
            </div></nav>
            <?php endif; ?>
            <div class="aside-races"><b>다음 <?= esc_html($label) ?> 찾기</b>
                <p>거리와 지역을 골라 접수 중인<br> 대회를 확인해 보세요.</p>
                <a class="runlink" href="<?= esc_url($url) ?>"><?= esc_html($label) ?> 보기</a>
            </div>
        </aside>
        <div class="story">
        <?php foreach ($data['sections'] as $n=>$section) : ?>
            <section id="<?= esc_attr($anchors[$n]) ?>">
                <h2><span>0<?= (int)$n + 1 ?></span><?= esc_html($section['heading']) ?></h2>
                <?= wp_kses_post($section['body']) ?>
            </section>
        <?php endforeach; ?>
        <?php if (!$data['sections']) : ?>
            <div class="eh-prose"><?= $content ?></div>
        <?php endif; ?>
        <?php if (has_post_thumbnail($id) && ($data['sections'] || $data['cover'] === get_post_thumbnail_id($id))) : ?>
            <small class="cover-credit">대표 이미지는 대회 분위기를 AI로 재현했습니다.</small>
        <?php endif; ?>
            <div class="mobile-race"><a class="runlink" href="<?= esc_url($url) ?>">접수 중인 <?= esc_html($label) ?> 보기</a></div>
        </div>
    </div>
    </article>
    <section class="readmore">
        <div><h2>다른 대회 후기</h2><a href="<?= esc_url($category) ?>">전체 보기</a></div>
        <?php foreach ($related as $other) : ?>
            <a href="<?= esc_url(get_permalink($other)) ?>"><?= esc_html(get_post_meta($other->ID, '_eh_home_title', true) ?: get_the_title($other)) ?><time><?= esc_html(get_the_date('Y.m.d', $other)) ?></time></a>
        <?php endforeach; ?>
    </section>
    </main>
    <?php
    return ob_get_clean();
}, 10, 2);
