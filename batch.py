#!/usr/bin/env python3
"""Batch article producer — generates articles serially using LLM."""

import json
import sys
import os
import re
import time
from datetime import datetime
from subprocess import run, PIPE

HERMES_BIN = os.path.expanduser("~/.local/bin/hermes")
PROJECT_DIR = "/mnt/d/Ai-agent-content-pipeline"
TODAY = datetime.now().strftime("%Y%m%d")
TODAY_FMT = datetime.now().strftime("%Y-%m-%d")

def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")
    sys.stdout.flush()

def load_plan(plan_path: str) -> dict:
    with open(plan_path, "r", encoding="utf-8") as f:
        return json.load(f)

def call_hermes(prompt: str, model: str = "deepseek/deepseek-v4-flash") -> str:
    """Call Hermes agent. Returns response text."""
    cmd = [HERMES_BIN, "chat", "-q", prompt, "-Q", "-m", model]
    try:
        result = run(cmd, capture_output=True, text=True, timeout=300)
        output = result.stdout or result.stderr
        output = re.sub(r'\033\[[0-9;]*m', '', output)
        # Strip Hermes warning/info lines
        lines = output.split('\n')
        lines = [l for l in lines if not l.startswith('⚠') and not l.startswith('session_id:')]
        output = '\n'.join(lines)
        return output.strip()
    except Exception as e:
        log(f"[ERROR] Hermes call failed: {e}")
        return ""

def produce_article(task: dict) -> str:
    """Generate article content using LLM."""
    title = task.get("title", "未命名文章")
    keywords = task.get("keywords", [])
    angle = task.get("angle", "")
    target_length = task.get("target_length", 1500)
    
    kw_str = "、".join(keywords) if keywords else "AI工具"
    
    prompt = f"""你是一位资深 AI 科技领域内容创作者。请撰写一篇高质量中文文章。

## 标题
{title}

## 关键词
{kw_str}

## 切入角度
{angle}

## 要求
- 目标字数：{target_length} 字左右
- 语言风格：专业但不晦涩，有实用价值
- 结构：引人入胜的开头 → 2-4 个核心段落（用小标题分段）→ 总结/行动号召
- 内容要求：具体、可操作、有案例或数据支撑
- 格式：纯 Markdown，一级标题用 #，二级标题用 ##
- 必须原创，不要以"As an AI"之类的开头
- 面向中文读者，语言流畅自然

请直接输出文章内容，不要额外说明。"""
    
    log(f"  ✍️ 正在生成: {title}")
    content = call_hermes(prompt)
    
    if not content or len(content) < 200:
        log(f"  ⚠️ 内容过短({len(content)}字)，重试一次...")
        content = call_hermes(prompt)
    
    if not content or len(content) < 100:
        log(f"  ❌ 文章生成失败: {title}")
        return None
    
    # Ensure title is the first line
    if not content.startswith("# "):
        # Strip any non-content leading lines (like model warnings)
        lines = content.split('\n')
        while lines and not lines[0].startswith('#'):
            lines.pop(0)
        content = '\n'.join(lines)
        if not content.startswith("# "):
            content = f"# {title}\n\n{content}"
    
    return content

def save_article(task: dict, content: str) -> str:
    """Save article to output directory."""
    output_dir = os.path.join(PROJECT_DIR, "output", TODAY)
    os.makedirs(output_dir, exist_ok=True)
    
    task_id = task.get("id", f"article-{int(time.time())}")
    safe_title = re.sub(r'[\\/:*?"<>|]', '', task.get("title", "article"))[:50]
    filename = f"{task_id}-{safe_title}.md"
    filepath = os.path.join(output_dir, filename)
    
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    
    log(f"  ✅ 已保存: {filepath}")
    return filepath

def update_production_log(articles: list):
    """Save production log."""
    output_dir = os.path.join(PROJECT_DIR, "output", TODAY)
    os.makedirs(output_dir, exist_ok=True)
    
    log_path = os.path.join(output_dir, "production-log.json")
    log_data = {
        "date": TODAY,
        "total_planned": len(articles),
        "total_produced": sum(1 for a in articles if a.get("filepath")),
        "total_failed": sum(1 for a in articles if a.get("error")),
        "articles": articles,
        "notion_uploaded": False,
        "notion_links": []
    }
    
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(log_data, f, ensure_ascii=False, indent=2)
    
    log(f"[OK] 生产日志: {log_path}")
    return log_path

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Batch article producer")
    parser.add_argument("--plan-file", default=None, help="Path to plan JSON file")
    parser.add_argument("--parallel", type=int, default=1, help="Parallel tasks (always 1)")
    args = parser.parse_args()
    
    # Find plan file
    plan_path = args.plan_file
    if not plan_path:
        plan_dir = os.path.join(PROJECT_DIR, "plans")
        candidate = os.path.join(plan_dir, f"{TODAY}-final-plan.json")
        if os.path.exists(candidate):
            plan_path = candidate
        else:
            # Find latest plan
            plans = sorted([f for f in os.listdir(plan_dir) if f.endswith("-final-plan.json")])
            if plans:
                plan_path = os.path.join(plan_dir, plans[-1])
            else:
                log("[ERROR] 未找到计划文件")
                sys.exit(1)
    
    log(f"[Batch] 加载计划: {plan_path}")
    plan = load_plan(plan_path)
    tasks = plan.get("tasks", [])
    
    if not tasks:
        log("[ERROR] 计划中没有任务")
        sys.exit(1)
    
    log(f"[Batch] 共 {len(tasks)} 个任务，串行执行")
    
    results = []
    for i, task in enumerate(tasks):
        log(f"[Batch] 任务 {i+1}/{len(tasks)}: {task.get('title', '?')}")
        
        try:
            content = produce_article(task)
            if content:
                filepath = save_article(task, content)
                char_count = len(content.replace(" ", "").replace("\n", ""))
                results.append({
                    "id": task.get("id", f"task-{i:02d}"),
                    "title": task.get("title", ""),
                    "filepath": filepath,
                    "chars": char_count,
                    "status": "success"
                })
            else:
                results.append({
                    "id": task.get("id", f"task-{i:02d}"),
                    "title": task.get("title", ""),
                    "error": "内容生成为空",
                    "status": "failed"
                })
        except Exception as e:
            log(f"  ❌ 异常: {e}")
            results.append({
                "id": task.get("id", f"task-{i:02d}"),
                "title": task.get("title", ""),
                "error": str(e),
                "status": "failed"
            })
    
    # Save production log
    update_production_log(results)
    
    success = sum(1 for r in results if r["status"] == "success")
    failed = sum(1 for r in results if r["status"] == "failed")
    log(f"[Batch] 完成: {success} 成功, {failed} 失败")

if __name__ == "__main__":
    main()
