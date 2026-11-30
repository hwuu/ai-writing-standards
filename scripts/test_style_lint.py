#!/usr/bin/env python3
"""style_lint 回归测试：每个模式都实际执行一遍，检查退出码与关键输出。

用法: python3 scripts/test_style_lint.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LINT = os.path.join(HERE, "style_lint.py")

BAD = """---
name: t
---

# 标题。

## 第一节

这是一个测试句子，其中包含全角数字１２３４５和省略号。。。以及感叹号连用！！的违规。

性能优化后延迟降低了 3 倍，效率显著提升，系统更加强大和高效灵活可扩展。

```
代码块里的 ！！！ 。。。 １２３ 不报
```

行内代码里的 `禁止 ！！ 连用` 不报。

> 引用块里的。。。不报
"""

DOC = """<title>测试文档</title>

# 1. 背景

本文定义节点验收方案。hw-mon（节点健康监控系统）负责在役监控，scheduler 调度验收，故障节点会被 cordon。

第二段继续说明背景，没有新术语。hw-mon 的数据也会被复用。

# 2. 设计

## 2.1 组件

scheduler 打 taint，inspector 执行隔离。cordon 是 k8s 的不可调度标记。

## 2.2 流程

```mermaid
flowchart LR
    A --> B
```

流程从 scheduler 发现节点开始。

# 3. 实现

webhook 注入 toleration。
"""

CHECKS = []


def run(*args):
    p = subprocess.run([sys.executable, LINT, *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def check(name, cond, detail=""):
    CHECKS.append((name, cond))
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not cond else ""))


def main():
    with tempfile.TemporaryDirectory() as d:
        bad = os.path.join(d, "bad.md")
        doc = os.path.join(d, "doc.md")
        with open(bad, "w", encoding="utf-8") as f:
            f.write(BAD)
        with open(doc, "w", encoding="utf-8") as f:
            f.write(DOC)

        code, out = run(bad)
        errs = [ln for ln in out.splitlines() if ln.startswith("[ERROR]")]
        check("红线：坏样例检出 5 个 ERROR", len(errs) == 5, f"实际 {len(errs)}")
        check("红线：退出码为 1", code == 1, f"实际 {code}")
        check("红线：行号含 frontmatter 偏移（标题在第 5 行）", "第5行 标题末尾点号" in out)
        check("红线：代码块/行内代码/引用块不报", out.count("省略号不规范") == 1)
        check("读感指标：默认输出", "读感指标" in out)

        code, out = run("--quiet", bad)
        check("--quiet：不输出读感指标", "读感指标" not in out and code == 1)

        lang = os.path.join(d, "lang.md")
        with open(lang, "w", encoding="utf-8") as f:
            f.write("# 读出声样例\n\n"
                    "在断电的状态下，屏幕不耗电。系统处于等待状态。\n\n"
                    "连接上电源以后，网页文件跟固件一起编进去。开发板接收图片，程序会输出图片。\n\n"
                    "初始化命令照抄即可。\n")
        code, out = run(lang)
        check("读出声提示：固定句式命中并计数",
              "读出声提示: 3 处（在……的状态下 ×1, 处于……状态 ×1, ……即可 ×1）" in out, out)
        check("读出声提示：开发口语候选", "开发口语: 1 处（编进 ×1）" in out, out)
        check("读出声提示：不影响退出码", code == 0, f"实际 {code}")
        check("读出声提示：上义词不误报（接收/输出图片、连接上电源）",
              "收图" not in out and "出图" not in out and "上电" not in out, out)
        code, out = run("--quiet", lang)
        check("--quiet：不输出读出声提示", "读出声提示" not in out and code == 0, out)

        long_doc = os.path.join(d, "long.md")
        with open(long_doc, "w", encoding="utf-8") as f:
            f.write(DOC + "\n" + "这是凑足篇幅的说明段落，描述验收流程的细节与边界。\n\n" * 10)
        code, out = run(long_doc)
        check("读感指标：新术语行可运行", "新术语:" in out and code == 0, out[-300:])

        fixed = os.path.join(d, "fix.md")
        with open(fixed, "w", encoding="utf-8") as f:
            f.write(BAD)
        run("--fix", fixed)
        with open(fixed, encoding="utf-8") as f:
            once = f.read()
        run("--fix", fixed)
        with open(fixed, encoding="utf-8") as f:
            twice = f.read()
        check("--fix：幂等", once == twice)
        check("--fix：frontmatter 不改", once.startswith("---\nname: t\n---"))

        code, out = run("--outline", doc)
        check("--outline：退出码 0", code == 0, f"实际 {code}")
        check("--outline：标出无导语的节", "无导语" in out)
        check("--outline：统计 mermaid 图", any("组件" not in ln and "流程" in ln and "· 1 |" in ln
                                               for ln in out.splitlines()), out)

        code, out = run("--terms", doc)
        check("--terms：退出码 0", code == 0, f"实际 {code}")
        check("--terms：三类计数（hw-mon 首现即定义、cordon 后置、scheduler 未见）",
              "拉丁术语 3 个：首现即定义 1、后置定义 1、未见定义 1" in out, out)
        check("--terms：「X 是…」定义识别为后置定义（cordon）", "[后置定义] cordon：第 5 行首现，第 13 行才定义" in out, out)
        check("--terms：未定义术语列出（scheduler）", "[未见定义] scheduler" in out, out)

        code, out = run("--skim", doc)
        check("--skim：退出码 0", code == 0, f"实际 {code}")
        check("--skim：保留各节首段", "本文定义节点验收方案" in out and "流程从 scheduler 发现节点开始" in out, out)
        check("--skim：删去非首段", "第二段继续说明背景" not in out, out)
        check("--skim：保留 mermaid 图", "flowchart LR" in out, out)

        code, out = run("--section", "11", doc)
        check("--section：退出码 0", code == 0, f"实际 {code}")
        check("--section：只含本节原文", "scheduler 打 taint" in out and "webhook" not in out.split("本节原文")[1], out)
        check("--section：不带前文", "本文定义节点验收方案" not in out, out)
        code, out = run("--section", "11", "--with-prefix", doc)
        check("--section --with-prefix：带前文", "本文定义节点验收方案" in out and code == 0, out)

        cn = os.path.join(d, "cn.md")
        with open(cn, "w", encoding="utf-8") as f:
            f.write("# 中文术语\n\n方案引入**配额**判定，配额分两档。巡检是定时跑的健康检查。"
                    "首现即用**基线**，基线稍后展开。\n\n补两句：**配额**与巡检都常见；"
                    "批次由 scheduler 轮转，批次类型分 first 和 after_repair。\n")
        code, out = run("--terms", cn)
        check("中文候选：无定义的报出（配额/基线）",
              "[中文候选] 配额" in out and "[中文候选] 基线" in out, out)
        try:
            import jieba  # noqa: F401
            check("中文候选：统计通道抓出未被加粗的（批次）", "[中文候选] 批次" in out, out)
        except ImportError:
            check("中文候选：无 jieba 时降级并提示安装", "pip install jieba" in out, out)
        check("中文候选：有定义句式的不报（巡检）", "[中文候选] 巡检" not in out, out)
        wl = os.path.join(d, "wl.txt")
        with open(wl, "w", encoding="utf-8") as f:
            f.write("Pod\n")
        code, out = run("--terms", "--prereq", wl, doc)
        check("--prereq：词表内的 Pod 不再列入未见定义", "[未见定义] Pod" not in out, out)
        check("--prereq：词表外的 scheduler 仍列出", "[未见定义] scheduler" in out, out)
        check("--prereq：显示过滤计数", "先决知识词表已过滤" in out, out)
        code, _ = run("--terms", "--prereq", doc)
        check("--prereq 缺文件参数：退出码 2", code == 2, f"实际 {code}")

        # v2.3：视图带原文行号
        code, out = run("--skim", doc)
        check("--skim：带原文行号", "L3: # 1. 背景" in out and "L5: 本文定义节点验收方案" in out, out)
        code, out = run("--section", "11", "--with-prefix", doc)
        check("--section：前文与本节都带原文行号", "L5: 本文定义节点验收方案" in out and "L13: scheduler 打 taint" in out, out)

        # v2.3：读者已知的工具预筛
        known = os.path.join(d, "known.md")
        with open(known, "w", encoding="utf-8") as f:
            f.write("# 节点验收\n\n## 1. 概述\n\n验收任务的超时时间设为 20 分钟，重试次数为 3 次。重试都失败时开一张返修单。\n\n"
                    "## 2. 流程\n\n如前所述，不合格的节点不进池。参数细节见 7.2 节，流程见第 1 节。\n\n"
                    "重试次数设为 5 次。输出目录下文会详细说明。返修单是工单系统里的一类工单。\n")
        code, out = run(known)
        check("回指提示：报出回指语及行号", "回指提示: 1 处（如前所述 ×1），第 9 行" in out, out)
        check("交叉引用：目标节不存在的被标出，存在的通过",
              "交叉引用: 2 处，第 9, 9 行；目标不存在：第9行「见 7.2 节」" in out, out)
        check("承诺账本：报出「下文会」的位置", "承诺账本: 1 处，第 11 行" in out, out)
        check("参数取值：同名参数取值不一致",
              "参数取值: 1 个参数多处出现" in out and "重试次数：第5行「重试次数为 3 次」；第11行「重试次数设为 5 次」" in out, out)
        code, out = run("--quiet", known)
        check("--quiet：不输出新的读感提示", "回指提示" not in out and "参数取值" not in out and code == 0, out)

        # v2.3：审查流水线
        rev = os.path.join(d, "rev")
        code, out = run("--review-plan", "--depth", "standard", "--out", rev, "--genre", "tutorial", doc)
        check("--review-plan：退出码 0，标准档 6 个任务", code == 0 and "新增任务 6（累计 6）" in out, out)
        with open(os.path.join(rev, "plan.json"), encoding="utf-8") as f:
            plan = json.load(f)
        ids = {t["id"] for t in plan["tasks"]}
        check("--review-plan：任务覆盖六个包", ids == {"r1-P1-skim", "r1-P2-u01", "r1-P3-c01", "r1-P4-all",
                                                 "r1-P5-c01", "r1-P6-c01"}, ids)
        views = os.path.join(rev, "views")
        with open(os.path.join(views, "u01.md"), encoding="utf-8") as f:
            u01 = f.read()
        check("--review-plan：单元视图带行号，首个单元也有术语线索",
              "L13: scheduler 打 taint" in u01 and "这是第一个单元" in u01 and "先用后解候选" in u01, u01)
        check("--review-plan：先用后解候选（拉丁术语 cordon）", "cordon（第 5 行先用，第 13 行才解释）" in u01, u01)
        revk = os.path.join(d, "rev-known")
        code, out = run("--review-plan", "--out", revk, "--genre", "tech", known)
        with open(os.path.join(revk, "views", "u01.md"), encoding="utf-8") as f:
            uk = f.read()
        check("--review-plan：从定义句反查中文词的先用后解", code == 0 and "返修单（第 5 行先用，第 11 行才解释）" in uk, uk)
        with open(os.path.join(rev, "tasks", "r1-P5-c01.md"), encoding="utf-8") as f:
            task = f.read()
        check("--review-plan：任务指令内嵌检查包与输出路径", "检查包 P5" in task and "findings/r1-P5-c01.md" in task, task)
        check("--review-plan：教程文体用教程场景包", "r1-P6-c01" in ids and plan["tasks"][-1]["pkg_file"] == "P6-genre-tutorial.md")

        code, out = run("--review-status", rev)
        check("--review-status：没有输出时退出码 1 并列出缺项", code == 1 and "审完：缺项" in out and "r1-P1-skim（无输出）" in out, out)

        fdir = os.path.join(rev, "findings")
        os.makedirs(fdir, exist_ok=True)
        for t in plan["tasks"]:
            body = "".join(f"OK {it}\n" for it in t["items"]) + "DONE\n"
            if t["id"] == "r1-P5-c01":
                body = ("FIND F14 13 minor 「scheduler 打 taint」→ 换成日常说法\n"
                        "FIND F16 13 minor 「inspector 执行隔离」→ 补全语法成分\n"
                        "FIND F13 99 minor 「webhook 注入 toleration」→ 行号错、引文能找回\n"
                        "OK F15\nDONE\n")
            if t["id"] == "r1-P2-u01":
                body += "## 稳固\n- 节点验收方案\n"
            with open(os.path.join(fdir, t["id"] + ".md"), "w", encoding="utf-8") as f:
                f.write(body)
        code, out = run("--review-status", rev)
        check("--review-status：覆盖满但未核实时退出码 1", code == 1 and "覆盖：33/33" in out and "核实：0/3 条有结论" in out, out)
        check("--review-status：引文回查纠正行号", "其中行号由引文纠正 1" in out and "对不上 0" in out, out)
        with open(os.path.join(rev, "verdicts.md"), "w", encoding="utf-8") as f:
            f.write("VERDICT r1-P5-c01#1 adopt 换说法\nVERDICT r1-P5-c01#2 reject 读着自然\nVERDICT r1-P5-c01#3 adopt\n")
        code, out = run("--review-status", rev)
        check("--review-status：核实齐全后审完 OK，退出码 0", code == 0 and "审完：OK" in out and "改完：未开始" in out, out)
        code, out = run("--review-status", "--gate", "fix", rev)
        check("--review-status --gate fix：未开始修改时退出码 1", code == 1 and "改完：未开始" in out, out)
        with open(os.path.join(rev, "fixes.md"), "w", encoding="utf-8") as f:
            f.write("FIXED r1-P5-c01#1 L13 「scheduler 给节点打污点」\n")
        code, out = run("--review-status", "--gate", "fix", rev)
        check("--review-status --gate fix：只处理一部分时退出码 1", code == 1 and "已处理 1/2" in out and "改完：缺项" in out, out)
        with open(os.path.join(rev, "fixes.md"), "w", encoding="utf-8") as f:
            f.write("FIXED r1-P5-c01#1 L13 「scheduler 给节点打污点」\nFIXED r1-P5-c01#3 L26 「webhook 注入容忍度」\n")
        code, out = run("--review-status", "--gate", "fix", rev)
        check("--review-status --gate fix：采纳项全部处理后退出码 0", code == 0 and "改完：OK" in out, out)

        with open(os.path.join(fdir, "r1-P1-skim.md"), "a", encoding="utf-8") as f:
            f.seek(0, 0)
            f.write("FIND F10 5 blocker 「这句话在原文里不存在」→ 测试\nOK F12\nOK 标题主线\nDONE\n")
        code, out = run("--review-status", rev)
        check("--review-status：引文对不上原文时退出码 1", code == 1 and "引文对不上（1）" in out, out)
        with open(os.path.join(fdir, "r1-P1-skim.md"), "w", encoding="utf-8") as f:
            f.write("OK F10\nOK F12\nOK 标题主线\nDONE\n")

        key = os.path.join(d, "key.tsv")
        with open(key, "w", encoding="utf-8") as f:
            f.write("id\titem\tline\tanchor\tnote\nK1\tF14\t13\tscheduler 打 taint\t\nK2\tF9\t13\tinspector\t\n"
                    "T1\tTRAP\t13\tcordon\t\nT2\tTRAP\t13\tscheduler 打 taint\t\n")
        code, out = run("--review-score", rev, key)
        check("--review-score：识别、类别不同、干扰项",
              code == 0 and "答案 2 条：识别 1，定位到行但类别不同 1，未定位 0" in out and "干扰项：1/2 被标" in out, out)

        code, out = run("--review-plan", "--round", "2", "--out", rev, "--genre", "tutorial", doc)
        check("--review-plan --round 2：只重审读出声与逐节两个包", code == 0 and "新增任务 2（累计 8）" in out
              and "r2-P5-c01" in out and "r2-P2-u01" in out, out)
        quick = os.path.join(d, "quick")
        code, out = run("--review-plan", "--depth", "quick", "--out", quick, doc)
        check("--review-plan --depth quick：三个包各一个任务", code == 0 and "新增任务 3（累计 3）" in out, out)
        mail = os.path.join(d, "mail.md")
        with open(mail, "w", encoding="utf-8") as f:
            f.write("【请配合】接口超时时间从 30 秒改为 10 秒，11 月 27 日前完成。\n\n背景一句话：30 秒导致上游重试堆积。\n")
        code, out = run("--review-plan", "--out", os.path.join(d, "auto"), mail)
        check("--review-plan：一屏内无标题的文稿自动选快速档", code == 0 and "深度 quick" in out, out)
        code, _ = run("--review-plan", "--depth", "bogus", doc)
        check("--review-plan 参数错误：退出码 2", code == 2, f"实际 {code}")
        code, _ = run("--review-status", "--gate", "bogus", rev)
        check("--review-status 参数错误：退出码 2", code == 2, f"实际 {code}")

        code, _ = run("--bogus", doc)
        check("未知参数：退出码 2", code == 2, f"实际 {code}")
        code, _ = run("--section", "abc", doc)
        check("--section 参数错误：退出码 2", code == 2, f"实际 {code}")

    failed = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} 通过")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
