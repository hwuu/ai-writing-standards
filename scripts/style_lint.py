#!/usr/bin/env python3
"""写作规范机械规则检查器（style_lint）v2.2

对 Markdown / 纯文本文件提供以下处理：

  红线检查   ERROR/WARN 级问题，影响退出码（句长、降低N倍、标点、数值、标题结构）
  读感指标   报告性输出，不影响退出码（句长节奏、段落与小节分布、新术语密度、
             防御性句式、无指标形容词、数据断言出处提示、读出声提示）
  逐节剖面   --outline：逐节列出标题、行数、句均长、新术语数、图表数、首句，标出无导语的节——
             审查时先只读骨架判断全文逻辑，再逐节下钻（分层线性审查的全文层）
  术语账本   --terms：出现两次以上的拉丁术语，标出首现行与疑似定义行，
             列出「后置定义」与「未见定义」候选（前向引用 F9 的辅助）；
             --prereq 传入先决知识词表（如 assets/prereq-k8s.txt），
             过滤读者默认认识的通用词；中文术语以加粗/引号包裹且无
             定义句式者列为候选
  速览视图   --skim：标题 + 各节首段 + 图，模拟自上而下的第一遍阅读（全文层子 agent 的输入）
  分节提取   --section：输出「标题目录 + 指定节原文」，加 --with-prefix 同时输出前文——
             交给只拿到这些文本的子 agent 审查，后文不进入其上下文（节层隔离）
  自动修复   --fix，只改不会出错的项

用法:
  检查:  python3 style_lint.py <文件...>
  修复:  python3 style_lint.py --fix <文件...>   # 自动修复安全项，修复后重新检查
  骨架:  python3 style_lint.py --outline <文件>
  术语:  python3 style_lint.py --terms [--prereq <词表>] <文件>
  速览:  python3 style_lint.py --skim <文件>
  分节:  python3 style_lint.py --section <标题行号> [--with-prefix] <文件>
  安静:  --quiet 只输出红线，不输出读感指标
退出码: 存在 ERROR 级问题时为 1，否则为 0（--fix 后以复检结果为准）；读感指标、
        --outline、--terms、--skim 不影响退出码；参数错误为 2。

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

自动修复范围（只改不会出错的项）:
  全角数字→半角 | 。。。/中文语境 ... →…… | 标题末尾点号 | 中英文之间补空格
其余问题（长句、降低N倍、千分号、一逗到底、孤立标题）只报告，需人工处理。
"""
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
    return m


def print_metrics(path, m):
    if not m:
        print(f"\n📊 {path} 读感指标：正文样本不足，跳过")
        return
    print(f"\n📊 {path} 读感指标（报告性，不影响退出码）")
    if "句数" in m:
        cv = m["句长CV"]
        if cv < 0.4:
            note = "句长过于均匀，AI 痕迹候选"
        elif cv < 0.66:
            note = "低于团队基线（定稿中位 0.73 / P25 0.66），建议对照同文体定稿"
        else:
            note = "正常"
        print(f"  句长: {m['句数']} 句, 平均 {m['平均句长']} 字, 变异系数 {cv}（{note}；只度量离散，不含顺序）")
    if "段落数" in m:
        print(f"  段落: {m['段落数']} 段, 平均 {m['平均段长']} 行, 行数标准差 {m['段长标准差']}")
    if "节数" in m:
        note = "（各节长度接近，单调候选）" if m["节长标准差"] < m["平均节长"] * 0.25 else ""
        print(f"  小节: {m['节数']} 节, 平均 {m['平均节长']} 行, 行数标准差 {m['节长标准差']}{note}")
    if "新术语密度" in m:
        spikes = f", 密度尖峰行 {', '.join(map(str, m['密度尖峰']))}" if m.get("密度尖峰") else ""
        print(f"  新术语: {m['新术语数']} 个首现（拉丁词，中文术语不计）, 每千字 {m['新术语密度']} 个{spikes}")
    if "防御性句式" in m:
        detail = ", ".join(f"{k} ×{v}" for k, v in m["防御性句式"].items())
        print(f"  防御性句式: {sum(m['防御性句式'].values())} 处（{detail}）")
    if "无指标词" in m:
        detail = ", ".join(f"{k} ×{v}" for k, v in m["无指标词"].items())
        print(f"  无指标词: {sum(m['无指标词'].values())} 处（{detail}）")
    if "断言无出处" in m:
        print(f"  数据断言无出处: {len(m['断言无出处'])} 处（第 {', '.join(map(str, m['断言无出处']))} 行）")
    if "读出声提示" in m:
        detail = ", ".join(f"{k} ×{len(v)}" for k, v in m["读出声提示"].items())
        rows = sorted({i for v in m["读出声提示"].values() for i in v})
        where = f"，第 {', '.join(map(str, rows))} 行" if len(rows) <= 8 else f"，共 {len(rows)} 行"
        print(f"  读出声提示: {sum(len(v) for v in m['读出声提示'].values())} 处（{detail}）{where}"
              "——翻译腔/电报腔固定句式候选，只覆盖小部分真实案例，完整判别靠审校 F14~F16 朗读")
    if "开发口语" in m:
        detail = ", ".join(f"{k} ×{len(v)}" for k, v in m["开发口语"].items())
        rows = sorted({i for v in m["开发口语"].values() for i in v})
        where = f"，第 {', '.join(map(str, rows))} 行" if len(rows) <= 8 else f"，共 {len(rows)} 行"
        print(f"  开发口语: {sum(len(v) for v in m['开发口语'].values())} 处（{detail}）{where}"
              "——压缩语候选，是否算黑话取决于读者群，人工判读")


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

def lint(path, quiet=False):
    global ISSUES
    ISSUES = []
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.readlines()
    except (OSError, UnicodeDecodeError) as e:
        print(f"无法读取 {path}: {e}")
        return 1
    body = strip_frontmatter(raw)
    lines = strip_code(body, start=len(raw) - len(body) + 1)
    check_headings(lines)
    check_sentences(lines)
    check_patterns(lines)

    errors = [x for x in ISSUES if x[0] == "ERROR"]
    warns = [x for x in ISSUES if x[0] == "WARN"]
    print(f"\n===== {path} =====")
    if not ISSUES:
        print("✅ 未发现机械规则问题")
    shown = 0
    for level, rule, no, excerpt, advice in ISSUES:
        if level == "WARN" and rule == "中英文间缺空格":
            shown += 1
            if shown > 5:
                continue
        print(f"[{level}] 第{no}行 {rule}: {excerpt}  → {advice}")
    if shown > 5:
        print(f"[WARN] 中英文间缺空格: 其余 {shown - 5} 处从略")
    print(f"--- 共 {len(errors)} 个错误, {len(warns)} 个警告 ---")
    if not quiet:
        print_metrics(path, compute_metrics(lines))
    return 1 if errors else 0


# ---------- 逐节剖面、术语账本、速览与分节提取（审查辅助） ----------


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


def outline(path):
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
    print(f"\n📑 {path} 逐节剖面（按顺序看各节的长度、密度、图表变化；先判全文逻辑，再逐节下钻）")
    print("  行号 | 标题 | 行数 · 句均长 · 新术语 · 图表 | 首句")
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
        print(f"  {sec['line']:>4} | {indent}{sec['title'][:30]} | "
              f"{len(sec['text'])} · {avg} · {len(new)} · {sec['blocks']} | {first}")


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


def terms(path, prereq=None):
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
    print(f"\n📒 {path} 术语账本（出现两次以上；定义识别为启发式，逐条人工确认）")
    if prereq is not None:
        print(f"  先决知识词表已过滤 {skipped} 处（k8s 等通用词，读者默认认识）")
    print(f"  拉丁术语 {len(core)} 个：首现即定义 {len(core) - len(late) - len(none)}、"
          f"后置定义 {len(late)}、未见定义 {len(none)}")
    for k in late:
        print(f"  [后置定义] {shown[k]}：第 {first[k]} 行首现，第 {defined[k]} 行才定义（出现 {count[k]} 次）")
    for k in none[:30]:
        print(f"  [未见定义] {shown[k]}：第 {first[k]} 行首现（出现 {count[k]} 次）")
    if len(none) > 30:
        print(f"  [未见定义] 其余 {len(none) - 30} 个从略")
    cands = cn_candidates(lines, prereq=prereq)
    cn_undef = {w: v for w, v in cands.items()
                if not any(term_defined(w, strip_inline(ln)) for _, ln in lines if not ln.lstrip().startswith("#"))}
    if cn_undef:
        try:
            import jieba  # noqa: F401
            chan = "统计 TF-IDF 为主，加粗/引号标记为辅"
        except ImportError:
            chan = "仅加粗/引号标记通道（pip install jieba 可启用统计通道）"
        print(f"  中文候选（{chan}；出现两次以上、未见定义句式）{len(cn_undef)} 个：")
        for w, (fi, n, src) in sorted(cn_undef.items(), key=lambda x: -x[1][1])[:20]:
            print(f"  [中文候选] {w}：第 {fi} 行首现（出现 {n} 次，{src}通道）")
    if none or cn_undef:
        print("  注：候选清单供逐节审查时核对；文档声明了读者与先决知识，才能确定哪些必须定义。")


def section(path, at, with_prefix=False):
    """输出「标题目录 + [前文] + 指定节原文」，供隔离审查的子 agent 使用。"""
    body, start = read_body(path)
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
    print("== 标题目录（读者可见的侧边目录） ==")
    for h_line, h_level, h_title in heads:
        print(f"{'  ' * (h_level - 1)}- {h_title}")
    if with_prefix and line > start:
        print(f"\n== 前文（读者已经读完的部分） ==")
        print("".join(body[:line - start]), end="")
    print(f"\n== 本节原文：{title} ==")
    print("".join(body[line - start:end - start]), end="")
    return 0


def skim(path):
    """速览视图：每个标题 + 其后首段 + mermaid 图，模拟自上而下的第一遍阅读。"""
    body, _ = read_body(path)
    print(f"# 速览视图（标题 + 各节首段 + 图）\n")
    in_code, lang, buf = False, "", []
    taken, para = True, []

    def flush():
        nonlocal para
        if para:
            print("\n".join(para) + "\n")
            para = []

    for ln in body:
        st = ln.strip()
        if st.startswith("```"):
            if not in_code:
                if para:
                    flush()
                    taken = True
                in_code, lang, buf = True, st[3:].strip().lower(), []
            else:
                if lang == "mermaid":
                    print("```mermaid\n" + "\n".join(buf) + "\n```\n")
                in_code = False
            continue
        if in_code:
            buf.append(ln.rstrip("\n"))
            continue
        t = re.match(r"^<title>(.*)</title>$", st)
        if t:
            print(f"文档标题：{t.group(1).strip()}\n")
            continue
        if re.match(r"^#{1,6}\s", st):
            flush()
            print(st + "\n")
            taken = False
            continue
        if taken or st.startswith("|"):
            continue
        if not st:
            if para:
                flush()
                taken = True
            continue
        para.append(st)
    flush()


if __name__ == "__main__":
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--")}
    rest = [a for a in args if not a.startswith("--")]
    known = {"--fix", "--quiet", "--outline", "--terms", "--prereq", "--section", "--with-prefix", "--skim"}
    unknown = flags - known
    if unknown or not rest:
        if unknown:
            print(f"未知参数: {' '.join(sorted(unknown))}")
        print(__doc__)
        sys.exit(2)
    if "--section" in flags:
        if len(rest) != 2 or not rest[0].isdigit():
            print("用法: style_lint.py --section <标题行号> [--with-prefix] <文件>")
            sys.exit(2)
        sys.exit(section(rest[1], int(rest[0]), "--with-prefix" in flags))
    if "--terms" in flags and "--prereq" in flags:
        idx = args.index("--prereq")
        wl = args[idx + 1] if idx + 1 < len(args) else None
        if not wl or wl.startswith("--"):
            print("用法: style_lint.py --terms --prereq <词表文件> <文件>")
            sys.exit(2)
        targets = [a for a in rest if a != wl]
        if not targets:
            print("用法: style_lint.py --terms --prereq <词表文件> <文件>")
            sys.exit(2)
        prereq = load_wordlist(wl)
        for p in targets:
            terms(p, prereq=prereq)
        sys.exit(0)
    if flags & {"--outline", "--terms", "--skim"}:
        for p in rest:
            if "--skim" in flags:
                skim(p)
            if "--outline" in flags:
                outline(p)
            if "--terms" in flags:
                terms(p)
        sys.exit(0)
    if "--fix" in flags:
        for p in rest:
            fix_file(p)
        print("自动修复统计:", FIX_STATS if FIX_STATS else "（无需修复项）")
        print("--- 修复后复检 ---")
    sys.exit(max(lint(p, quiet="--quiet" in flags) for p in rest))
