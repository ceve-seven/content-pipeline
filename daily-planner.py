#!/usr/bin/env python3
"""Daily content planner — generates 2 AI tool/efficiency article topics using LLM."""

import json
import sys
import os
import re
from datetime import datetime
from subprocess import run, PIPE

HERMES_BIN = os.path.expanduser("~/.local/bin/hermes")
PROJECT_DIR = "/mnt/d/Ai-agent-content-pipeline"
TODAY = datetime.now().strftime("%Y%m%d")
TODAY_FMT = datetime.now().strftime("%Y-%m-%d")

def call_hermes(prompt: str, model: str = "deepseek/deepseek-v4-flash") -> str:
    """Call Hermes agent via CLI."""
    import shlex
    cmd = [HERMES_BIN, "chat", "-q", prompt, "-Q", "-m", model]
    result = run(cmd, capture_output=True, text=True, timeout=180)
    if result.returncode != 0:
        print(f"[WARN] hermes call stderr: {result.stderr[:500]}", file=sys.stderr)
    output = result.stdout or result.stderr
    # Strip ANSI codes if any
    output = re.sub(r'\033\[[0-9;]*m', '', output)
    # Strip Hermes warning/info lines (lines starting with ⚠️ or session_id:)
    lines = output.split('\n')
    lines = [l for l in lines if not l.startswith('⚠') and not l.startswith('session_id:')]
    output = '\n'.join(lines)
    return output.strip()

def generate_plan(count: int = 2) -> list:
    """Use LLM to plan article topics."""
    prompt = f"""你是一个 AI 工具和效率领域的资深内容策略师。今天是 {TODAY_FMT}。

请规划 {count} 篇不同的 AI 工具/效率提升相关的文章主题。

要求：
1. 每篇文章主题必须不同，覆盖 AI 工具的不同方向
2. 主题要贴近当下热点和实用场景
3. 输出纯 JSON 数组，不要 markdown 包裹
4. 每项格式：{{"title": "...", "keywords": ["...", "..."], "angle": "...", "target_length": 1500}}

示例主题方向（仅供参考，请创作不同主题）：
- 用 Claude/DeepSeek 实现自动化工作流
- MCP 协议如何改变 AI 工具生态
- AI 编程助手实战对比
- 个人 AI 知识库搭建指南
- AI 辅助数据分析实战

输出格式（纯JSON数组，不要任何其他文字）：
[{{"title": "文章标题", "keywords": ["关键词1","关键词2","关键词3"], "angle": "切入角度说明", "target_length": 1500}}, ...]
"""
    
    raw = call_hermes(prompt)
    
    # Try to extract JSON from the response
    json_match = re.search(r'\[.*\]', raw, re.DOTALL)
    if json_match:
        raw = json_match.group(0)
    
    try:
        topics = json.loads(raw)
        if isinstance(topics, dict) and "topics" in topics:
            topics = topics["topics"]
        if isinstance(topics, dict) and "tasks" in topics:
            topics = topics["tasks"]
    except json.JSONDecodeError:
        print(f"[ERROR] Failed to parse JSON from response. Raw:\n{raw[:1000]}", file=sys.stderr)
        # Fallback topics
        topics = [
            {"title": "DeepSeek V4 实战：5 个提升 10 倍效率的 Prompt 技巧", "keywords": ["DeepSeek", "Prompt工程", "效率提升"], "angle": "从实际使用场景出发，分享 DeepSeek V4 的最佳实践", "target_length": 1500},
            {"title": "AI Agent 入门指南：用 Hermes 搭建你的第一个自动化助手", "keywords": ["AI Agent", "Hermes", "自动化"], "angle": "面向初学者的 AI Agent 实操教程", "target_length": 1500}
        ]
    
    # Ensure we have exactly 'count' topics
    topics = topics[:count] if len(topics) > count else topics
    while len(topics) < count:
        topics.append({
            "title": f"AI 效率工具推荐 #{len(topics)+1}",
            "keywords": ["AI工具", "效率"],
            "angle": "实用工具推荐",
            "target_length": 1500
        })
    
    return topics

def save_plan(topics: list):
    """Save plan to file."""
    plan_dir = os.path.join(PROJECT_DIR, "plans")
    os.makedirs(plan_dir, exist_ok=True)
    
    plan_path = os.path.join(plan_dir, f"{TODAY}-final-plan.json")
    plan = {
        "date": TODAY,
        "date_formatted": TODAY_FMT,
        "total": len(topics),
        "tasks": []
    }
    for i, t in enumerate(topics):
        plan["tasks"].append({
            "id": f"article-{i+1:02d}",
            "type": "article",
            "title": t.get("title", f"文章{i+1}"),
            "keywords": t.get("keywords", []),
            "angle": t.get("angle", ""),
            "target_length": t.get("target_length", 1500),
            "status": "pending"
        })
    
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    
    print(f"[OK] 计划已保存: {plan_path}")
    print(f"[OK] 共 {len(topics)} 篇文章")
    for t in topics:
        print(f"  - {t.get('title', '?')}")
    
    return plan_path

if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 2
    if "--count=" in " ".join(sys.argv):
        for arg in sys.argv:
            if arg.startswith("--count="):
                count = int(arg.split("=")[1])
    
    print(f"[计划] 正在生成 {count} 篇文章主题...")
    topics = generate_plan(count)
    save_plan(topics)
