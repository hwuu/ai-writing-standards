#!/usr/bin/env python3
"""写作规范机械规则检查器（style_lint）v2.3

对 Markdown / 纯文本文件提供以下处理：

  红线检查   ERROR/WARN 级问题，影响退出码（句长、降低N倍、标点、数值、标题结构）
  读感指标   报告性输出，不影响退出码（句长节奏、段落与小节分布、新术语密度、
             防御性句式、无指标形容词、数据断言出处提示、读出声提示、
             回指提示、交叉引用、承诺账本、参数取值）
  逐节剖面   --outline：逐节列出标题、行数、句均长、新术语、图表、首句，标出无导语的节
  术语账本   --terms：出现两次以上的拉丁术语，标出首现行与疑似定义行，
             列出「后置定义」与「未见定义」候选（前向引用 F9 的辅助）；
             --prereq 传入先决知识词表（如 assets/prereq-k8s.txt），
             过滤读者默认认识的通用词；中文术语以加粗/引号包裹且无
             定义句式者列为候选
  速览视图   --skim：标题 + 各节首段 + 图，带原文行号，模拟读者的第一眼
  分节提取   --section：输出「标题目录 + 指定节原文」，带原文行号；
             加 --with-prefix 同时输出前文
  审查计划   --review-plan：按深度生成审查任务清单（plan.json / plan.md）、每个任务的
             指令文件（tasks/）和隔离视图（views/）——判别者只拿到自己那一份
  审查状态   --review-status：核对覆盖率、引文落点、核实与修改进度，
             通过退出码 0，否则 1 并列出缺项（审校流程每一阶段的完成判据）
  审查评分   --review-score：把发现对回埋点文档的答案，输出每个类别的召回与误报
  自动修复   --fix，只改不会出错的项

用法:
  检查:     python3 style_lint.py <文件...>
  修复:     python3 style_lint.py --fix <文件...>   # 自动修复安全项，修复后重新检查
  骨架:     python3 style_lint.py --outline <文件>
  术语:     python3 style_lint.py --terms [--prereq <词表>] <文件>
  速览:     python3 style_lint.py --skim <文件>
  分节:     python3 style_lint.py --section <标题行号> [--with-prefix] <文件>
  计划:     python3 style_lint.py --review-plan [--depth quick|standard|full|auto]
                       [--genre tech|tutorial|report|email|speech|tracking|survey]
                       [--prereq <词表>] [--out <目录>] [--round <轮次>] <文件>
  状态:     python3 style_lint.py --review-status [--gate review|fix] <目录>
  评分:     python3 style_lint.py --review-score <目录> <答案.tsv>
  安静:     --quiet 只输出红线，不输出读感指标
退出码: 存在 ERROR 级问题时为 1，否则为 0（--fix 后以复检结果为准）；读感指标、
        --outline、--terms、--skim、--review-plan、--review-score 不影响退出码；
        --review-status 未通过时为 1；参数错误为 2。

v2 变更:
  - 误报修复：frontmatter 不参与检查；行内代码、markdown 链接、URL 从标点/数值红线中排除；
    句长计数保留行内代码与链接锚文本（作为正文计字），不再拼串
  - 新增读感指标：句长变异系数（burstiness 本地实现）、段落长度分布、防御性句式密度、
    无指标形容词计数、数据断言（%/倍）出处提示

v2.1 变更:
  - 修复：报告行号未计 frontmatter 偏移；--quiet 未解析；路径剔除误伤中文斜杠列举；
    小节边界只认 ## 导致 # 级标题被计入正文
  - 新增：小节长度分布、新术语密度；--outline 逐节剖面；--terms 术语账本；--skim 速览视图；
    --section [--with-prefix] 分节提取
  - 句长变异系数只度量离散程度，不度量序列相关性（打乱句序后数值不变），
    不能据此判断「分形节奏」；分节节奏看 --outline 的逐节剖面

v2.2 变更:
  - 新增读感指标：读出声提示——翻译腔/电报腔固定句式与开发口语词的命中候选
    （报告性，不影响退出码）。固定句式只覆盖约两三成真实案例，完整检查靠审校模式
    F14-F16 的人工朗读遍；带上义词保护，「接收图片」不报「收图」、「连接上电源」
    不报「上电」

v2.3 变更:
  - 审查流水线：--review-plan 生成任务清单、任务指令和隔离视图；--review-status 核对
    覆盖率（单元 × 检查项）、引文落点（先对所报行号，再按引文全文回查）、核实与修改
    进度；--review-score 对回埋点答案。视图（--skim、--section、plan 生成的单元文件）
    一律带原文行号——试点里 9 份判别输出有 2 份行号错在视图没有行号
  - 新增读感指标：回指提示（如前所述、上述、见第 N 节）、交叉引用（核对目标节是否存在）、
    承诺账本（「下文详述」的位置）、参数取值（同一参数名多处取值或写法不一致），
    都是读者已知（F17）的工具预筛，报告性

自动修复范围（只改不会出错的项）:
  全角数字→半角 | 。。。/中文语境 ... →…… | 标题末尾点号 | 中英文之间补空格
其余问题（长句、降低N倍、千分号、一逗到底、孤立标题）只报告，需人工处理。
"""
import hashlib
import json
import os
import re
import statistics
import sys

CJK = r"一-鿿"
SEG_SPLIT = re.compile(r"[，、；：？！。…—]")
ISSUES = []
FIX_STATS = {}


def add(level, rule, line_no, excerpt, advice):
    ISSUES.append((level, rule, line_no, excerpt.strip()[:60], advice))


def strip_frontmatter(raw):
    """frontmatter 是元数据，不参与检查与指标。"""
    if raw and raw[0].strip() == "---":
        for i in range(1, len(raw)):
            if raw[i].strip() == "---":
                return raw[i + 1:]
    return raw


def strip_code(lines, start=1):
    """返回去掉围栏代码块后的 (行号, 行内容) 列表；start 为首行在原文件中的行号。"""
    out, in_code = [], False
    for i, ln in enumerate(lines, start):
        if ln.strip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            out.append((i, ln))
    return out


HTML_TAG = re.compile(
    r"</?(?:title|br|p|div|span|img|a|b|i|em|strong|code|pre|sup|sub|u|s|hr|table|tr|td|th|"
    r"thead|tbody|ul|ol|li|h[1-6]|font|center|details|summary)"
    r"(?:\s+[A-Za-z-]+(?:=(?:\"[^\"]*\"|'[^']*'|[^\s>]+))?)*\s*/?>",
    re.I,
)


def strip_inline(s):
    """句长计数用：行内代码与链接锚文本保留为正文；HTML 标签、URL 与路径形状 token 删除——
    命令和文件路径是要复制的内容，读感负担低，计入反而拼串误报。"""
    s = HTML_TAG.sub(" ", s)
    s = re.sub(r"`([^`]*)`", lambda m: (m.group(1) or " ") + " ", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", lambda m: (m.group(1) or " ") + " ", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+", " ", s)
    return s


def mask_inline(s):
    """标点/数值红线用：行内代码、URL 整体删除，规范示例不计违规。"""
    return re.sub(r"`[^`]*`|https?://\S+", "", s)


def check_headings(lines):
    order = []
    for i, ln in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if not m:
            continue
        lv, title = len(m.group(1)), m.group(2).strip()
        order.append((i, lv, title))
        if re.search(r"[。，、；：]$", title):
            add("ERROR", "标题末尾点号", i, title, "删除标题末尾的句号/逗号/顿号等点号")
    for (pi, pl, _), (ci, cl, ct) in zip(order, order[1:]):
        if cl > pl + 1:
            add("ERROR", "标题跳级", ci, ct, f"从 {pl} 级直接跳到 {cl} 级，补齐中间层级")
    for idx, (i, lv, title) in enumerate(order):
        children = 0
        for j, lv2, _ in order[idx + 1:]:
            if lv2 <= lv:
                break
            if lv2 == lv + 1:
                children += 1
        if children == 1:
            add("WARN", "孤立标题", i, title, "下级标题只有一个，考虑取消该下级或合并")


def check_sentences(lines):
    for i, ln in lines:
        s = ln.strip()
        if not s or s.startswith(("#", "|", ">", "- [")):
            continue
        for seg in SEG_SPLIT.split(strip_inline(s)):
            seg = re.sub(r"[`*\[\]()（）「」“”‘’#>\s-]", "", seg)
            n = len(seg)
            if n > 40:
                add("ERROR", "句子超长", i, seg, f"构件 {n} 字 > 40 字红线，拆句")
            elif n >= 30:
                add("WARN", "句子偏长", i, seg, f"构件 {n} 字，确认语义明确，建议拆短")
        if len(s) > 30 and s.endswith("。") and s.count("。") == 1 and s.count("，") >= 3:
            add("WARN", "一逗到底", i, s[:40], "全段仅结尾一个句号，重新断句")


def check_patterns(lines):
    for i, ln in lines:
        s0 = ln.strip()
        if not s0 or s0.startswith((">", "|", "#")):
            continue  # 引用块（违规示例、他人语录）、表格、标题不参与红线
        m = mask_inline(ln)
        for mm in re.finditer(r"(降低|减少|下降)了?\s*\d+\s*倍", m):
            add("ERROR", "降低N倍", i, mm.group(0), "减少不能用倍数，改为百分比（「了/到」区分）")
        if "。。。" in m:
            add("ERROR", "省略号不规范", i, m.strip(), "用 …… ，禁止 。。。")
        for mm in re.finditer(rf"[{CJK}]\.\.\.|\.\.\.[{CJK}]", m):
            add("ERROR", "省略号不规范", i, mm.group(0), "中文语境用 …… ，禁止 ...")
        if re.search(r"[！!]{2,}", m):
            add("ERROR", "感叹号连用", i, m.strip(), "禁止 ！！ 连用，感叹号全文慎用")
        for mm in re.finditer(r"[０-９]+", m):
            add("ERROR", "全角数字", i, mm.group(0), "阿拉伯数字一律半角")
        for mm in re.finditer(r"(?<![\d,])\d{5,}(?![\d,])", m):
            add("WARN", "缺少千分号", i, mm.group(0), "4 位以上数值加千分号，如 12,580")
        masked = re.sub(r"https?://\S+|`[^`]*`", "", ln)
        for mm in re.finditer(rf"[{CJK}][A-Za-z]|[A-Za-z][{CJK}]", masked):
            add("WARN", "中英文间缺空格", i, mm.group(0), "全角中文与半角英文之间加半角空格")


# ---------- 读感指标（报告性） ----------

DEFENSIVE = [
    ("不是…而是", re.compile(r"不是[^。；\n]{1,15}而是")),
    ("并非…而是", re.compile(r"并非[^。；\n]{1,15}而是")),
    ("不仅…而且/更", re.compile(r"不仅[^。；\n]{1,25}(而且|更|还)")),
    ("与其说…不如", re.compile(r"与其说[^。；\n]{1,25}不如")),
    ("首先…其次", re.compile(r"首先[，,][^。\n]{5,120}其次")),
    ("套话收束", re.compile(r"总的来说|综上所述|总而言之|众所周知|不难看出|值得注意的是")),
]

VAGUE_WORDS = [
    "高效", "灵活", "可扩展", "现代化", "极大地", "深刻地",
    "卓越", "优异", "强大", "重要意义",
    "显著提升", "显著提高", "显著改善", "大幅提升",
]

# 读出声提示（报告性候选，不挡门禁）：翻译腔/电报腔的固定句式与开发口语词。
# 固定句式只能覆盖约两三成真实案例，完整检查靠审校模式 F14-F16 的人工朗读遍。
# 黑话词带上义词保护，避免把正常说法误报：「接收图片」不含「收图」、「连接上电源」
# 不含「上电」、「真机会」「日更新」是别的词。
READ_ALOUD_PATTERNS = [
    ("在……的状态下", re.compile(r"在[^，。；、]{1,12}的状态下")),
    ("处于……状态", re.compile(r"处于[^，。；、]{1,12}状态")),
    ("和……相同的", re.compile(r"和[^，。；、]{1,12}相同的")),
    ("建立在……上面", re.compile(r"建立在[^，。；、]{1,12}(?:上面|之上)")),
    ("在……上继续", re.compile(r"在[^，。；、]{1,10}上继续")),
    ("依据在……里", re.compile(r"依据在")),
    ("X 是……的地方", re.compile(r"是[^，。；、]{1,15}的地方")),
    ("……也包括在内", re.compile(r"也包括在内")),
    ("……即可", re.compile(r"即可")),
]
DEV_SLANG = [
    ("参考实现", re.compile(r"参考实现")),
    ("真机", re.compile(r"真机(?!会)")),
    ("裸屏", re.compile(r"裸屏")),
    ("收图", re.compile(r"(?<!接)收图(?!片)")),
    ("出图", re.compile(r"(?<!输)出图(?!片)")),
    ("日更", re.compile(r"日更(?!新)")),
    ("跨重启", re.compile(r"跨重启")),
    ("上电", re.compile(r"(?<!接)上电(?!源|压|流|路)")),
    ("编进", re.compile(r"编进")),
    ("编好", re.compile(r"编好")),
    ("配好", re.compile(r"配好")),
    ("调程序", re.compile(r"调程序")),
]

# 读者已知（F17）的工具预筛，全部报告性：
# 回指语把读者往回指；交叉引用要能核对目标节；承诺账本记下「下文详述」的位置；
# 参数取值盯同一参数名多处出现时取值或写法是否一致。
BACKREF = [
    ("如前所述", re.compile(r"如前所述|如上所述")),
    ("上述/前述/前文/上文", re.compile(r"上述|前述|前文|上文")),
    ("前面/之前提到的", re.compile(r"(?:前面|之前)(?:提到|说|讲|定义|介绍|讨论|描述)")),
    ("同上", re.compile(r"同上")),
    ("上一节", re.compile(r"上一[节章]")),
]
XREF = re.compile(r"(?:见|详见|参见)\s*第?\s*(\d+(?:\.\d+)*)\s*[节章]")
PROMISE = re.compile(r"(?:下文|后文|后面|下面|稍后|接下来)"
                     r"(?:将|会|再|详细|展开|详述|介绍|说明|讨论|给出|解释|阐述)|详见下文")
SEC_NUM = re.compile(r"^#{1,6}\s+(\d+(?:\.\d+)*)[\.、．\s]")
CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
UNIT_ALIAS = {"s": "秒", "sec": "秒", "min": "分钟", "分": "分钟", "h": "小时", "ms": "毫秒", "％": "%"}
PARAM = re.compile(
    r"(?P<name>[一-鿿A-Za-z_][一-鿿A-Za-z0-9_]{1,11}?)的?"
    r"(?:设为|设成|设置为|设定为|配置为|定义为|默认为|默认是|上限为|下限为|限制为|不得超过|不超过|最多为|"
    r"等于|调成|调为|(?<![因作认称视划比改调设])为|(?<![总就才正仅只])是)\s*"
    r"(?P<val>\d+(?:\.\d+)?|[一二两三四五六七八九十]{1,2})\s*"
    r"(?P<unit>ms|s|秒|分钟|分|小时|天|日|周|次|个|条|台|张|GB|MB|GiB|TB|%|％|倍|万)")

# 拉丁术语：组件名、缩写、字段名等，中文技术文档里新概念的主要载体
LATIN_TERM = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*[A-Za-z0-9]")
STOPWORDS = {
    "the", "and", "for", "with", "not", "are", "was", "this", "that", "from",
    "have", "has", "but", "all", "any", "can", "may", "will", "one", "two",
    "per", "via", "etc", "of", "to", "in", "is", "on", "or", "by", "as", "at",
    "be", "it", "an", "if", "no", "yes", "ok", "vs", "md",
}


def latin_terms(s):
    return [w for w in LATIN_TERM.findall(strip_inline(s)) if w.lower() not in STOPWORDS]


def iter_body(lines):
    """指标用正文行：跳过标题、表格、引用；列表项去标记后保留。"""
    for i, ln in lines:
        s = ln.strip()
        if not s or s.startswith(("#", "|", ">")):
            continue
        yield i, re.sub(r"^[\s\-\*\d.]+", "", s)


def cn2int(s):
    """阿拉伯数字或一至十九的中文数字 → 整数；其余返回 None。"""
    if s.isdigit():
        return int(s)
    if s in CN_NUM:
        return CN_NUM[s]
    if len(s) == 2 and s[0] in CN_NUM and s[1] == "十":
        return CN_NUM[s[0]] * 10
    if len(s) == 2 and s[0] == "十" and s[1] in CN_NUM:
        return 10 + CN_NUM[s[1]]
    return None


def compute_metrics(lines):
    m = {}
    # 句长节奏（burstiness）
    lens = []
    for _, s in iter_body(lines):
        for frag in re.split(r"[.。！!？?]", strip_inline(s)):
            n = len(re.sub(r"\s", "", frag))
            if n >= 4:
                lens.append(n)
    if len(lens) >= 5:
        mean = statistics.mean(lens)
        m["句数"] = len(lens)
        m["平均句长"] = round(mean, 1)
        m["句长CV"] = round(statistics.pstdev(lens) / mean, 2)
    # 段落分布
    paras, cur = [], 0
    for _, ln in lines:
        if ln.strip():
            cur += 1
        elif cur:
            paras.append(cur)
            cur = 0
    if cur:
        paras.append(cur)
    if len(paras) >= 3:
        m["段落数"] = len(paras)
        m["平均段长"] = round(statistics.mean(paras), 1)
        m["段长标准差"] = round(statistics.pstdev(paras), 1)
    # 节长分布（# 与 ## 级标题之间的非空行数）
    sec_lens, cur = [], 0
    for _, ln in lines:
        if re.match(r"^#{1,2}\s", ln):
            if cur:
                sec_lens.append(cur)
            cur = 0
        elif ln.strip():
            cur += 1
    if cur:
        sec_lens.append(cur)
    if len(sec_lens) >= 3:
        m["节数"] = len(sec_lens)
        m["平均节长"] = round(statistics.mean(sec_lens), 1)
        m["节长标准差"] = round(statistics.pstdev(sec_lens), 1)
    # 新术语密度（首次出现的拉丁术语；中文术语不在统计内）
    seen, density_spikes = set(), []
    total_new = 0
    total_chars = len(re.sub(r"\s", "", "\n".join(s for _, s in iter_body(lines))))
    for i, s in iter_body(lines):
        words = latin_terms(s)
        new_words = {w.lower() for w in words} - seen
        seen |= new_words
        total_new += len(new_words)
        if len(new_words) >= 3:
            density_spikes.append(i)
    if total_new and total_chars > 200:
        m["新术语数"] = total_new
        m["新术语密度"] = round(total_new / (total_chars / 1000), 1)
        m["密度尖峰"] = density_spikes[:5]
    # 防御性句式与无指标词
    text = "\n".join(s for _, s in iter_body(lines))
    d_hits = {}
    for name, pat in DEFENSIVE:
        n = len(pat.findall(text))
        if n:
            d_hits[name] = n
    if d_hits:
        m["防御性句式"] = d_hits
    v_hits = {}
    for w in VAGUE_WORDS:
        n = text.count(w)
        if n:
            v_hits[w] = n
    if v_hits:
        m["无指标词"] = v_hits
    # 数据断言出处（%/倍 无 [N] 引用且无链接）
    unlinked = []
    for i, s in iter_body(lines):
        if re.search(r"\d+(?:\.\d+)?\s*(?:%|％|倍)", s) and not re.search(r"\[\d+\]|\]\(", s):
            unlinked.append(i)
    if unlinked:
        m["断言无出处"] = unlinked
    # 读出声提示：翻译腔/电报腔固定句式与开发口语词（报告性候选，判别靠人工朗读）
    for key, table in (("读出声提示", READ_ALOUD_PATTERNS), ("开发口语", DEV_SLANG)):
        hits = {}
        for i, s in iter_body(lines):
            s = re.sub(r"`[^`]*`", "", s)  # 行内代码里讨论模式本身（如例句库），不计
            for name, pat in table:
                if pat.search(s):
                    hits.setdefault(name, []).append(i)
        if hits:
            m[key] = hits
    # 回指语、交叉引用、承诺账本（读者已知 F17 的工具预筛）
    text_lines = list(iter_body(lines))
    back = {}
    for i, s in text_lines:
        for name, pat in BACKREF:
            if pat.search(s):
                back.setdefault(name, []).append(i)
    if back:
        m["回指提示"] = back
    full, tops = set(), set()
    for _, ln in lines:
        hm = SEC_NUM.match(ln.strip())
        if hm:
            full.add(hm.group(1))
            tops.add(int(hm.group(1).split(".")[0]))
    xref, broken = [], []
    for i, s in text_lines:
        for mm in XREF.finditer(s):
            xref.append(i)
            if full:
                tgt = mm.group(1)
                if tgt not in full and not ("." not in tgt and int(tgt) in tops):
                    broken.append((i, mm.group(0)))
    if xref:
        m["交叉引用"] = {"lines": xref, "broken": broken, "numbered": bool(full)}
    prom = [i for i, s in text_lines if PROMISE.search(s)]
    if prom:
        m["承诺账本"] = prom
    # 同名参数取值：同一参数名多处带值出现，取值或写法是否一致
    params = {}
    for i, s in text_lines:
        s = re.sub(r"`[^`]*`", "", s)
        for mm in PARAM.finditer(s):
            v = cn2int(mm.group("val"))
            if v is None:
                continue
            params.setdefault(mm.group("name").split("的")[-1], []).append(
                (str(v), UNIT_ALIAS.get(mm.group("unit"), mm.group("unit")), mm.group(0), i))
    conflict = {}
    for name, hits in params.items():
        if len({(v, u) for v, u, _, _ in hits}) > 1 or len({re.sub(r"\s", "", h) for _, _, h, _ in hits}) > 1:
            conflict[name] = hits
    if conflict:
        m["参数取值"] = conflict
    return m


def metrics_lines(m):
    """读感指标的输出行。空指标返回空列表。"""
    out = []
    if "句数" in m:
        cv = m["句长CV"]
        if cv < 0.4:
            note = "句长过于均匀，AI 痕迹候选"
        elif cv < 0.66:
            note = "低于团队基线（定稿中位 0.73 / P25 0.66），建议对照同文体定稿"
        else:
            note = "正常"
        out.append(f"  句长: {m['句数']} 句, 平均 {m['平均句长']} 字, 变异系数 {cv}（{note}；只度量离散，不含顺序）")
    if "段落数" in m:
        out.append(f"  段落: {m['段落数']} 段, 平均 {m['平均段长']} 行, 行数标准差 {m['段长标准差']}")
    if "节数" in m:
        note = "（各节长度接近，单调候选）" if m["节长标准差"] < m["平均节长"] * 0.25 else ""
        out.append(f"  小节: {m['节数']} 节, 平均 {m['平均节长']} 行, 行数标准差 {m['节长标准差']}{note}")
    if "新术语密度" in m:
        spikes = f", 密度尖峰行 {', '.join(map(str, m['密度尖峰']))}" if m.get("密度尖峰") else ""
        out.append(f"  新术语: {m['新术语数']} 个首现（拉丁词，中文术语不计）, 每千字 {m['新术语密度']} 个{spikes}")
    if "防御性句式" in m:
        detail = ", ".join(f"{k} ×{v}" for k, v in m["防御性句式"].items())
        out.append(f"  防御性句式: {sum(m['防御性句式'].values())} 处（{detail}）")
    if "无指标词" in m:
        detail = ", ".join(f"{k} ×{v}" for k, v in m["无指标词"].items())
        out.append(f"  无指标词: {sum(m['无指标词'].values())} 处（{detail}）")
    if "断言无出处" in m:
        out.append(f"  数据断言无出处: {len(m['断言无出处'])} 处（第 {', '.join(map(str, m['断言无出处']))} 行）")

    def rows_of(d):
        return sorted({i for v in d.values() for i in v})

    if "读出声提示" in m:
        detail = ", ".join(f"{k} ×{len(v)}" for k, v in m["读出声提示"].items())
        rows = rows_of(m["读出声提示"])
        where = f"，第 {', '.join(map(str, rows))} 行" if len(rows) <= 8 else f"，共 {len(rows)} 行"
        out.append(f"  读出声提示: {sum(len(v) for v in m['读出声提示'].values())} 处（{detail}）{where}"
                   "——翻译腔/电报腔固定句式候选，只覆盖小部分真实案例，完整判别靠审校 F14~F16 朗读")
    if "开发口语" in m:
        detail = ", ".join(f"{k} ×{len(v)}" for k, v in m["开发口语"].items())
        rows = rows_of(m["开发口语"])
        where = f"，第 {', '.join(map(str, rows))} 行" if len(rows) <= 8 else f"，共 {len(rows)} 行"
        out.append(f"  开发口语: {sum(len(v) for v in m['开发口语'].values())} 处（{detail}）{where}"
                   "——压缩语候选，是否算黑话取决于读者群，人工判读")
    if "回指提示" in m:
        detail = ", ".join(f"{k} ×{len(v)}" for k, v in m["回指提示"].items())
        rows = rows_of(m["回指提示"])
        where = f"，第 {', '.join(map(str, rows))} 行" if len(rows) <= 8 else f"，共 {len(rows)} 行"
        out.append(f"  回指提示: {sum(len(v) for v in m['回指提示'].values())} 处（{detail}）{where}"
                   "——读者要往回翻的地方，核对所指能否唯一找到（F17d）")
    if "交叉引用" in m:
        x = m["交叉引用"]
        note = "" if x["numbered"] else "；标题未编号，无法核对目标"
        broken = ("；目标不存在：" + "、".join(f"第{i}行「{t}」" for i, t in x["broken"])) if x["broken"] else ""
        out.append(f"  交叉引用: {len(x['lines'])} 处，第 {', '.join(map(str, x['lines']))} 行{note}{broken}")
    if "承诺账本" in m:
        out.append(f"  承诺账本: {len(m['承诺账本'])} 处，第 {', '.join(map(str, m['承诺账本']))} 行"
                   "——核对后文是否兑现")
    if "参数取值" in m:
        out.append(f"  参数取值: {len(m['参数取值'])} 个参数多处出现，取值或写法不一致：")
        for name, hits in list(m["参数取值"].items())[:6]:
            out.append(f"    {name}：" + "；".join(f"第{n}行「{h}」" for _, _, h, n in hits))
    return out


# ---------- 自动修复 ----------

FULL2HALF = str.maketrans("０１２３４５６７８９", "0123456789")


def bump(rule, n=1):
    FIX_STATS[rule] = FIX_STATS.get(rule, 0) + n


def fix_line(ln, in_code):
    if in_code:
        return ln
    s = ln
    if re.search(r"[０-９]", s):
        bump("全角数字→半角")
        s = s.translate(FULL2HALF)
    if "。。。" in s:
        bump("。。。→……")
        s = s.replace("。。。", "……")
    new = re.sub(rf"(?<=[{CJK}])\.\.\.(?=[{CJK}]?)", "……", s)
    new = re.sub(rf"(?<=[{CJK}])\.\.\.$", "……", new)
    if new != s:
        bump("...→……")
        s = new
    m = re.match(r"^(#{1,6}\s+.*?)([。，、；：]+)\s*$", s)
    if m:
        bump("标题末尾点号")
        s = m.group(1) + s[len(m.group(0)):]
    # 中英文之间补空格：先遮蔽 URL 与行内代码再替换，避免误改
    holders = []

    def _mask(m):
        holders.append(m.group(0))
        return f"\x00{len(holders) - 1}\x00"

    masked = re.sub(r"https?://\S+|`[^`]*`", _mask, s)
    new = re.sub(rf"(?<=[{CJK}])(?=[A-Za-z])|(?<=[A-Za-z])(?=[{CJK}])", " ", masked)
    if new != masked:
        new = re.sub("\x00(\\d+)\x00", lambda m: holders[int(m.group(1))], new)
        bump("中英文间补空格")
        s = new
    return s


def fix_file(path):
    with open(path, encoding="utf-8") as f:
        raw = f.readlines()
    n_fm = len(raw) - len(strip_frontmatter(raw))
    out, in_code = [], False
    for idx, ln in enumerate(raw):
        if idx < n_fm:
            out.append(ln)
            continue
        if ln.strip().startswith("```"):
            in_code = not in_code
        out.append(fix_line(ln, in_code))
    if out != raw:
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(out)
    return FIX_STATS


# ---------- 主流程 ----------

def report_lines(path):
    """红线报告：返回 (输出行, 去代码块的正文行, ERROR 数, WARN 数)。lint 与审查计划共用。"""
    global ISSUES
    ISSUES = []
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.readlines()
    except (OSError, UnicodeDecodeError) as e:
        return [f"无法读取 {path}: {e}", "--- 共 1 个错误, 0 个警告 ---"], [], 1, 0
    body = strip_frontmatter(raw)
    lines = strip_code(body, start=len(raw) - len(body) + 1)
    check_headings(lines)
    check_sentences(lines)
    check_patterns(lines)
    n_err = sum(1 for x in ISSUES if x[0] == "ERROR")
    n_warn = sum(1 for x in ISSUES if x[0] == "WARN")
    out = ["✅ 未发现机械规则问题"] if not ISSUES else []
    shown = 0
    for level, rule, no, excerpt, advice in ISSUES:
        if level == "WARN" and rule == "中英文间缺空格":
            shown += 1
            if shown > 5:
                continue
        out.append(f"[{level}] 第{no}行 {rule}: {excerpt}  → {advice}")
    if shown > 5:
        out.append(f"[WARN] 中英文间缺空格: 其余 {shown - 5} 处从略")
    out.append(f"--- 共 {n_err} 个错误, {n_warn} 个警告 ---")
    return out, lines, n_err, n_warn


def lint(path, quiet=False):
    """红线检查 + 读感指标，打印报告，返回退出码（有 ERROR 或无法读取为 1）。"""
    out, lines, n_err, _ = report_lines(path)
    out = [f"\n===== {path} ====="] + out
    if not quiet:
        m = compute_metrics(lines) if lines else {}
        out.append(f"\n📊 {path} 读感指标（报告性，不影响退出码）")
        out += metrics_lines(m) if m else ["  正文样本不足，跳过"]
    print("\n".join(out))
    return 1 if n_err else 0


# ---------- 审查视图：逐节剖面、术语账本、速览、分节提取 ----------
# 视图一律带原文行号：判别者报的行号要能回原文核对。


def read_body(path):
    """返回 (去 frontmatter 后的正文行, 正文首行在原文件中的行号)。"""
    with open(path, encoding="utf-8") as f:
        raw = f.readlines()
    body = strip_frontmatter(raw)
    return body, len(raw) - len(body) + 1


def find_headings(body, start):
    """围栏代码块之外的标题：[(行号, 级别, 标题)]。"""
    out, in_code = [], False
    for i, ln in enumerate(body, start):
        s = ln.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            m = re.match(r"^(#{1,6})\s+(.*)$", s)
            if m:
                out.append((i, len(m.group(1)), m.group(2).strip()))
    return out


def numbered(lines, start):
    """带原文行号的文本：空行留空，其余行首加 L<行号>。"""
    out = []
    for i, ln in enumerate(lines, start):
        s = ln.rstrip("\n")
        out.append(s if not s.strip() else f"L{i}: {s}")
    return "\n".join(out) + "\n"


def outline_text(path):
    body, start = read_body(path)
    secs, cur, in_code, in_table = [], None, False, False
    for i, ln in enumerate(body, start):
        s = ln.strip()
        if s.startswith("```"):
            if not in_code and cur is not None:
                cur["blocks"] += 1
            in_code = not in_code
            continue
        if in_code:
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", s)
        if m:
            cur = {"line": i, "level": len(m.group(1)), "title": m.group(2).strip(),
                   "text": [], "blocks": 0}
            secs.append(cur)
            in_table = False
            continue
        if cur is None:
            cur = {"line": i, "level": 1, "title": "（首个标题之前）", "text": [], "blocks": 0}
            secs.append(cur)
        if s.startswith("|"):
            if not in_table:
                cur["blocks"] += 1
            in_table = True
            continue
        in_table = False
        if s.startswith("![") or "<img" in s:
            cur["blocks"] += 1
        if s:
            cur["text"].append(s)

    seen = set()
    out = [f"\n📑 {path} 逐节剖面（按顺序看各节的长度、密度、图表变化；先判全文逻辑，再逐节下钻）",
           "  行号 | 标题 | 行数 · 句均长 · 新术语 · 图表 | 首句"]
    for idx, sec in enumerate(secs):
        joined = strip_inline(" ".join(sec["text"]))
        sents = [len(re.sub(r"\s", "", x)) for x in re.split(r"[。！？!?]", joined)]
        sents = [n for n in sents if n >= 4]
        avg = round(statistics.mean(sents)) if sents else 0
        new = {w.lower() for w in latin_terms(" ".join(sec["text"]))} - seen
        seen |= new
        first = ""
        for t in sec["text"]:
            t = re.sub(r"^[-*\d.\s]+", "", strip_inline(t)).strip()
            if t:
                first = re.split(r"[。！？]", t)[0][:40]
                break
        nxt = secs[idx + 1] if idx + 1 < len(secs) else None
        if not sec["text"] and nxt and nxt["level"] > sec["level"]:
            first = "⚠ 无导语：标题下直接进入子节"
        indent = "  " * (sec["level"] - 1)
        out.append(f"  {sec['line']:>4} | {indent}{sec['title'][:30]} | "
                   f"{len(sec['text'])} · {avg} · {len(new)} · {sec['blocks']} | {first}")
    return "\n".join(out)


def outline(path):
    print(outline_text(path))


def term_defined(term, line):
    """启发式判断这一行是否在定义 term（中文技术文档常见的五种写法）。"""
    t = re.escape(term)
    pats = [
        rf"{t}\s*[（(](?!\s*(?:见|第|详见|参见|如|例如|下文|上文))[^）)]{{2,}}[）)]",
        rf"[（(]\s*(?:下称|简称|以下简称|即)?\s*{t}\s*[）),，、]",
        rf"(?:^|[。；：，、！？*「（(])\s*{t}\s*(?:是|指|即|意为|表示|定义为|的语义是|的含义是)",
        rf"{t}(?:\s*[一-鿿]{{1,3}})?\s*[：:]\s*[「“]",
        rf"\*\*{t}\*\*\s*[：:]",
    ]
    return any(re.search(p, line, re.I) for p in pats)


CN_CAND = re.compile(r"\*\*([^*\n]{2,12})\*\*|「([^」\n]{2,12})」")
# 定义句里被定义的中文词：「返修单是工单系统里的一类工单」→ 返修单
DEF_CN = re.compile(r"(?:^|[。；：，、！？*「（(])\s*([一-鿿]{2,8}?)\s*(?:是|指|即|意为|表示|定义为|的含义是)")


def load_wordlist(path):
    """先决知识词表：每行一个词，# 开头为注释。"""
    words = set()
    with open(path, encoding="utf-8") as f:
        for ln in f:
            w = ln.strip().lower()
            if w and not w.startswith("#"):
                words.add(w)
    return words


def cn_candidates(lines, prereq=None):
    """中文术语候选，两通道合并：{词: (首现行, 次数, 来源)}。

    统计通道（主，需 jieba）：TF-IDF 关键词——文档内高频、通用语料低频，
    不依赖作者的标记习惯；分词粒度不可控（「节点池」可能被切开），由标记通道补。
    标记通道（辅）：被加粗或「」包裹过的短语——作者标记过的多半是术语。
    两条都不含语义判定，最终由逐节审查确认。"""
    body_lines = [(i, ln) for i, ln in lines if not ln.lstrip().startswith(("#", "|", ">"))]
    text_all = "".join(ln for _, ln in body_lines)
    words = {}  # {词: 来源}，统计优先

    try:
        import jieba
        import jieba.analyse
        jieba.setLogLevel(20)  # 静默「Building prefix dict」初始化输出
        tags = jieba.analyse.extract_tags(text_all, topK=30)
        for w in tags:
            w = w.strip()
            if len(w) >= 2 and not re.search(r"[A-Za-z0-9]", w):
                words.setdefault(w, "统计")
    except ImportError:
        pass

    for i, ln in body_lines:
        for m in CN_CAND.finditer(ln):
            w = (m.group(1) or m.group(2)).strip()
            if not w or re.search(r"[A-Za-z0-9]", w):
                continue  # 含拉丁或数字的走拉丁通道或属普通词
            words.setdefault(w, "标记")

    out = {}
    for w, src in words.items():
        if prereq and w.lower() in prereq:
            continue
        n = text_all.count(w)
        if n < 2:
            continue
        fi = next((i for i, ln in body_lines if w in strip_inline(ln)), 0)
        out[w] = (fi, n, src)
    # 嵌套去重：A 是 B 的子串且出现次数相同，说明 A 只在 B 里出现，去掉 A
    for a in list(out):
        for b, (fb, nb, sb) in out.items():
            if a != b and a in b and out[a][1] == nb:
                out.pop(a, None)
                break
    return out


def terms_text(path, prereq=None):
    body, start = read_body(path)
    lines = strip_code(body, start=start)
    first, count, shown, skipped = {}, {}, {}, 0
    for i, ln in lines:
        if ln.lstrip().startswith("#"):
            continue  # 标题里的术语不算首现，也不算定义
        for w in latin_terms(ln):
            k = w.lower()
            if prereq and k in prereq:
                skipped += 1
                continue
            count[k] = count.get(k, 0) + 1
            if k not in first:
                first[k], shown[k] = i, w
    core = sorted((k for k in first if count[k] >= 2), key=lambda k: first[k])
    defined = {}
    for k in core:
        for i, ln in lines:
            if not ln.lstrip().startswith("#") and term_defined(shown[k], strip_inline(ln)):
                defined[k] = i
                break
    late = [k for k in core if k in defined and defined[k] > first[k]]
    none = sorted((k for k in core if k not in defined), key=lambda k: -count[k])
    out = [f"\n📒 {path} 术语账本（出现两次以上；定义识别为启发式，逐条人工确认）"]
    if prereq is not None:
        out.append(f"  先决知识词表已过滤 {skipped} 处（k8s 等通用词，读者默认认识）")
    out.append(f"  拉丁术语 {len(core)} 个：首现即定义 {len(core) - len(late) - len(none)}、"
               f"后置定义 {len(late)}、未见定义 {len(none)}")
    for k in late:
        out.append(f"  [后置定义] {shown[k]}：第 {first[k]} 行首现，第 {defined[k]} 行才定义（出现 {count[k]} 次）")
    for k in none[:30]:
        out.append(f"  [未见定义] {shown[k]}：第 {first[k]} 行首现（出现 {count[k]} 次）")
    if len(none) > 30:
        out.append(f"  [未见定义] 其余 {len(none) - 30} 个从略")
    cands = cn_candidates(lines, prereq=prereq)
    cn_undef = {w: v for w, v in cands.items()
                if not any(term_defined(w, strip_inline(ln)) for _, ln in lines if not ln.lstrip().startswith("#"))}
    if cn_undef:
        try:
            import jieba  # noqa: F401
            chan = "统计 TF-IDF 为主，加粗/引号标记为辅"
        except ImportError:
            chan = "仅加粗/引号标记通道（pip install jieba 可启用统计通道）"
        out.append(f"  中文候选（{chan}；出现两次以上、未见定义句式）{len(cn_undef)} 个：")
        for w, (fi, n, src) in sorted(cn_undef.items(), key=lambda x: -x[1][1])[:20]:
            out.append(f"  [中文候选] {w}：第 {fi} 行首现（出现 {n} 次，{src}通道）")
    if none or cn_undef:
        out.append("  注：候选清单供逐节审查时核对；文档声明了读者与先决知识，才能确定哪些必须定义。")
    return "\n".join(out)


def terms(path, prereq=None):
    print(terms_text(path, prereq))


def section(path, at, with_prefix=False):
    """输出「标题目录 + [前文] + 指定节原文」，都带原文行号，供隔离审查使用。"""
    body, start = read_body(path)
    body = [ln.rstrip("\n") for ln in body]
    heads = find_headings(body, start)
    hit = [h for h in heads if h[0] <= at]
    if not hit:
        print(f"第 {at} 行之前没有标题")
        return 1
    line, level, title = hit[-1]
    end = start + len(body)
    for h in heads:
        if h[0] > line and h[1] <= level:
            end = h[0]
            break
    print("== 标题目录（读者可见的侧边目录，带原文行号） ==")
    for h_line, h_level, h_title in heads:
        print(f"{'  ' * (h_level - 1)}- L{h_line}: {h_title}")
    if with_prefix and line > start:
        print(f"\n== 前文（读者已经读完的部分；行首 L<数字> 是原文行号） ==")
        print(numbered(body[:line - start], start), end="")
    print(f"\n== 本节原文：{title}（行首 L<数字> 是原文行号） ==")
    print(numbered(body[line - start:end - start], line), end="")
    return 0


def skim_lines(path):
    """速览视图的各行（带原文行号）：每个标题 + 其后首段 + mermaid 图。"""
    body, start = read_body(path)
    out, in_code, lang, buf, buf_start = [], False, "", [], 0
    taken, para = True, []

    def flush():
        if para:
            out.extend(para)
            out.append("")
            para.clear()

    for n, ln in enumerate(body, start):
        st = ln.strip()
        if st.startswith("```"):
            if not in_code:
                if para:
                    flush()
                    taken = True
                in_code, lang, buf, buf_start = True, st[3:].strip().lower(), [], n
            else:
                if lang == "mermaid":
                    out.append(f"L{buf_start}: ```mermaid")
                    out.extend(f"L{buf_start + k + 1}: {b}" for k, b in enumerate(buf))
                    out.append(f"L{n}: ```")
                    out.append("")
                in_code = False
            continue
        if in_code:
            buf.append(ln.rstrip("\n"))
            continue
        t = re.match(r"^<title>(.*)</title>$", st)
        if t:
            out.append(f"L{n}: 文档标题：{t.group(1).strip()}")
            out.append("")
            continue
        if re.match(r"^#{1,6}\s", st):
            flush()
            out.append(f"L{n}: {st}")
            out.append("")
            taken = False
            continue
        if taken or st.startswith("|"):
            continue
        if not st:
            if para:
                flush()
                taken = True
            continue
        para.append(f"L{n}: {st}")
    flush()
    return out


def skim(path):
    """速览视图：标题 + 各节首段 + 图，带原文行号，模拟自上而下的第一遍阅读。"""
    print(f"# 速览视图（标题 + 各节首段 + 图；行首 L<数字> 是原文行号）\n")
    print("\n".join(skim_lines(path)))


# ---------- 审查流水线（v2.3）：--review-plan / --review-status / --review-score ----------

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REF_DIR = os.path.normpath(os.path.join(SCRIPT_DIR, "..", "references"))
PKG_DIR = os.path.join(REF_DIR, "packages")
GENRE_FILES = {
    "tech": "technical-docs.md", "tutorial": "technical-docs.md", "report": "leadership-report.md",
    "email": "business-email.md", "speech": "conference-speech.md", "tracking": "engineering-tracking.md",
    "survey": "survey-report.md",
}
# 包编号: (检查包文件, 检查项)。检查项的完整定义只在检查包里，这里只列编号，用于核对覆盖率。
PACKAGES = {
    "P1": ("P1-entry.md", ("F10", "F12", "标题主线")),
    "P2": ("P2-known.md", ("F9", "F7", "F17a", "F17b", "F17c", "F17d", "承诺兑现")),
    "P3": ("P3-evidence.md", ("F5", "F8", "F1", "数字出处", "绝对化断言")),
    "P4": ("P4-structure.md", ("F6", "F2", "F3", "F4", "F11", "段首主旨", "段间衔接")),
    "P5": ("P5-readaloud.md", ("F13", "F14", "F15", "F16")),
    "P6": ("P6-genre.md", None),
    "P6T": ("P6-genre-tutorial.md",
            ("概述", "前置条件", "每步可做", "命令可运行", "版本锚定", "已知问题前置", "禁忌")),
}
DEPTHS = ("auto", "quick", "standard", "full")
REVIEW_FORMAT = """OK <项>                          查过，没有问题
NA <项> <原因>                   这一项对本单元不适用
FIND <项> <原文行号> <blocker|major|minor> 「原句片段」→ 一句改法"""


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def doc_info(path):
    """文档的结构信息：原始行、正文首行号、围栏外的标题、内容哈希。"""
    with open(path, encoding="utf-8") as f:
        raw = f.read().split("\n")
    body_start = len(raw) - len(strip_frontmatter(raw)) + 1
    heads, in_code = [], False
    for i in range(body_start - 1, len(raw)):
        s = raw[i].strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            m = re.match(r"^(#{1,6})\s+(.*)$", s)
            if m:
                heads.append((i + 1, len(m.group(1)), m.group(2).strip()))
    return {"raw": raw, "start": body_start, "heads": heads,
            "sha256": hashlib.sha256("\n".join(raw).encode("utf-8")).hexdigest()[:16]}


def split_window(lines, a, b, max_lines):
    """把 [a, b) 行按空行切成不超过 max_lines 的窗口；没有空行可切时硬切。"""
    out, start = [], a
    while start < b:
        end = min(start + max_lines, b)
        if end < b:
            cut = max((k for k in range(start + 1, end) if not lines[k].strip()), default=None)
            if cut is not None and cut > start:
                end = cut
        out.append((start, end))
        start = end
    return out


def build_units(info, depth, min_lines=40, max_lines=120):
    """审查单元：最高级别的节为基，短节合并到 min_lines 以上，长节按子标题或空行切到 max_lines 以内。

    返回 [{"title", "a", "b"}]，a/b 是 0 起的行下标区间。没有标题或快速档时全文是一个单元。"""
    raw, heads, n = info["raw"], info["heads"], len(info["raw"])
    body0 = info["start"] - 1
    if depth == "quick" or not heads:
        return [{"title": "全文", "a": body0, "b": n}]
    title_line = None
    if (heads[0][1] == 1 and sum(1 for h in heads if h[1] == 1) == 1
            and not any(raw[k].strip() for k in range(body0, heads[0][0] - 1))):
        title_line = heads[0][0]
    secs = [h for h in heads if h[0] != title_line]
    if not secs:
        return [{"title": "全文", "a": body0, "b": n}]
    top = min(h[1] for h in secs)
    tops = [h for h in secs if h[1] == top]
    pieces = []
    first = tops[0][0] - 1
    if any(raw[k].strip() for k in range(body0, first)):
        pieces.append(("（文首）", body0, first))
    for idx, (line, _, title) in enumerate(tops):
        end = tops[idx + 1][0] - 1 if idx + 1 < len(tops) else n
        if end - line + 1 <= max_lines:
            pieces.append((title, line - 1, end))
            continue
        subs = [h for h in secs if line < h[0] <= end and h[1] == top + 1]
        if len(subs) >= 2:
            if any(raw[k].strip() for k in range(line, subs[0][0] - 1)):
                pieces.append((title, line - 1, subs[0][0] - 1))
            for j, (sl, _, st) in enumerate(subs):
                se = subs[j + 1][0] - 1 if j + 1 < len(subs) else end
                pieces.extend((f"{title} / {st}", wa, wb) for wa, wb in split_window(raw, sl - 1, se, max_lines))
        else:
            pieces.extend((title, wa, wb) for wa, wb in split_window(raw, line - 1, end, max_lines))
    units, cur = [], None
    for title, a, b in pieces:
        if cur is None:
            cur = {"titles": [title], "a": a, "b": b}
        elif cur["b"] - cur["a"] < min_lines and b - cur["a"] <= max_lines:
            cur["titles"].append(title)
            cur["b"] = b
        else:
            units.append(cur)
            cur = {"titles": [title], "a": a, "b": b}
    if cur:
        units.append(cur)
    for u in units:
        u["title"] = "、".join(u.pop("titles"))
    return units


def known_terms(pre, unit, prereq=None):
    """前文术语线索：前文出现过、本单元又用到的术语；本单元首次出现的术语；先用后解候选。

    前文为空（第一个单元）时仍然输出后两类。全部是工具预筛的候选，由判别者确认。"""
    both = pre + unit
    seen = {}
    for i, ln in pre:
        if ln.lstrip().startswith("#"):
            continue
        for w in latin_terms(ln):
            seen.setdefault(w.lower(), (i, w))
    in_unit = {}
    for i, ln in unit:
        if ln.lstrip().startswith("#"):
            continue
        for w in latin_terms(ln):
            in_unit.setdefault(w.lower(), {"shown": w, "lines": []})["lines"].append(i)
    back, new = [], []
    for k, d in in_unit.items():
        if prereq and k in prereq:
            continue
        if k in seen:
            defd = any(term_defined(seen[k][1], strip_inline(ln)) for _, ln in pre)
            back.append(f"{seen[k][1]}（前文第 {seen[k][0]} 行首现，{'前文已定义' if defd else '前文未见定义'}）")
        else:
            defd = any(term_defined(d["shown"], strip_inline(ln)) for _, ln in unit)
            new.append(f"{d['shown']}（第 {d['lines'][0]} 行{'，已定义' if defd else '，未见定义'}）")
    cands = cn_candidates(both, prereq=prereq)
    unit_text = "".join(ln for _, ln in unit)
    cn = [f"{w}（第 {fi} 行首现）" for w, (fi, _, _) in cands.items()
          if w in unit_text and not any(term_defined(w, strip_inline(ln)) for _, ln in both)]
    # 先用后解候选：首现行在本单元，解释行晚于首现行（含本单元之内先用后解）
    late = []
    for k, d in in_unit.items():
        fl = seen.get(k, (d["lines"][0],))[0]
        if fl in d["lines"]:
            dl = next((i for i, ln in both if term_defined(d["shown"], strip_inline(ln))), None)
            if dl is not None and dl > fl:
                late.append(f"{d['shown']}（第 {fl} 行先用，第 {dl} 行才解释）")
    use = [(i, ln) for i, ln in both if not ln.lstrip().startswith("#")]  # 标题里的词不算使用
    for w, (fi, _, _) in cands.items():
        if w in unit_text:
            dl = next((i for i, ln in both if term_defined(w, strip_inline(ln))), None)
            if dl is not None and dl > fi:
                late.append(f"{w}（第 {fi} 行先用，第 {dl} 行才解释）")
    defined = set()
    for i, ln in use:  # 从定义句反查：被定义的中文词，首次使用是否早于定义
        for m in DEF_CN.finditer(strip_inline(ln)):
            w = m.group(1)
            if w in defined:
                continue
            defined.add(w)
            fl = next((k for k, t in use if w in strip_inline(t)), None)
            if fl is not None and fl < i:
                late.append(f"{w}（第 {fl} 行先用，第 {i} 行才解释）")
    out = ["== 前文术语线索（工具预筛，候选需人工确认） ==",
           ("这是第一个单元，之前没有前文；下面的术语都是本文首现。" if not pre
            else "前文出现过、本单元又用到：" + ("、".join(back[:20]) if back else "无")),
           "本单元首次出现（核对前句和本句有没有解释，F9）：" + ("、".join(new[:20]) if new else "无")]
    if late:
        out.append("先用后解候选（F9，逐个确认）：" + "、".join(late[:15]))
    if cn:
        out.append("中文候选（出现两次以上、未见定义句式）：" + "、".join(cn[:15]))
    return "\n".join(out)


def make_views(path, info, out_dir, units, chunks, prereq=None):
    """生成隔离视图：速览、剖面、术语账本、lint 报告、全文、分块、逐单元（带前文术语线索）。"""
    views = os.path.join(out_dir, "views")
    raw, body0 = info["raw"], info["start"] - 1
    write_text(os.path.join(views, "skim.md"),
               "# 速览视图（标题 + 各节首段 + 图；行首 L<数字> 是原文行号）\n\n" + "\n".join(skim_lines(path)) + "\n")
    write_text(os.path.join(views, "outline.md"), outline_text(path) + "\n")
    write_text(os.path.join(views, "terms.md"), terms_text(path, prereq) + "\n")
    write_text(os.path.join(views, "lint.txt"), "\n".join(report_lines(path)[0]) + "\n")
    write_text(os.path.join(views, "full.md"), "== 全文（行首 L<数字> 是原文行号） ==\n" + numbered(raw[body0:], body0 + 1))
    names = []
    for k, (a, b) in enumerate(chunks):
        names.append(f"chunk-{k + 1:02d}.md")
        write_text(os.path.join(views, names[-1]),
                   f"== 原文（第 {a + 1}–{b} 行；行首 L<数字> 是原文行号） ==\n"
                   + numbered(raw[max(a, body0):b], max(a, body0) + 1))
    heads = [f"- L{l}: {'  ' * (lv - 1)}{t}" for l, lv, t in info["heads"]]
    for k, u in enumerate(units):
        a, b = u["a"], u["b"]
        ua = max(a, body0)
        text = [f"== 审查单元 {k + 1:02d}：{u['title']}（原文第 {ua + 1}–{b} 行） ==", "",
                "== 标题目录（带原文行号） ==", *heads, ""]
        pre = strip_code(raw[body0:a], start=body0 + 1)
        text += [known_terms(pre, strip_code(raw[a:b], start=a + 1), prereq), ""]
        if a > body0:
            write_text(os.path.join(views, f"prefix-u{k + 1:02d}.md"),
                       "== 前文（读者已经读完的部分；行首 L<数字> 是原文行号） ==\n"
                       + numbered(raw[body0:a], body0 + 1))
        text += ["== 本单元原文（按顺序读；行首 L<数字> 是原文行号） ==", numbered(raw[ua:b], ua + 1)]
        write_text(os.path.join(views, f"u{k + 1:02d}.md"), "\n".join(text))
    return names


def task_instruction(t, out_dir):
    """判别者的完整指令：只读哪些输入、检查包全文、输出格式与输出文件。"""
    pkg_path = os.path.join(PKG_DIR, t["pkg_file"])
    body = "（找不到检查包文件，按任务清单里的检查项编号审查。）"
    if os.path.exists(pkg_path):
        with open(pkg_path, encoding="utf-8") as f:
            body = f.read()
    ins = "\n".join(f"- {p}" for p in t["inputs"])
    lines = [f"# 审查任务 {t['id']}", "",
             "你是写作规范的审查员。这个任务只做下面这一个检查包。输入清单之外的文件一律不打开，"
             "包括仓库里的其他规范、例句库、别的任务文件。", "",
             "## 输入（只读这些）", ins, "",
             "## 检查包", "", body.rstrip(), "",
             "## 输出", "",
             f"把结果写入 `{t['outputs'][0]}`（目录已存在）。每个检查项至少一行：", "",
             "```", REVIEW_FORMAT, "```", "",
             "- 一个检查项可以有多条 FIND；每个检查项都必须有 OK、NA 或 FIND 之一，检查项名称照抄检查包里的编号。",
             "- 原句片段逐字抄自输入里带行号的原文，30 字以内。脚本会拿它回原文核对，对不上的发现不计入。",
             "- 行号用输入里行首的 L 数字。",
             "- 严重度：blocker = 读者会做错或读不懂；major = 读者要停下来回翻或猜测；minor = 读着别扭。",
             "- 只检测，不修改任何输入文件。",
             "- 写完后在文件最后一行单独写：DONE", ""]
    if len(t["outputs"]) > 1:
        lines += [f"另把本单元审完后的「读者已知台账」写入 `{t['outputs'][1]}`，写法见检查包末尾。", ""]
    lines += ["最终回复只写一行：「完成」，或「未完成：原因」。"]
    write_text(os.path.join(out_dir, "tasks", t["id"] + ".md"), "\n".join(lines) + "\n")


def review_plan(path, out_dir=None, depth="auto", genre="tech", prereq=None, round_no=1, max_lines=120):
    """生成审查计划：plan.json / plan.md、任务指令 tasks/、隔离视图 views/。"""
    if not os.path.isfile(path):
        print(f"找不到文件: {path}")
        return 2
    info = doc_info(path)
    n = len(info["raw"])
    if depth == "auto":
        nonempty = sum(1 for ln in info["raw"] if ln.strip())
        depth = ("quick" if nonempty <= 40 and len(info["heads"]) <= 4
                 else "standard" if n <= 3 * max_lines else "full")
    if out_dir is None:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(path)), ".review",
                               os.path.splitext(os.path.basename(path))[0])
    plan_path = os.path.join(out_dir, "plan.json")
    path = os.path.abspath(path)
    sha = info["sha256"]
    body0, whole = info["start"] - 1, (info["start"] - 1, n)

    if round_no > 1:
        if not os.path.exists(plan_path):
            print(f"第 {round_no} 轮需要已有的计划：{plan_path}")
            return 2
        with open(plan_path, encoding="utf-8") as f:
            plan = json.load(f)
        depth = plan["depth"]
    else:
        plan = {"doc": path, "depth": depth, "genre": genre, "max_lines": max_lines, "rounds": [], "tasks": []}
    if depth == "quick" or (depth == "standard" and n <= max_lines):
        chunks = [whole]
    else:
        chunks = split_window(info["raw"], body0, n, max_lines)
    units = build_units(info, depth, 40, max_lines)
    if plan.get("sha256") != sha:
        chunk_names = make_views(path, info, out_dir, units, chunks, prereq)
        plan.update(sha256=sha, units=units, chunks=chunks, views=chunk_names)
    else:
        chunk_names = plan["views"]
    plan["rounds"].append(round_no)

    def view(name):
        return os.path.join(out_dir, "views", name)

    def state(name):
        return os.path.join(out_dir, "state", name)

    pkg6 = "P6T" if genre == "tutorial" else "P6"
    new_tasks = []

    def add(pkg, tag, span, inputs, state_out=None, seq=None):
        name, items = PACKAGES[pkg]
        t = {"id": f"r{round_no}-{'P6' if pkg == 'P6T' else pkg}-{tag}", "round": round_no,
             "pkg": "P6" if pkg == "P6T" else pkg, "pkg_file": name, "items": list(items or []),
             "lines": [span[0] + 1, span[1]], "inputs": inputs, "sha256": sha, "seq": seq,
             "outputs": [os.path.join(out_dir, "findings", f"r{round_no}-{'P6' if pkg == 'P6T' else pkg}-{tag}.md")]}
        if state_out:
            t["outputs"].append(state_out)
        new_tasks.append(t)

    suffix = "" if round_no == 1 else f"-r{round_no}"
    if round_no == 1 and depth == "quick":
        for pkg in ("P3", "P5", pkg6):
            ins = [view(chunk_names[0]), view("lint.txt")]
            if pkg == "P6":
                ins.append(os.path.join(REF_DIR, GENRE_FILES[genre]))
            add(pkg, "c01", whole, ins)
    elif round_no == 1:
        add("P1", "skim", whole, [view("skim.md")])
        for k, u in enumerate(units):
            ins = [view(f"u{k + 1:02d}.md")] + ([state(f"u{k:02d}{suffix}.md")] if k else [])
            add("P2", f"u{k + 1:02d}", (u["a"], u["b"]), ins, state_out=state(f"u{k + 1:02d}{suffix}.md"), seq=k + 1)
        for k, c in enumerate(chunks):
            add("P3", f"c{k + 1:02d}", c, [view(chunk_names[k]), view("lint.txt")])
        p4 = ([view("full.md"), view("outline.md"), view("lint.txt")] if n <= 3 * max_lines
              else [view("skim.md"), view("outline.md")])
        add("P4", "all", whole, p4)
        for k, c in enumerate(chunks):
            add("P5", f"c{k + 1:02d}", c, [view(chunk_names[k]), view("lint.txt")])
            ins = [view(chunk_names[k]), view("lint.txt")]
            if pkg6 == "P6":
                ins.append(os.path.join(REF_DIR, GENRE_FILES[genre]))
            add(pkg6, f"c{k + 1:02d}", c, ins)
    else:
        # 第 2 轮起只重审方差最大的两个包：读出声、逐节读者已知。换一个全新的判别者，发现取并集。
        for k, c in enumerate(chunks):
            add("P5", f"c{k + 1:02d}", c, [view(chunk_names[k]), view("lint.txt")])
        for k, u in enumerate(units):
            ins = [view(f"u{k + 1:02d}.md")] + ([state(f"u{k:02d}{suffix}.md")] if k else [])
            add("P2", f"u{k + 1:02d}", (u["a"], u["b"]), ins, state_out=state(f"u{k + 1:02d}{suffix}.md"), seq=k + 1)
    for name in ("findings", "state"):
        os.makedirs(os.path.join(out_dir, name), exist_ok=True)  # 判别者往这里写
    for t in new_tasks:
        task_instruction(t, out_dir)
    plan["tasks"].extend(new_tasks)
    write_text(plan_path, json.dumps(plan, ensure_ascii=False, indent=2))

    md = [f"# 审查计划：{os.path.basename(path)}", "",
          f"深度 {plan['depth']}｜本轮 {round_no}｜单元 {len(units)}｜分块 {len(chunks)}｜sha256 {sha}", "",
          "## 派发方法", "",
          "- 每个任务交给一个全新上下文的子 agent，给它的提示只有一句：「读取并严格执行 <任务文件>」。",
          "- P2 任务按单元顺序串行：后一个任务的输入里有前一个写下的读者已知台账。其余任务可以并行。",
          "- 没有子 agent 时，主 agent 按下面的顺序自己审：读完一个任务文件、审一遍、落一次盘。",
          "- 每个阶段结束运行 `python3 scripts/style_lint.py --review-status <本目录>`，以它的退出码为准。", "",
          "## 任务", ""]
    for t in plan["tasks"]:
        md.append(f"- [ ] `{t['id']}` → `{os.path.join('tasks', t['id'] + '.md')}`"
                  f"（第 {t['lines'][0]}–{t['lines'][1]} 行；{len(t['items']) or '场景'} 项）")
    write_text(os.path.join(out_dir, "plan.md"), "\n".join(md) + "\n")
    print(f"审查计划：{out_dir}")
    print(f"  深度 {plan['depth']}｜本轮 {round_no}｜单元 {len(units)}｜分块 {len(chunks)}｜新增任务 {len(new_tasks)}"
          f"（累计 {len(plan['tasks'])}）")
    for t in new_tasks:
        print(f"  - {t['id']}：第 {t['lines'][0]}–{t['lines'][1]} 行 → {os.path.relpath(t['outputs'][0], out_dir)}")
    return 0


def norm_item(s):
    return re.sub(r"[\s\-_·：:（）()。，,、。]", "", s).lower()


REC_OK = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*(OK|NA)\s+(\S+)")
REC_FIND = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*FIND\s+(\S+)\s+L?(\d+)\s+(blocker|major|minor)\s*"
                      r"[「\"“‘'](.+?)[」\"”’']\s*(?:→|->|—|:|：)\s*(.*)$")
REC_VERDICT = re.compile(r"^\s*(?:[-*]\s*)?VERDICT\s+(\S+?)#(\d+)\s+(adopt|reject)\b\s*(.*)$", re.I)
REC_FIXED = re.compile(r"^\s*(?:[-*]\s*)?FIXED\s+(\S+?)#(\d+)\s+L?(\d+)?")


def parse_findings(text):
    """判别者输出 → {answers: 已作答的检查项, items: ITEMS 行声明的检查项, finds: [(项, 行, 严重度, 引文)],
    done, bad: 格式不符的行}。"""
    rec = {"answers": set(), "items": [], "finds": [], "done": False, "bad": []}
    for ln in text.split("\n"):
        if re.match(r"^\s*DONE\b", ln):
            rec["done"] = True
            continue
        m = re.match(r"^\s*(?:[-*]\s*)?ITEMS\s+(.+)$", ln)
        if m:  # 通用场景包：判别者自己选的检查项
            rec["items"] = [norm_item(x) for x in re.split(r"[,，、]", m.group(1)) if x.strip()]
            continue
        if "<项>" in ln or "原句片段" in ln:
            continue  # 判别者照抄的格式说明
        m = REC_FIND.match(ln)
        if m:
            rec["finds"].append((norm_item(m.group(1)), int(m.group(2)), m.group(3), m.group(4)))
            rec["answers"].add(norm_item(m.group(1)))
        elif re.match(r"^\s*(?:[-*]|\d+[.)])?\s*FIND\b", ln):
            rec["bad"].append(ln.strip()[:50])
        else:
            m = REC_OK.match(ln)
            if m:
                rec["answers"].add(norm_item(m.group(2)))
    return rec


def ground(quote, line, raw):
    """引文落点：先对所报行，再按引文全文回查。返回 (ok|fixed|none|ambig, 行号)。"""
    parts = [p for p in re.split(r"…+|\.{3,}", re.sub(r"\s+", "", quote)) if p]
    if not parts:
        return "none", line

    def has(n):
        t = re.sub(r"\s+", "", raw[n - 1]) if 0 < n <= len(raw) else ""
        return all(p in t for p in parts)

    if has(line):
        return "ok", line
    hits = [k for k in range(1, len(raw) + 1) if has(k)]
    if len(hits) == 1:
        return "fixed", hits[0]
    return ("ambig" if hits else "none"), line


def review_status(out_dir, gate="review"):
    """审查状态：覆盖率、引文落点、核实与修改进度。gate=review 要求审完，gate=fix 要求改完。"""
    plan_path = os.path.join(out_dir, "plan.json")
    if not os.path.exists(plan_path):
        print(f"找不到审查计划：{plan_path}（先运行 --review-plan）")
        return 2
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    doc = plan["doc"]
    out = [f"===== 审查状态 {out_dir} =====", f"文档：{doc}"]
    if not os.path.exists(doc):
        print("\n".join(out + ["文档不存在，无法核对"]))
        return 1
    info = doc_info(doc)
    raw = info["raw"]
    same = info["sha256"] == plan.get("sha256")
    out.append(f"sha256 {info['sha256']}（{'与计划一致' if same else '文档在生成计划后改过，先重新 --review-plan'}）")
    out.append(f"深度 {plan.get('depth')}｜轮次 {max(plan.get('rounds') or [1])}｜任务 {len(plan['tasks'])}")
    _, _, n_err, n_warn = report_lines(doc)
    out.append(f"lint：{n_err} ERROR，{n_warn} WARN")
    problems = ["文档已改动"] if not same else []
    if gate == "fix" and n_err:
        problems.append(f"lint {n_err} 个 ERROR")
    cells_done = cells_total = 0
    missing, bad_format, bad_quote, cur, fixed_line = [], [], [], [], 0
    for t in plan["tasks"]:
        if t.get("sha256") != info["sha256"]:
            continue  # 往轮任务对应旧稿，它的发现只留在报告里
        planned = [norm_item(x) for x in t["items"]]
        fp = os.path.join(out_dir, "findings", t["id"] + ".md")
        if not os.path.exists(fp):
            missing.append(f"{t['id']}（无输出）")
            cells_total += len(planned)
            continue
        with open(fp, encoding="utf-8") as f:
            rec = parse_findings(f.read())
        planned = planned or rec["items"]
        cells_total += len(planned)
        for it in planned:
            if it in rec["answers"]:
                cells_done += 1
            else:
                missing.append(f"{t['id']} 未作答 {it}")
        if not rec["done"]:
            missing.append(f"{t['id']}（缺 DONE 行）")
        bad_format += [f"{t['id']}：{b}" for b in rec["bad"]]
        for k, (item, line, sev, quote) in enumerate(rec["finds"], 1):
            state, line2 = ground(quote, line, raw)
            if state in ("ok", "fixed"):
                fixed_line += state == "fixed"
                cur.append((f"{t['id']}#{k}", item, line2, sev))
            else:
                bad_quote.append(f"{t['id']}#{k} {item.upper()}@L{line}「{quote[:14]}」")

    def marks(name, rx):
        d = {}
        p = os.path.join(out_dir, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                for ln in f:
                    m = rx.match(ln)
                    if m:
                        d[f"{m.group(1)}#{m.group(2)}"] = (m.group(3) or "").lower()
        return d

    verd = marks("verdicts.md", REC_VERDICT)
    fixed = set(marks("fixes.md", REC_FIXED))
    adopts = [c for c in cur if verd.get(c[0]) == "adopt"]
    n_rej = sum(1 for c in cur if verd.get(c[0]) == "reject")
    open_items = [c for c in adopts if c[0] not in fixed]
    sev = {s: sum(1 for c in open_items if c[3] == s) for s in ("blocker", "major", "minor")}
    out.append(f"覆盖：{cells_done}/{cells_total} 单元×检查项")
    out.append(f"引文：{len(cur) + len(bad_quote)} 条发现，对上原文 {len(cur)}"
               f"（其中行号由引文纠正 {fixed_line}），对不上 {len(bad_quote)}")
    out.append(f"核实：{sum(1 for c in cur if c[0] in verd)}/{len(cur)} 条有结论（采纳 {len(adopts)}，驳回 {n_rej}）")
    has_fixes = os.path.exists(os.path.join(out_dir, "fixes.md"))
    out.append(f"修改：{'未开始' if not has_fixes else f'已处理 {len(adopts) - len(open_items)}/{len(adopts)}'}；"
               f"未处理的采纳项 blocker {sev['blocker']}，major {sev['major']}，minor {sev['minor']}")
    for label, items in (("未完成", missing), ("格式不符", bad_format), ("引文对不上", bad_quote)):
        if items:
            out.append(f"{label}（{len(items)}）：" + "；".join(items[:12]) + ("…" if len(items) > 12 else ""))
    review_ok = not (problems or missing or bad_format or bad_quote) and all(c[0] in verd for c in cur)
    fix_ok = review_ok and not open_items and not n_err
    out.append(f"审完：{'OK' if review_ok else '缺项'}")
    out.append(f"改完：{'OK' if fix_ok else '缺项' if has_fixes else '未开始'}")
    print("\n".join(out))
    return 0 if (fix_ok if gate == "fix" else review_ok) else 1


def review_score(out_dir, key_path, tol=1):
    """把本轮稿件的发现对回埋点答案：识别（类别相符）、定位到行但类别不同、未定位。"""
    with open(os.path.join(out_dir, "plan.json"), encoding="utf-8") as f:
        plan = json.load(f)
    info = doc_info(plan["doc"])
    raw = info["raw"]
    finds = []
    for t in plan["tasks"]:
        fp = os.path.join(out_dir, "findings", t["id"] + ".md")
        if t.get("sha256") != info["sha256"] or not os.path.exists(fp):
            continue
        with open(fp, encoding="utf-8") as f:
            for item, line, _, quote in parse_findings(f.read())["finds"]:
                state, line2 = ground(quote, line, raw)
                if state in ("ok", "fixed"):
                    finds.append((item, line2, t["pkg"], quote))
    with open(key_path, encoding="utf-8") as f:
        raw_rows = [r.split("\t") for r in f.read().split("\n") if r.strip()]
    cols = {"id": 0, "item": 1, "line": 2, "anchor": 3}
    if raw_rows and raw_rows[0][0] == "id":  # 首行是表头时按表头取列
        cols = {name: k for k, name in enumerate(raw_rows[0]) if name in cols}
        raw_rows = raw_rows[1:]
    rows = [(r[cols["id"]], r[cols["item"]], int(r[cols["line"]]), r[cols["anchor"]]) for r in raw_rows]
    ident = located = trap_hit = n_trap = 0
    missed, diff, per = [], [], {}
    used = set()
    for kid, kitem, kline, anchor in rows:
        if kitem.upper() == "TRAP":
            # 干扰项：读出声自然的句子。只有读出声包把它记成 F14~F16 才算被带偏；
            # 证据包、场景包引用这句话去说版本范围，是正当的
            n_trap += 1
            trap_hit += any(f[2] == "P5" and f[0] in ("f14", "f15", "f16") and abs(f[1] - kline) <= tol
                            and re.sub(r"\s", "", anchor) in re.sub(r"\s", "", f[3]) for f in finds)
            continue
        fam = "F17" if kitem.startswith("F17") else kitem
        a, b = per.get(fam, (0, 0))
        # 全文级问题（背景缺失、无总览、结论埋没）的发现落在「该补/该提到的地方」，离锚句可以远一些
        reach = max(tol, 8) if kitem in ("F10", "F12", "F6") else tol

        def compat(f):  # 类别必须完全相符；只有写成 P 开头的泛场景类，才认场景包在该行的任何发现
            return f[2] == "P6" if kitem.startswith("P") else f[0] == norm_item(kitem)

        # 先找类别相符的发现，再退而求其次找同一行上类别不同的
        hit = [(abs(f[1] - kline), i) for i, f in enumerate(finds)
               if i not in used and abs(f[1] - kline) <= reach and compat(f)]
        if hit:
            d, i = min(hit)
            used.add(i)
            ident += 1
            located += 1
            per[fam] = (a + 1, b + 1)
            continue
        near = [(abs(f[1] - kline), i) for i, f in enumerate(finds)
                if i not in used and abs(f[1] - kline) <= reach]
        if near:
            d, i = min(near)
            located += 1
            diff.append(f"{kid}({kitem}) 第{kline}行 → 被记为 {finds[i][0].upper()}")
        else:
            missed.append(f"{kid}({kitem}) 第{kline}行「{anchor}」")
        per[fam] = (a, b + 1)
    out = [f"===== 审查评分：{out_dir} =====",
           f"答案 {len(rows) - n_trap} 条：识别 {ident}，定位到行但类别不同 {len(diff)}，未定位 {len(missed)}",
           "按类别：" + "、".join(f"{k} {a}/{b}" for k, (a, b) in per.items())]
    if n_trap:
        out.append(f"干扰项：{trap_hit}/{n_trap} 被标（越少越好）")
    for label, items in (("未定位", missed), ("类别不同", diff)):
        if items:
            out.append(f"{label}：" + "；".join(items))
    out.append(f"答案之外的发现：{len(finds) - len(used)} 条（逐条人工判读：漏登记的答案，或误报）")
    print("\n".join(out))
    return 0


# ---------- 参数解析 ----------

def main(argv):
    valued = {"--section", "--prereq", "--depth", "--out", "--genre", "--round", "--gate", "--max-lines",
              "--review-status", "--review-score"}
    plain = {"--fix", "--quiet", "--outline", "--terms", "--skim", "--with-prefix", "--review-plan"}
    opts, rest, i = {}, [], 0
    while i < len(argv):
        a = argv[i]
        if a in valued:
            # 取值紧跟在后面；后面是另一个参数时先留空，解析完后按出现顺序从位置参数里取
            opts[a] = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
            i += 2 if opts[a] is not None else 1
        elif a in plain:
            opts[a] = True
            i += 1
        elif a.startswith("--"):
            print(f"未知参数: {a}\n{__doc__}")
            return 2
        else:
            rest.append(a)
            i += 1

    for a in [k for k, v in opts.items() if v is None]:
        if not rest:
            print(f"参数 {a} 缺少取值\n{__doc__}")
            return 2
        opts[a] = rest.pop(0)

    def wordlist():
        wl = opts.get("--prereq")
        if not wl or not os.path.isfile(wl):
            print(f"找不到先决知识词表: {wl}\n用法: style_lint.py --terms --prereq <词表文件> <文件>")
            return None
        return load_wordlist(wl)

    if "--section" in opts:
        if len(rest) != 1 or not opts["--section"].isdigit():
            print("用法: style_lint.py --section <标题行号> [--with-prefix] <文件>")
            return 2
        return section(rest[0], int(opts["--section"]), bool(opts.get("--with-prefix")))
    if "--review-status" in opts:
        gate = opts.get("--gate", "review")
        if not os.path.isdir(opts["--review-status"]) or gate not in ("review", "fix"):
            print("用法: style_lint.py --review-status [--gate review|fix] <目录>")
            return 2
        return review_status(opts["--review-status"], gate)
    if "--review-score" in opts:
        if len(rest) != 1 or not os.path.isdir(opts["--review-score"]) or not os.path.isfile(rest[0]):
            print("用法: style_lint.py --review-score <目录> <答案.tsv>")
            return 2
        return review_score(opts["--review-score"], rest[0])
    if "--review-plan" in opts:
        rnd, mx = opts.get("--round", "1"), opts.get("--max-lines", "120")
        if (len(rest) != 1 or opts.get("--depth", "auto") not in DEPTHS
                or opts.get("--genre", "tech") not in GENRE_FILES
                or not (rnd.isdigit() and int(rnd) >= 1 and mx.isdigit() and int(mx) >= 20)):
            print("用法: style_lint.py --review-plan [--depth quick|standard|full|auto] "
                  "[--genre tech|tutorial|report|email|speech|tracking|survey] "
                  "[--prereq <词表>] [--out <目录>] [--round <轮次>] [--max-lines <行数>] <文件>")
            return 2
        prereq = wordlist() if "--prereq" in opts else None
        if "--prereq" in opts and prereq is None:
            return 2
        return review_plan(rest[0], opts.get("--out"), opts.get("--depth", "auto"),
                           opts.get("--genre", "tech"), prereq, int(rnd), int(mx))
    if "--terms" in opts and "--prereq" in opts:
        prereq = wordlist()
        if prereq is None or not rest:
            print("用法: style_lint.py --terms --prereq <词表文件> <文件>")
            return 2
        for p in rest:
            terms(p, prereq=prereq)
        return 0
    if {"--outline", "--terms", "--skim"} & set(opts):
        if not rest:
            print(__doc__)
            return 2
        for p in rest:
            if "--skim" in opts:
                skim(p)
            if "--outline" in opts:
                outline(p)
            if "--terms" in opts:
                terms(p)
        return 0
    if not rest:
        print(__doc__)
        return 2
    if "--fix" in opts:
        for p in rest:
            fix_file(p)
        print("自动修复统计:", FIX_STATS if FIX_STATS else "（无需修复项）")
        print("--- 修复后复检 ---")
    return max(lint(p, quiet="--quiet" in opts) for p in rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
