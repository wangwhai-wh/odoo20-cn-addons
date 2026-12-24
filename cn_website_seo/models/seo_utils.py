# -*- coding: utf-8 -*-
"""航站楼式的纯函数工具箱：HTML 分析 + 关键词命中判断，供页面体检复用。"""
import html as html_lib
import re

_BLOCK_RE = re.compile(r'<(script|style)\b.*?</\1>', re.I | re.S)
_TAG_RE = re.compile(r'<[^>]+>')
_H1_RE = re.compile(r'<h1\b[^>]*>(.*?)</h1>', re.I | re.S)
_H2_RE = re.compile(r'<h2\b[^>]*>(.*?)</h2>', re.I | re.S)
_IMG_RE = re.compile(r'<img\b[^>]*>', re.I)
_ALT_RE = re.compile(r'\balt\s*=\s*(["\'])(.*?)\1', re.I | re.S)
_A_HREF_RE = re.compile(r'<a\b[^>]*?href\s*=\s*(["\'])(.*?)\1', re.I | re.S)
_CJK_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
_WORD_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9\-_\.]*')

MIN_TITLE, MAX_TITLE = 15, 60
MIN_DESC, MAX_DESC = 60, 160
MIN_BODY = 300


def to_text(arch):
    """HTML → 纯文本（去掉 script/style 与标签，反转义实体）。"""
    if not arch:
        return ''
    if not isinstance(arch, str):
        return ''
    txt = _BLOCK_RE.sub(' ', arch)
    txt = _TAG_RE.sub(' ', txt)
    txt = html_lib.unescape(txt)
    return re.sub(r'\s+', ' ', txt).strip()


def char_count(text):
    """中文字数 + 英文单词数，中文站按「字」算比按空格分词更贴近实际。"""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    words = len(_WORD_RE.findall(_CJK_RE.sub(' ', text)))
    return cjk + words


def _first_inner(regex, arch):
    m = regex.search(arch or '')
    if not m:
        return ''
    return to_text(m.group(1))


def analyze(arch):
    """一次解析出体检要用的所有指标。"""
    arch = arch or ''
    text = to_text(arch)
    imgs = _IMG_RE.findall(arch)
    alt_ok = 0
    for tag in imgs:
        m = _ALT_RE.search(tag)
        if m and m.group(2).strip():
            alt_ok += 1
    hrefs = [m.group(2).strip() for m in _A_HREF_RE.finditer(arch)]
    internal = len([
        h for h in hrefs
        if h and not h.startswith(('http://', 'https://', 'mailto:', 'tel:', '#', 'javascript:'))
    ])
    external = len([h for h in hrefs if h.startswith(('http://', 'https://'))])
    return {
        'text': text,
        'char_count': char_count(text),
        'img_total': len(imgs),
        'img_alt': alt_ok,
        'links_internal': internal,
        'links_external': external,
        'h1': _first_inner(_H1_RE, arch),
        'h2_count': len(_H2_RE.findall(arch)),
    }


def hit(text, keyword):
    """关键词是否命中（忽略大小写、忽略首尾空格）。"""
    if not text or not keyword:
        return False
    return keyword.strip().lower() in text.lower()
