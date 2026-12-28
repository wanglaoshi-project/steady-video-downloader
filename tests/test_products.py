"""Synthetic product pages only. Never send clipboard data to a website."""

import json

import pytest
import requests

from steady import products
from steady.products import (
    inspect_product,
    is_product,
    parse_product_html,
    safe_asset_url,
)

TAOBAO = "https://item.taobao.com/item.htm?id=1234567"
SHORT = "https://e.tb.cn/h.example"
MAIN = "https://img.alicdn.com/imgextra/i1/main.jpg"
SKU = "https://cbu01.alicdn.com/img/ibank/blue.jpg"
DETAIL = "https://img.alicdn.com/imgextra/i2/detail.png"
VIDEO = "https://gv.videocdn.alibaba.com/path/hd.mp4?bizCode=demo"


@pytest.mark.parametrize(
    "url",
    [
        TAOBAO,
        SHORT,
        "https://m.tb.cn/h.example",
        "https://h5.m.taobao.com/awp/core/detail.htm?id=123456",
        "https://detail.tmall.com/item.htm?id=123456",
        "https://detail.1688.com/offer/123456.html",
        "https://m.1688.com/share/offer.html?offerId=123456",
        "https://qr.1688.com/s/abc",
        "https://turkish.alibaba.com/product-detail/Test_123456.html",
        "https://www.alibaba.com/product-introduction/Test_123456.html",
        "https://m.alibaba.com/x/abc",
    ],
)
def test_product_links(url):
    assert is_product(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.taobao.com/",
        "https://www.alibaba.com/wholesale/bags.html",
        "https://www.douyin.com/video/123456",
        "https://not1688.com/offer/123456.html",
        "https://item.taobao.com.evil.test/item.htm?id=123456",
        "https://user@item.taobao.com/item.htm?id=123456",
        "https://detail.1688.com:9000/offer/123456.html",
        "https://img.alicdn.com.evil.test/p.png",
        "https://cdn.invalid\\@img.alicdn.com/p.png",
        "https://a@img.alicdn.com/p.png",
        "https://img.alicdn.com:8000/p.png",
        "https://img.alicdn.com/\nphoto.png",
        "http://img.alicdn.com/p.png",
        "file:///photo.jpg",
        "https://[",
        "",
    ],
)
def test_reject_unrelated_or_invalid_links(url):
    assert not is_product(url)
    assert not safe_asset_url(url)


def test_copied_page_excludes_recommendations_reviews_and_placeholders():
    page = f"""
        <title>Generic title</title><h1>蓝色 &amp; 白色</h1>
        <div class="gallery">
         <img src="{MAIN}_960x960q80.jpg_.webp">
         <img src="{MAIN}">
         <img src="https://img.alicdn.com/tracker.jpg" width="1">
         <img src="https://img.alicdn.com/a-tps-30-30.png">
         <img src="https://unrelated.invalid/shop.jpg">
        </div>
        <div id="J_isku"><a title="蓝色" style="background-image:url('{SKU}_80x80.jpg')"></a></div>
        <div class="module_description">
         <img src="data:image/png,..." data-ks-lazyload="//img.alicdn.com/imgextra/i2/detail.png">
         <video><source src="{VIDEO}"></video>
        </div>
        <div class="recommended"><img class="gallery" src="{SKU}?ad=1"></div>
        <div class="reviews"><img class="sku" src="{SKU}?buyer=1"></div>
    """
    assert parse_product_html(page) == {
        "title": "蓝色 & 白色",
        "assets": [
            {"kind": "main", "url": MAIN},
            {"kind": "sku", "url": SKU, "label": "蓝色"},
            {"kind": "detail", "url": DETAIL},
            {"kind": "video", "url": VIDEO},
        ],
    }


def test_clipboard_without_css_uses_visible_section_headings():
    html = f"""
    <img src="{MAIN}">
    <span>颜色分类：</span><img alt="蓝色" src="{SKU}">
    <div>商品详情</div><img src="{DETAIL}">
    <p>猜你喜欢</p><img src="{MAIN}?advert=1">
    """
    assert parse_product_html(html, TAOBAO) == {
        "title": "商品 1234567",
        "assets": [
            {"kind": "sku", "url": SKU, "label": "蓝色"},
            {"kind": "detail", "url": DETAIL},
            {"kind": "main", "url": MAIN},
        ],
    }


def test_taobao_thumbnail_and_lazy_description():
    html = f"""
        <img id="J_ImgBooth" srcset="{MAIN}_100x100.jpg 100w, {MAIN}_720x720q80.jpg 720w">
        <div class="descV8-container"><img data-lazyload-src="{DETAIL}"></div>
        <div id="J_DivItemDesc"><img data-original="{DETAIL}"></div>
    """
    assert parse_product_html(html)["assets"] == [
        {"kind": "main", "url": MAIN},
        {"kind": "detail", "url": DETAIL},
    ]


def test_international_product_with_variants_and_multiple_video_encodings():
    full = "https://sc04.alicdn.com/kf/test.jpg"
    value = {
        "name": "蓝",
        "hotIconUrl": full + "?ignore=1",
        "originImage": SKU,
        "smallImage": SKU + "_100x100.jpg",
    }
    product = {
        "subject": "衣服",
        "mediaItems": [
            {"imageUrl": {"big": full, "normal": full + "_350x350.jpg"}},
            {
                "videoCoverUrl": full,
                "videoUrl": {
                    "sd": {"videoUrl": VIDEO.replace("hd.", "sd.")},
                    "hd": {"videoUrl": VIDEO},
                },
            },
        ],
        "sku": {
            "skuAttrs": [{"values": [value]}],
            "skuSummaryAttrs": [{"values": [value]}],
        },
    }
    data = json.dumps({"globalData": {"product": product, "seller": {"image": DETAIL}}})
    html = f"""
        <script>window.timer=Date.now(); window.detailData = {data};</script>
        <div data-testid="main-image-thumbnail" style="background-image:url(//s.alicdn.com/@sc04/kf/test.jpg_80x80.jpg)"></div>
        <button data-testid="pc-purchase-sku-option"><img width="48" height="48" alt="蓝" src="{SKU}_100x100.jpg"/></button>
        <img aria-hidden="true" src="{DETAIL}"/>
    """
    assert parse_product_html(html) == {
        "title": "衣服",
        "assets": [
            {"kind": "main", "url": full},
            {"kind": "video", "url": VIDEO},
            {"kind": "sku", "url": SKU, "label": "蓝"},
        ],
    }


def test_nested_taobao_item_state_with_description_html():
    state = {
        "item": {"title": "测试服装", "images": [MAIN]},
        "skuBase": {"props": [{"values": [{"name": "蓝", "image": SKU}]}]},
        "descContent": f'<img data-src="{DETAIL}">',
        "videoInfo": {"playUrl": "https://cloud.video.taobao.com/play/u/1/p/1"},
        "recommendations": [{"images": [MAIN + "?other"]}],
    }
    result = parse_product_html(
        f"<script>window.__DATA__={json.dumps(state)};</script>"
    )
    assert result["title"] == "测试服装"
    assert [a["kind"] for a in result["assets"]] == ["main", "sku", "detail", "video"]


def test_meta_and_product_schema_preserve_signed_url():
    path = MAIN + "_100x100.jpg?code=123&data=abc"
    schema = {
        "@type": "Product",
        "name": "杯子",
        "image": [{"@type": "ImageObject", "url": path}],
        "video": {"@type": "VideoObject", "contentUrl": VIDEO},
    }
    html = f"""<meta property="og:image" content="{path.replace("&", "&amp;")}">
        <script type="application/ld+json">{json.dumps(schema)}</script>"""
    assert parse_product_html(html) == {
        "title": "杯子",
        "assets": [{"kind": "main", "url": path}, {"kind": "video", "url": VIDEO}],
    }


def test_limits(monkeypatch):
    with pytest.raises(ValueError, match="300"):
        parse_product_html("".join(f'<img src="{MAIN}?n={i}">' for i in range(301)))
    monkeypatch.setattr(products, "_MAX_HTML", 10)
    with pytest.raises(ValueError, match="过大"):
        parse_product_html("测" * 4)


@pytest.fixture
def pages(monkeypatch):
    calls = []
    routes = {
        SHORT: (302, TAOBAO),
        TAOBAO: (
            200,
            f'<meta charset="gbk"><h1>衣服</h1><img src="{MAIN}">'.encode("gbk"),
        ),
    }

    def get(session, url, **kwargs):
        assert not session.trust_env
        assert kwargs["allow_redirects"] is False
        assert kwargs["stream"] is True
        calls.append(url)
        result = routes[url]
        if isinstance(result, Exception):
            raise result
        status, value = result
        response = requests.Response()
        response.url = url
        response.status_code = status
        if status == 302:
            response.headers["Location"] = value
            value = b""
        response._content = value
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    return calls, routes


def test_short_link_and_legacy_encoding(pages):
    calls, _ = pages
    assert inspect_product(SHORT) == {
        "title": "衣服",
        "assets": [{"kind": "main", "url": MAIN}],
    }
    assert calls == [SHORT, TAOBAO]


@pytest.mark.parametrize(
    "result",
    [
        (302, "https://evil.test/?secret"),
        (302, "https://[secret"),
        (302, "https://login.taobao.com/?secret"),
        (403, b"secret"),
        (
            200,
            b'<html><title>Login</title><script>window.x = "secret";</script></html>',
        ),
        requests.Timeout("secret"),
    ],
)
def test_no_access_does_not_follow_remote_redirects_or_leak_details(pages, result):
    calls, routes = pages
    routes[TAOBAO] = result
    with pytest.raises(ValueError, match="商品素材") as error:
        inspect_product(TAOBAO)
    assert "secret" not in str(error.value)
    assert calls == [TAOBAO]
