"""Read public product pages and copied HTML without executing page scripts."""

import json
import re
from html import unescape
from html.parser import HTMLParser
from itertools import islice
from time import monotonic
from urllib.parse import urljoin, urlsplit

import requests

from .links import valid_url

_MAX_HTML = 12 * 1024 * 1024
_MAX_ASSETS = 300
_TOO_MANY = f"单件商品最多保存 {_MAX_ASSETS} 个素材，请只复制所需区域。"
_IMPORT = "请在浏览器打开商品，加载详情后全选复制，再到「商品素材」导入。"
_NO_ASSETS = "未找到可保存的商品图片或视频。" + _IMPORT
_CDNS = (
    "alicdn.com",
    "tbcdn.cn",
    "taobaocdn.com",
    "video.taobao.com",
    "video.1688.com",
    "videocdn.alibaba.com",
    "video.alibaba.com",
)


def _host(url):
    if (
        not isinstance(url, str)
        or not valid_url(url)
        or re.search(r"[\ud800-\udfff]", url)
    ):
        return ""
    p = urlsplit(url)
    if p.port is not None or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]+", p.hostname):
        return ""
    return p.hostname


def _domain(host, *names):
    return any(host == name or host.endswith("." + name) for name in names)


def safe_asset_url(url: str) -> bool:
    return _domain(_host(url), *_CDNS) and urlsplit(url).scheme == "https"


def is_product(url: str) -> bool:
    host = _host(url)
    if not host:
        return False
    path = urlsplit(url).path.lower()
    if host in ("e.tb.cn", "m.tb.cn", "s.click.taobao.com", "qr.1688.com"):
        return len(path) > 1
    if _domain(host, "taobao.com", "tmall.com", "tmall.hk"):
        return bool(re.search(r"/(?:item|detail)(?:[./]|$)", path))
    if _domain(host, "1688.com"):
        return bool(re.search(r"/(?:offer|product)(?:[./]|$)", path))
    if _domain(host, "alibaba.com"):
        return path.startswith(
            (
                "/product-detail/",
                "/product-introduction/",
                "/product/",
                "/p-detail/",
                "/x/",
            )
        )
    return False


def inspect_product(url: str) -> dict:
    if not is_product(url):
        raise ValueError("请使用淘宝、天猫、1688 或阿里巴巴国际站的商品链接。")
    deadline = monotonic() + 35
    try:
        with requests.Session() as session:
            session.trust_env = False
            for _ in range(5):
                url = urlsplit(url)._replace(scheme="https", fragment="").geturl()
                with session.get(
                    url,
                    allow_redirects=False,
                    stream=True,
                    timeout=(7, 12),
                    proxies=requests.utils.get_environ_proxies(url),
                    headers={"Accept": "text/html,application/xhtml+xml"},
                ) as response:
                    if response.is_redirect:
                        try:
                            url = urljoin(url, response.headers["Location"])
                        except ValueError:
                            break
                        if not is_product(url) or monotonic() > deadline:
                            break
                        continue
                    if response.status_code != 200:
                        break
                    body = bytearray()
                    for block in response.iter_content(65536):
                        body.extend(block)
                        if len(body) > _MAX_HTML:
                            raise ValueError("商品页面过大，请只复制商品区域后导入。")
                        if monotonic() > deadline:
                            raise requests.Timeout()
                    header = response.headers.get("Content-Type", "")
                    head = header + " " + body[:4096].decode("ascii", "ignore")
                    gb = re.search(
                        r"""charset\s*=\s*['"]?gb(?:k|2312|18030)""",
                        head,
                        re.IGNORECASE,
                    )
                    return parse_product_html(
                        body.decode("gb18030" if gb else "utf-8", "replace"), url
                    )
    except requests.RequestException:
        raise ValueError("无法连接商品页，请检查网络。" + _IMPORT) from None
    raise ValueError("商品页暂不可用或需要验证。" + _IMPORT)


_IMAGE = re.compile(r"\.(?:jpe?g|png|gif|webp|avif)$", re.IGNORECASE)
_RESIZE = re.compile(
    r"(\.(?:jpe?g|png|gif|webp|avif))"
    r"(?:_(?:\d+x\d+(?:[a-z]\d+)*|q\d+)?\.(?:jpe?g|png|webp|avif))+$",
    re.IGNORECASE,
)
_VIDEO = re.compile(r"\.(?:mp4|mov|webm|m4v|flv)$", re.IGNORECASE)
_SKIP = re.compile(
    r"recommend|related|suggest|similar|logo|avatar|icon|coupon|comment|"
    r"(?<!p)review|feedback|rating|seller|company|shop-card|footer|advert|qrcode|banner|"
    r"guess-you|猜你喜欢|相关推荐|买家秀|评价区",
    re.IGNORECASE,
)
_SKU = re.compile(
    r"sku|variant|variation|tb-prop|propvalue|color-option|saleprop", re.IGNORECASE
)
_DETAIL = re.compile(
    r"description|itemdesc|desccontent|descv\d+|detail[-_]?(?:content|image|desc)|"
    r"rich[-_]?text|(?:^|[\s_-])desc(?:$|[\s_-])",
    re.IGNORECASE,
)
_MAIN = re.compile(
    r"gallery|main[-_]?(?:image|img|pic)|pic[-_]?list|image[-_]?list|media[-_]?image|"
    r"tb-booth|tb-thumb|imgbooth|ulthumb|magnifier|preview[-_]?img|carousel|thumb[-_]?list|swiper",
    re.IGNORECASE,
)
_ASSIGN = re.compile(
    r"(?:window\.|(?:var|const|let)\s+)[\w.$]+\s*=\s*(?=[{\[])", re.ASCII
)
_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


def _asset(raw):
    if not isinstance(raw, str) or len(raw) > 16384:
        return None
    raw = unescape(raw.strip()).replace(r"\/", "/")
    if raw.startswith("//"):
        raw = "https:" + raw
    if raw.startswith("http://"):
        raw = "https:" + raw[5:]
    if not safe_asset_url(raw):
        return None
    parts = urlsplit(raw)
    path = parts.path
    if not parts.query:
        path = _RESIZE.sub(r"\1", path)
    if re.search(
        r"(?:-tps-\d+-\d+|/spacer|/blank|/loading|/logo)\.", path, re.IGNORECASE
    ):
        return None
    if not (_IMAGE.search(path) or _VIDEO.search(path) or "/play/" in path):
        return None
    return parts._replace(path=path, fragment="").geturl()


class _Product:
    def __init__(self):
        self.title = ""
        self.rank = 0
        self.assets = {}
        self.fallback = {}

    def name(self, text, rank):
        if isinstance(text, str) and text.strip() and rank > self.rank:
            self.title = " ".join(unescape(text).split())[:200]
            self.rank = rank

    def add(self, raw, kind, label=""):
        url = _asset(raw)
        if not url:
            return False
        p = urlsplit(url)
        if _VIDEO.search(p.path) or "/play/" in p.path:
            kind = "video"
        elif kind == "video":
            return False
        # The same photo occurs as s.alicdn.com/@sc04/kf/... and sc04.alicdn.com/kf/...
        key = re.sub(
            r"^https://s\.alicdn\.com/@([\w-]+)/", r"https://\1.alicdn.com/", url
        )
        bucket = self.assets
        if not kind:
            if p.hostname != "img.alicdn.com" and not re.search(
                r"/(?:kf|img/ibank|imgextra|bao/uploaded|i[0-9])/", p.path
            ):
                return False
            bucket = self.fallback
            kind = "main"
        if key not in bucket and len(bucket) >= _MAX_ASSETS:
            raise ValueError(_TOO_MANY)
        item = bucket.setdefault(key, {"url": url, "kind": kind})
        if kind == "sku" and isinstance(label, str) and label.strip():
            item["kind"] = kind
            item.setdefault("label", " ".join(label.split())[:80])
        return True

    def script(self, source):
        # Accept JSON only. Never evaluate JavaScript, even for pasted HTML.
        source = source.lstrip()
        starts = (
            [0]
            if source.startswith(("{", "["))
            else (m.end() for m in islice(_ASSIGN.finditer(source), 48))
        )
        for start in starts:
            try:
                data, _ = json.JSONDecoder().raw_decode(source, start)
            except (ValueError, RecursionError):
                continue
            self.walk(data)

    def walk(self, data, kind="", label="", depth=0):
        if depth > 36:
            return
        if isinstance(data, list):
            for item in data:
                self.walk(item, kind, label, depth + 1)
        elif isinstance(data, dict):
            schema = data.get("@type")
            if schema == "Product":
                self.name(data.get("name"), 4)
            elif schema == "VideoObject":
                kind = "video"
            elif schema and schema not in ("ImageObject", "ProductGroup", "WebPage"):
                return
            if kind == "sku":
                label = (
                    data.get("name")
                    or data.get("valueName")
                    or data.get("propValue")
                    or label
                )
            if kind == "video":
                # Several encodings of the same clip are listed in one map.
                for key in ("fhd", "hd", "hd_265", "sd", "sd_265", "ld"):
                    track = data.get(key)
                    if isinstance(track, dict) and self.add(
                        track.get("videoUrl"), "video"
                    ):
                        return
            for key, value in data.items():
                k = key.lower()
                if _SKIP.search(k) or k in (
                    "nodemap",
                    "breadcrumb",
                    "shop",
                    "offers",
                    "videocoverurl",
                ):
                    continue
                child = kind
                if k in (
                    "item",
                    "itemdo",
                    "product",
                    "iteminfomodel",
                    "offerinfo",
                    "iteminfo",
                ) and isinstance(value, dict):
                    self.name(
                        value.get("subject")
                        or value.get("title")
                        or value.get("itemTitle"),
                        4,
                    )
                if k in ("subject", "itemtitle", "producttitle"):
                    self.name(value, 3)
                if _SKU.search(k):
                    child = "sku"
                elif _DETAIL.search(k) or k in ("desc", "descimages", "detailpics"):
                    child = "detail"
                elif k in (
                    "video",
                    "videos",
                    "videoobject",
                    "videourl",
                    "mainvideo",
                    "videoinfo",
                    "playurl",
                    "videolist",
                    "videourls",
                    "mainvideourl",
                ):
                    child = "video"
                elif _MAIN.search(k) or k in (
                    "image",
                    "images",
                    "imageinfo",
                    "imageurl",
                    "imageurls",
                    "imageinfos",
                    "mediaitems",
                    "pics",
                    "picurl",
                    "itemimages",
                ):
                    child = kind or "main"
                self.walk(value, child, label, depth + 1)
        elif kind and isinstance(data, str):
            if kind == "detail" and "<img" in data.lower():
                _HTML(self, "detail").feed(data)
            elif data.startswith(("https:", "http:", "//")):
                self.add(data, kind, label)


class _HTML(HTMLParser):
    def __init__(self, result, initial=""):
        super().__init__()
        self.result = result
        self.frames = [("", initial, 0)]
        self.section = ""
        self.embedded = bool(initial)

    def handle_starttag(self, tag, attrs):
        a = {key: val or "" for key, val in attrs}
        _, kind, title_rank = self.frames[-1]
        context = " ".join(
            a.get(k, "")
            for k in (
                "id",
                "class",
                "data-testid",
                "data-module",
                "data-module-name",
                "data-name",
            )
        )
        if (
            kind == "skip"
            or _SKIP.search(context)
            or tag in ("footer", "nav", "style", "svg")
        ):
            kind = "skip"
        elif _SKU.search(context):
            kind = "sku"
        elif _DETAIL.search(context):
            kind = "detail"
        elif _MAIN.search(context) or a.get("itemprop") == "image":
            kind = "main"
        if tag == "title":
            title_rank = 1
        elif tag == "h1" or re.search(
            r"main[-_]?title|product[-_]?title|tb-title|d-title", context, re.IGNORECASE
        ):
            title_rank = 3
        if tag not in _VOID:
            if len(self.frames) > 512:
                raise ValueError("商品页面结构过深，请只复制商品区域。")
            self.frames.append((tag, kind, title_rank))
        if kind == "skip":
            return
        if tag == "meta":
            prop = (
                a.get("property") or a.get("name") or a.get("itemprop") or ""
            ).lower()
            if prop in ("og:title", "twitter:title", "name"):
                self.result.name(a.get("content"), 2)
            elif prop in ("og:image", "og:image:secure_url", "twitter:image", "image"):
                self.result.add(a.get("content"), "main")
            elif prop in (
                "og:video",
                "og:video:url",
                "og:video:secure_url",
                "contenturl",
            ):
                self.result.add(a.get("content"), "video")
        elif tag in ("video", "source", "img"):
            label = a.get("alt") or a.get("title")
            if not kind and (self.section == "skip" or a.get("aria-hidden") == "true"):
                return
            if label and re.search(
                r"logo$|^icon|头像|广告|二维码", label, re.IGNORECASE
            ):
                return
            if any(
                re.fullmatch(r"(?:[0-9]|1[0-9]|20)(?:px)?", a.get(key, ""))
                for key in ("height", "width")
            ):
                return
            for key in (
                "data-zoom-image",
                "data-ks-lazyload",
                "data-original",
                "data-lazyload",
                "data-lazy-src",
                "data-lazyload-src",
                "data-img",
                "data-src",
                "src",
            ):
                if self.result.add(a.get(key), kind or self.section, label):
                    break
            else:
                srcset = a.get("data-srcset") or a.get("srcset") or ""
                for option in reversed(srcset.split(",")):
                    parts = option.split()
                    if parts and self.result.add(parts[0], kind or self.section, label):
                        break
        if kind in ("sku", "detail", "main") and "style" in a:
            for raw in re.findall(
                r"""url\(\s*['"]?([^'")\s]+)""", a["style"], re.IGNORECASE
            ):
                self.result.add(raw, kind, a.get("title"))

    def handle_endtag(self, tag):
        for i in range(len(self.frames) - 1, 0, -1):
            if self.frames[i][0] == tag:
                del self.frames[i:]
                return

    def handle_data(self, text):
        tag, kind, rank = self.frames[-1]
        if kind == "skip":
            return
        if tag == "script":
            if not self.embedded:
                self.result.script(text)
        elif rank and not self.embedded:
            self.result.name(text, rank)
        elif len(text) < 80:
            section = text.strip().rstrip("：:").lower()
            if section in (
                "商品详情",
                "商品描述",
                "产品详情",
                "商品介绍",
                "product descriptions from the supplier",
                "product description",
            ):
                self.section = "detail"
            elif section in ("颜色分类", "颜色", "规格", "color", "colour", "款式"):
                self.section = "sku"
            elif _SKIP.search(section):
                self.section = "skip"


def parse_product_html(html: str, url: str = "") -> dict:
    if (
        not isinstance(html, str)
        or len(html) > _MAX_HTML
        or len(html.encode("utf-8", "replace")) > _MAX_HTML
    ):
        raise ValueError("商品页面过大，请只复制商品区域后导入。")
    product = _Product()
    parser = _HTML(product)
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, RecursionError):
        raise ValueError(_NO_ASSETS) from None
    assets = product.assets
    if not any(a["kind"] == "main" for a in assets.values()):
        for key, asset in product.fallback.items():
            assets.setdefault(key, asset)
    if not assets:
        raise ValueError(_NO_ASSETS)
    if len(assets) > _MAX_ASSETS:
        raise ValueError(_TOO_MANY)
    ident = re.search(
        r"(?:[?&](?:itemId|offerId|id)=|[/_])(\d{5,24})(?:[./&#]|$)", url, re.IGNORECASE
    )
    title = product.title or ("商品 " + ident[1] if ident else "商品素材")
    return {"title": title, "assets": list(assets.values())}
