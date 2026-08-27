#!/usr/bin/env python3
"""
gzh_tool.py — 微信公众号搜索 / 正文抓取 底层工具（供上层 SOP 技能调用，不直接面向用户）。

设计目标：给上层 skill（wechat-gzh-research）提供纯 JSON 输入输出的两个原子能力：
  1. search  : 关键词搜索公众号文章（列表 + 元数据，不含正文）
  2. content : 按 workUuid 抓取单篇文章完整正文

复用已验证可用的 RedFoxHub API：
  - POST https://redfox.hk/story/api/gzhData/searchArticle
  - POST https://redfox.hk/story/api/gzhData/queryWork
鉴权优先级：--api-key > 环境变量 REDFOX_API_KEY > ~/.qoder/apis/redfox.json（与
已安装的 gzh-search-crawler skill 共用同一份 key 配置，无需重复配置）。

用法：
  python gzh_tool.py search "关键词" [--count 20]
  python gzh_tool.py content <workUuid>

两个子命令都只向 stdout 输出一个 JSON 对象，成功时 {"ok": true, ...}，
失败时 {"ok": false, "error": "..."} 并以非零码退出，方便调用方（上层 SOP）
用程序化方式判断成败并决定下一步（换关键词 / 重试 / 提示用户）。
"""

import argparse
import json
import os
import sys
import time

import requests

SEARCH_URL = "https://redfox.hk/story/api/gzhData/searchArticle"
DETAIL_URL = "https://redfox.hk/story/api/gzhData/queryWork"
SEARCH_SOURCE = "公众号搜索爬虫-GitHub"
DETAIL_SOURCE = "公众号投资博主蒸馏-GitHub"
ENV_KEY = "REDFOX_API_KEY"
CONFIG_PATH = os.path.expanduser("~/.qoder/apis/redfox.json")
KEYWORD_MAX_CHARS = 10


def get_api_key(cli_key=None):
    if cli_key:
        return cli_key
    env_key = os.environ.get(ENV_KEY)
    if env_key:
        return env_key
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            key = data.get("api_key") or data.get(ENV_KEY)
            if key:
                return key
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return None


def fail(message, code=1):
    print(json.dumps({"ok": False, "error": message}, ensure_ascii=False))
    sys.exit(code)


def _uid(article):
    return article.get("workUuid") or article.get("uuid") or ""


def _fetch_batch(session, keyword, offset):
    """One page of the real API. Payload/response shape verified against the
    bundled gzh-search-crawler skill's own implementation: the API ignores an
    arbitrary "count" field entirely — pagination is offset-driven, page size
    is server-controlled (~20/page), and the caller must accumulate pages."""
    payload = {"keyword": keyword, "offset": offset, "sortType": "default", "source": SEARCH_SOURCE}
    resp = session.post(SEARCH_URL, json=payload, timeout=20)
    result = resp.json()
    code = result.get("code")
    if code == 3108:
        # server-side rate limit; one short backoff-and-retry, matching upstream behaviour
        time.sleep(5)
        resp = session.post(SEARCH_URL, json=payload, timeout=20)
        result = resp.json()
        code = result.get("code")
    if code not in (200, 2000):
        raise RuntimeError(f"API 返回错误码 {code}：{result.get('msg', '(无详细信息)')}")
    data = result.get("data") or {}
    if isinstance(data, list):
        return {"articles": data, "hasMore": 0}
    return {"articles": data.get("list", []), "hasMore": data.get("hasMore", 0)}


def do_search(args):
    if len(args.keyword) > KEYWORD_MAX_CHARS:
        fail(
            f"关键词过长（{len(args.keyword)} 字符），API 限制不超过 "
            f"{KEYWORD_MAX_CHARS} 字符，请精简后重试：{args.keyword!r}"
        )

    api_key = get_api_key(args.api_key)
    if not api_key:
        fail(
            "未配置 API Key。请设置环境变量 REDFOX_API_KEY，或在 "
            f"{CONFIG_PATH} 写入 {{\"api_key\": \"ak_xxx\"}}"
        )

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json", "X-API-KEY": api_key})

    raw_articles = []
    seen_ids = set()
    offset = 0
    has_more = True
    batch_count = 0
    try:
        while len(raw_articles) < args.count and has_more and batch_count < 5:
            batch = _fetch_batch(session, args.keyword, offset)
            batch_count += 1
            new_count = 0
            for article in batch["articles"]:
                pid = _uid(article)
                if pid and pid not in seen_ids:
                    seen_ids.add(pid)
                    raw_articles.append(article)
                    new_count += 1
            has_more = batch["hasMore"] == 1
            offset += len(batch["articles"])
            if new_count == 0:
                break
            if len(raw_articles) < args.count:
                time.sleep(0.3)
    except Exception as exc:  # noqa: BLE001 - surface any failure to the caller as JSON
        fail(f"搜索请求失败：{exc}")
        return

    raw_articles = raw_articles[: args.count]

    articles = []
    for a in raw_articles:
        articles.append(
            {
                "workUuid": a.get("workUuid") or a.get("uuid"),
                "title": a.get("title"),
                "author": a.get("author"),
                "isOriginal": a.get("isOriginal"),
                "summary": a.get("summary"),
                "readCount": a.get("readCount"),
                "likeCount": a.get("likeCount"),
                "shareCount": a.get("shareCount"),
                "collectCount": a.get("collectCount"),
                "publishTime": a.get("publishTime"),
                "url": a.get("workUrl") or a.get("sourceUrl"),
            }
        )

    print(
        json.dumps(
            {"ok": True, "keyword": args.keyword, "count": len(articles), "articles": articles},
            ensure_ascii=False,
        )
    )


def do_content(args):
    api_key = get_api_key(args.api_key)
    if not api_key:
        fail(
            "未配置 API Key。请设置环境变量 REDFOX_API_KEY，或在 "
            f"{CONFIG_PATH} 写入 {{\"api_key\": \"ak_xxx\"}}"
        )

    session = requests.Session()
    session.headers.update({"Content-Type": "application/json", "X-API-KEY": api_key})
    try:
        resp = session.post(
            DETAIL_URL,
            json={"workUuid": args.work_uuid, "source": DETAIL_SOURCE},
            timeout=30,
        )
        result = resp.json()
    except Exception as exc:  # noqa: BLE001
        fail(f"正文请求失败：{exc}")
        return

    code = result.get("code")
    if code not in (200, 2000):
        fail(f"API 返回错误码 {code}：{result.get('msg', '(无详细信息)')}", code=2)
        return

    data = result.get("data", {})
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        fail("返回数据格式异常，未找到正文字段")
        return

    print(
        json.dumps(
            {
                "ok": True,
                "workUuid": args.work_uuid,
                "title": data.get("title"),
                "author": data.get("author"),
                "publishTime": data.get("publishTime"),
                "summary": data.get("summary"),
                "content": data.get("content"),
                "contentLength": len(data.get("content") or ""),
                "url": data.get("workUrl") or data.get("sourceUrl"),
            },
            ensure_ascii=False,
        )
    )


def main():
    parser = argparse.ArgumentParser(description="微信公众号搜索 / 正文抓取 底层工具")
    parser.add_argument("--api-key", help="覆盖自动检测到的 API Key")
    sub = parser.add_subparsers(dest="command", required=True)

    p_search = sub.add_parser("search", help="按关键词搜索公众号文章（不含正文）")
    p_search.add_argument("keyword", help=f"搜索关键词，不超过 {KEYWORD_MAX_CHARS} 个字符")
    p_search.add_argument("--count", type=int, default=20, help="返回条数，默认 20")
    p_search.set_defaults(func=do_search)

    p_content = sub.add_parser("content", help="按 workUuid 抓取单篇文章完整正文")
    p_content.add_argument("work_uuid", help="search 结果中的 workUuid 字段")
    p_content.set_defaults(func=do_content)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    if os.environ.get("PYTHONIOENCODING") is None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    main()
