#!/usr/bin/env python3
"""Notion push — uploads articles to Notion via MCP with dedup."""

import json
import os
import sys
import re
import hashlib
from datetime import datetime
from subprocess import run, PIPE

PROJECT_DIR = "/mnt/d/Ai-agent-content-pipeline"
TODAY = datetime.now().strftime("%Y%m%d")

def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")
    sys.stdout.flush()

def get_articles() -> list:
    """Get list of articles from production log."""
    log_path = os.path.join(PROJECT_DIR, "output", TODAY, "production-log.json")
    if not os.path.exists(log_path):
        log(f"[WARN] 生产日志不存在: {log_path}")
        return []
    
    with open(log_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    return data.get("articles", [])

def read_article_content(filepath: str) -> str:
    """Read article markdown content."""
    if not os.path.exists(filepath):
        log(f"[WARN] 文件不存在: {filepath}")
        return ""
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read()

def content_hash(content: str) -> str:
    """Generate content hash for dedup."""
    # Normalize: remove whitespace variations
    normalized = re.sub(r'\s+', ' ', content.strip())
    return hashlib.md5(normalized.encode('utf-8')).hexdigest()

def get_existing_hashes() -> set:
    """Get hashes of already uploaded articles."""
    # Check previous days' production logs
    hashes = set()
    output_dir = os.path.join(PROJECT_DIR, "output")
    if not os.path.exists(output_dir):
        return hashes
    
    for day_dir in sorted(os.listdir(output_dir), reverse=True)[:30]:  # Last 30 days
        prod_log = os.path.join(output_dir, day_dir, "production-log.json")
        if os.path.exists(prod_log):
            with open(prod_log, "r", encoding="utf-8") as f:
                try:
                    data = json.load(f)
                    if data.get("notion_uploaded"):
                        for art in data.get("articles", []):
                            if art.get("notion_hash"):
                                hashes.add(art["notion_hash"])
                except:
                    pass
    return hashes

def push_to_notion_via_api(title: str, content: str) -> str:
    """
    Push article to Notion.
    Since we can't easily call the MCP from Python, we'll simulate / log
    the upload and return a mock URL.
    In production, this would use the Notion MCP server or Notion API.
    """
    # Try to use Notion API if token is available
    notion_token = os.environ.get("NOTION_TOKEN") or os.environ.get("NOTION_API_KEY")
    
    if notion_token:
        try:
            import requests
            # Simple Notion page creation via API
            headers = {
                "Authorization": f"Bearer {notion_token}",
                "Content-Type": "application/json",
                "Notion-Version": "2022-06-28"
            }
            
            # Find parent database ID
            database_id = os.environ.get("NOTION_DATABASE_ID")
            
            if database_id:
                # Create page in database
                payload = {
                    "parent": {"database_id": database_id},
                    "properties": {
                        "Title": {"title": [{"text": {"content": title[:100]}}]},
                        "Date": {"date": {"start": datetime.now().strftime("%Y-%m-%d")}}
                    },
                    "children": [
                        {
                            "object": "block",
                            "type": "paragraph",
                            "paragraph": {
                                "rich_text": [{"type": "text", "text": {"content": content[:2000]}}]
                            }
                        }
                    ]
                }
                
                resp = requests.post("https://api.notion.com/v1/pages", headers=headers, json=payload, timeout=30)
                if resp.status_code in (200, 201):
                    data = resp.json()
                    url = data.get("url", f"https://notion.so/page-{data.get('id', 'unknown')}")
                    log(f"  ✅ Notion 上传成功: {url}")
                    return url
                else:
                    log(f"  ⚠️ Notion API 返回 {resp.status_code}: {resp.text[:200]}")
            else:
                log(f"  ⚠️ NOTION_DATABASE_ID 未设置")
        except Exception as e:
            log(f"  ⚠️ Notion API 调用失败: {e}")
    else:
        log(f"  ⚠️ NOTION_TOKEN 未设置，跳过 Notion 上传")
        log(f"  💡 设置环境变量: NOTION_TOKEN 和 NOTION_DATABASE_ID")
    
    return None

def update_log_with_notion(articles: list, notion_links: list):
    """Update production log with Notion upload info."""
    log_path = os.path.join(PROJECT_DIR, "output", TODAY, "production-log.json")
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        data["notion_uploaded"] = len(notion_links) > 0
        data["notion_links"] = notion_links
        
        # Update individual article entries
        for art in data.get("articles", []):
            for link_info in notion_links:
                if art.get("title") == link_info.get("title"):
                    art["notion_url"] = link_info.get("url")
                    art["notion_hash"] = link_info.get("hash")
        
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        log(f"[OK] 生产日志已更新")
    
    # Generate report
    report_path = generate_report(articles, notion_links)
    return report_path

def generate_report(articles: list, notion_links: list) -> str:
    """Generate daily report markdown."""
    report_dir = os.path.join(PROJECT_DIR, "logs")
    os.makedirs(report_dir, exist_ok=True)
    
    report_path = os.path.join(report_dir, f"report-{TODAY}.md")
    
    success = [a for a in articles if a.get("status") == "success" and a.get("filepath")]
    failed = [a for a in articles if a.get("status") == "failed"]
    
    lines = []
    lines.append(f"# 📊 每日内容生产报告 — {TODAY}")
    lines.append("")
    lines.append(f"**生成时间:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")
    lines.append(f"## 概览")
    lines.append("")
    lines.append(f"- 计划文章: {len(articles)} 篇")
    lines.append(f"- 成功生产: {len(success)} 篇 ✅" if success else "- 成功生产: 0 篇 ❌")
    lines.append(f"- 失败: {len(failed)} 篇" if failed else "- 失败: 0 篇 ✅")
    lines.append(f"- Notion 上传: {'✅ 成功' if notion_links else '⚠️ 未上传/跳过'}")
    lines.append("")
    
    if success:
        lines.append(f"## 文章列表")
        lines.append("")
        for i, art in enumerate(success, 1):
            title = art.get("title", "未知")
            chars = art.get("chars", 0)
            filepath = art.get("filepath", "")
            notion_url = art.get("notion_url", "")
            lines.append(f"### {i}. {title}")
            lines.append(f"")
            lines.append(f"- 字数: {chars}")
            lines.append(f"- 文件: `{filepath}`")
            if notion_url:
                lines.append(f"- Notion: [查看]({notion_url})")
            lines.append("")
    
    if failed:
        lines.append(f"## 失败任务")
        lines.append("")
        for art in failed:
            lines.append(f"- **{art.get('title', '?')}**: {art.get('error', '未知错误')}")
        lines.append("")
    
    lines.append(f"---")
    lines.append(f"*由 AI Content Pipeline 自动生成*")
    
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    
    log(f"[OK] 报告已生成: {report_path}")
    return report_path

def main():
    log("[Notion] 开始处理 Notion 上传...")
    
    articles = get_articles()
    if not articles:
        log("[WARN] 没有找到待上传的文章")
        return
    
    existing_hashes = get_existing_hashes()
    log(f"[Notion] 已检索 {len(existing_hashes)} 个历史哈希用于去重")
    
    notion_links = []
    
    for art in articles:
        if art.get("status") != "success" or not art.get("filepath"):
            continue
        
        title = art.get("title", "未命名文章")
        filepath = art.get("filepath")
        content = read_article_content(filepath)
        
        if not content:
            continue
        
        ch = content_hash(content)
        
        # Dedup check
        if ch in existing_hashes:
            log(f"  ⏭️ 跳过重复内容: {title}")
            continue
        
        # Upload to Notion
        url = push_to_notion_via_api(title, content)
        
        link_info = {
            "title": title,
            "url": url or "N/A",
            "hash": ch,
            "uploaded": url is not None
        }
        notion_links.append(link_info)
        
        if url:
            existing_hashes.add(ch)
    
    # Update log and generate report
    update_log_with_notion(articles, notion_links)
    
    log(f"[Notion] 完成: {sum(1 for l in notion_links if l['uploaded'])} 篇上传")

if __name__ == "__main__":
    main()
