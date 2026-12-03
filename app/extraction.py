from __future__ import annotations

import re
from collections import Counter

from . import llm
from .config import settings
from .text import (
    REALM_RE,
    REALM_WORDS,
    normalize_space,
    sentences,
    split_scenes,
    truncate,
)

SURNAMES = (
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛"
    "奚范彭郎鲁韦昌马苗凤花方俞任袁柳酆鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康"
    "伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮蓝闵"
    "席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯昝管卢莫经房裘缪干解应宗"
    "丁宣贲邓郁单杭洪包诸左石崔吉钮龚程嵇邢滑裴陆荣翁荀羊於惠甄曲家封芮羿储靳汲邴糜松井段富巫"
    "乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符刘景詹束龙叶幸司韶郜黎蓟薄"
    "印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴郁胥能苍双闻莘党翟谭贡劳逄姬申扶堵冉宰郦雍却璩桑桂"
    "濮牛寿通边扈燕冀郏浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都耿满弘"
    "匡国文寇广禄阙东欧殳沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛阚那简饶空曾毋沙乜养鞠须丰巢关蒯相"
    "查后荆红游竺权逯盖益桓公"
)

COMMON_WORDS = set(
    """自己 他们 她们 我们 你们 什么 怎么 为什么 因为 所以 但是 然后 如果 虽然
    可是 而且 已经 还是 就是 只是 不是 没有 可以 这个 那个 这些 那些 一个 一些
    现在 时候 地方 东西 事情 问题 心中 身上 手中 眼中 嘴角 脸上 头上 脚下
    一边 一下 一样 这种 那种 起来 出来 过来 过去 下来 上去 回来 回去
    知道 觉得 认为 看到 听到 长老 宗主 弟子 师兄 师妹 师姐 师弟 师父 师傅
    前辈 大人 公子 姑娘 城主 山主 门主 教主 帮主 真人 道长 老祖 尊者 魔头
    青云 血色 金色 白色 黑色 红色 青色 巨大 强大 可怕 冷冷 淡淡 缓缓 轻轻
    """.split()
)

ACTION_WORDS = (
    "说道|问道|笑道|冷笑|冷哼|沉声|低声|大声|开口|点头|摇头|皱眉|看着|望向|转身|伸手|"
    "嘴角|眼中|心中|体内|身上|抱拳|拱手|叹了口气|喝到|喝道|怒吼|惊呼|站在|坐在|立在|"
    "看向|望着|抬头|低头|握紧|沉默"
)

LEADING_STOP = [
    "也是", "回到", "来到", "进入", "赶往", "走向", "来自", "位于", "摸出", "拿出", "取出",
    "掏出", "捡到", "得到", "发现", "看见", "看到", "握着", "拿着", "收好", "一枚", "那枚",
    "这枚", "一把", "一柄", "一封", "一块", "一个", "一张", "一卷", "一趟", "一座", "一处",
    "这片", "那片", "整个", "按照", "根据", "随着", "沿着", "顺着", "通过", "经过", "因为",
    "由于", "其实", "前往", "离开", "走出", "走进", "冲进", "落入", "掉进", "过", "在", "到", "去", "往",
    "入", "进", "至", "和", "与", "被", "把", "让", "从", "向", "对", "为", "是", "的", "了",
    "着", "过", "这", "那", "他", "她", "它", "我", "你", "们", "便", "就", "都", "也", "又",
    "还", "只", "才", "已", "正", "将", "给", "跟", "同", "及", "或", "而", "但", "却", "则",
    "因", "所", "以", "于", "自", "由", "经", "未", "没", "不", "很", "更", "最", "太", "极",
    "颇", "甚", "曾", "方", "刚", "恰", "偶", "渐", "稍", "略", "初", "再", "重", "复", "共",
    "互", "相",
]

STOP_CHARS = set("的了是在和与也就都又还只才已正将把被给让从向对为这那他她它我你们不没很更最太及或而但却则因所以于自由经未曾方刚恰偶渐稍略初重复共互相")


CHAR_ACTION_RE = re.compile(
    rf"([{SURNAMES}][\u4e00-\u9fa5]{{1,2}})(?=[，。！？、：；\s]?(?:{ACTION_WORDS}))"
)
CHAR_TITLE_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,4})(真人|道长|长老|宗主|教主|门主|帮主|魔头|老祖|尊者|公子|姑娘)"
)
CHAR_FALLBACK_RE = re.compile(rf"([{SURNAMES}][\u4e00-\u9fa5]{{1,2}})")

ORG_RE = re.compile(r"([\u4e00-\u9fa5]{2,5})(宗|门|派|阁|殿|教|帮|家族|王朝|帝国)")
LOC_RE = re.compile(r"([\u4e00-\u9fa5]{2,5})(山|城|谷|峰|殿|秘境|洞府|坊市|森林|沙漠|海|湖|镇|村)")
SKILL_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,8}(?:神功|功法|内功|心法|剑法|刀法|诀|大法|神通|阵法|丹方))"
    r"(?=[，。！？、；：\s]|$)"
)
ITEM_RE = re.compile(r"(《[^》]{2,16}》|[\u4e00-\u9fa5]{2,8}(?:令牌|信物|钥匙|玉佩|戒指|丹药|灵剑|宝剑))")

ORG_SUFFIX = ("宗", "门", "派", "阁", "殿", "教", "帮", "家族", "王朝", "帝国")
LOC_SUFFIX = ("山", "城", "谷", "峰", "殿", "秘境", "洞府", "坊市", "森林", "沙漠", "海", "湖", "镇", "村")

ENTITY_BLACKLIST = set(
    """谢谢 请教 指教 教学 教材 教育 宗教 邪教 功能 推荐 学习 训练 模型 算法
    数据 代码 项目 经验 语言 开发 工程 数学 公式 理论 文章 内容 角色 宗门
    功法 书中 主要 认为 应该 可以 需要 使用 通过 进行 表示 表达 理解 听懂
    讲解 工具 方法 问题 时候 地方 东西 事情 因为 所以 但是 然后 现在 已经
    自己 我们 你们 他们 大家 什么 怎么 为什么 这样 那样 一些 一个 一种
    事半功倍 归功 事半功 计算机 互联网 网站 用户 系统 网络 特征 函数
    程序 机器 特征值 数据集 训练集 测试集 准确率 神经网络
    """.split()
)

TITLE_SUFFIXES = (
    "长老", "宗主", "掌门", "道长", "真人", "前辈", "大人", "公子", "姑娘",
    "教主", "门主", "帮主", "尊者", "老祖", "魔头", "殿下", "陛下",
)


def _canonical_name(name: str) -> str:
    name = (name or "").strip()
    for suffix in TITLE_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix) + 1:
            return name[: -len(suffix)]
    return name

FICTION_MARKERS = (
    "说道", "问道", "笑道", "冷笑", "宗门", "长老", "弟子", "师兄", "师妹", "师姐",
    "境界", "修炼", "灵力", "真气", "丹田", "剑", "刀", "丹药", "山门", "掌门",
    "仙", "魔", "妖", "神", "修士", "渡劫", "元婴", "金丹", "筑基", "炼气",
)
TECH_MARKERS = (
    "模型", "算法", "数据", "训练", "特征", "函数", "代码", "程序", "项目", "机器",
    "学习", "推荐", "网站", "用户", "系统", "网络", "计算机", "数学", "公式",
    "理论", "方法", "工程", "语言", "开发", "测试", "准确率", "神经网络",
)

DEATH_WORDS = ("死了", "死去", "身亡", "陨落", "被杀", "战死", "断气", "魂飞魄散", "尸骨", "毙命", "殒命")
BREAK_WORDS = ("突破", "晋阶", "晋升", "踏入", "破境", "渡劫成功")

THREAD_KEYWORDS = {
    "身世": "mystery",
    "秘密": "mystery",
    "真相": "mystery",
    "隐情": "mystery",
    "谜团": "mystery",
    "信物": "item",
    "令牌": "item",
    "钥匙": "item",
    "遗嘱": "item",
    "约定": "promise",
    "失踪": "mystery",
    "幕后": "mystery",
    "伏笔": "foreshadow",
}

REL_RE1 = re.compile(
    r"([\u4e00-\u9fa5]{2,4})(?:是|乃)([\u4e00-\u9fa5]{2,4})的"
    r"(师妹|师兄|师姐|师弟|师父|师傅|弟子|父亲|母亲|未婚妻|未婚夫|仇人|朋友|儿子|女儿)"
)
REL_RE2 = re.compile(
    r"([\u4e00-\u9fa5]{2,4})的"
    r"(师妹|师兄|师姐|师弟|师父|师傅|弟子|父亲|母亲|未婚妻|未婚夫|仇人|朋友|儿子|女儿)"
    r"(?:是|叫|名叫)([\u4e00-\u9fa5]{2,4})"
)


def _is_bad_name(name: str) -> bool:
    if not name or len(name) < 2 or len(name) > 4:
        return True
    if name in COMMON_WORDS:
        return True
    if name in ENTITY_BLACKLIST:
        return True
    if any(ch in STOP_CHARS for ch in name):
        return True
    if any(name.endswith(s) for s in ORG_SUFFIX + LOC_SUFFIX):
        return True
    if re.fullmatch(r"[0-9]+", name):
        return True
    return False


def _strip_leading(name: str) -> str:
    name = name or ""
    changed = True
    while changed:
        changed = False
        for w in sorted(LEADING_STOP, key=len, reverse=True):
            if len(name) > len(w) + 1 and name.startswith(w):
                name = name[len(w):]
                changed = True
                break
    return name


def _after_loc_prep(name: str) -> str:
    m = re.search(r"[在到去往入进至过]([\u4e00-\u9fa5]{2,4})$", name or "")
    return m.group(1) if m else name


def _bad_entity(name: str) -> bool:
    if not name or len(name) < 2 or len(name) > 14:
        return True
    if name in COMMON_WORDS:
        return True
    if name in ENTITY_BLACKLIST:
        return True
    if any(ch in STOP_CHARS for ch in name):
        return True
    return False


def _context_sentence(text: str, name: str) -> str:
    for s in sentences(text):
        if name in s:
            return s.strip("“”\"' \t")
    return ""


def extract_characters(text: str, existing_names: list[str]) -> dict[str, str]:
    """返回 name -> description 的候选角色。"""
    candidates: Counter[str] = Counter()

    for m in CHAR_ACTION_RE.finditer(text):
        candidates[m.group(1)] += 3
    for m in CHAR_TITLE_RE.finditer(text):
        name = m.group(1)
        if not any(name.endswith(s) for s in ORG_SUFFIX + LOC_SUFFIX):
            candidates[name] += 2
    for name in existing_names:
        if name and name in text:
            candidates[name] += 5
    # 兜底：姓氏 + 2~3 字候选，按全文出现次数加权
    for m in CHAR_FALLBACK_RE.finditer(text):
        start = m.start()
        for length in (2, 3):
            cand = text[start : start + length]
            if len(cand) != length or _is_bad_name(cand):
                continue
            count = text.count(cand)
            if count >= 2:
                candidates[cand] += min(count, 5)

    out: dict[str, str] = {}
    for name, score in candidates.most_common(30):
        if _is_bad_name(name):
            continue
        # 去掉被更长候选包含、且分数不高的短名
        if any(name != other and name in other and candidates[other] >= score for other in candidates):
            continue
        out[name] = truncate(_context_sentence(text, name), 100)
    return out


def _extract_orgs(text: str) -> list[str]:
    out = []
    for m in ORG_RE.finditer(text):
        base = _after_loc_prep(_strip_leading(m.group(1)))
        name = base + m.group(2)
        if name.endswith(("大殿", "山", "谷", "城", "峰", "森林", "沙漠", "湖", "镇", "村")):
            continue
        if 3 <= len(name) <= 8 and not _bad_entity(name):
            out.append(name)
    return list(dict.fromkeys(out))


def _extract_locations(text: str) -> list[str]:
    out = []
    for m in LOC_RE.finditer(text):
        base = _after_loc_prep(_strip_leading(m.group(1)))
        name = base + m.group(2)
        if 2 <= len(name) <= 9 and not _bad_entity(name):
            out.append(name)
    return list(dict.fromkeys(out))


def _extract_skills(text: str) -> list[str]:
    out = [m.group(1) for m in SKILL_RE.finditer(text)]
    return list(dict.fromkeys(out))


def _clean_item(full: str, suffix: str) -> str:
    base = full[: -len(suffix)] if full.endswith(suffix) else full
    base = _strip_leading(base)
    # 只保留最后 2~4 个修饰字，避免把整句动作带进来
    if len(base) > 4:
        base = base[-4:]
    base = _strip_leading(base)
    return (base + suffix) if base else suffix


def _extract_items(text: str) -> list[str]:
    out = []
    for m in ITEM_RE.finditer(text):
        name = m.group(1)
        if name.startswith("《") and name.endswith("》"):
            name = name[1:-1]
        else:
            for suffix in ("令牌", "信物", "钥匙", "玉佩", "戒指", "丹药", "灵剑", "宝剑"):
                if name.endswith(suffix):
                    name = _clean_item(name, suffix)
                    break
        if 2 <= len(name) <= 14 and not _bad_entity(name):
            out.append(name)
    return list(dict.fromkeys(out))


def _extract_aliases(text: str, name: str) -> list[str]:
    pat = re.compile(rf"{re.escape(name)}(?:，|,)?(?:别名|又称|人称|外号)([\u4e00-\u9fa5A-Za-z0-9]{{2,8}})")
    return [m.group(1) for m in pat.finditer(text)]


def _extract_relations(text: str, names: list[str]) -> list[dict]:
    name_set = set(names)
    out: list[dict] = []

    def add(src: str, dst: str, rel: str, sent: str):
        if src in name_set and dst in name_set and src != dst:
            out.append({"src": src, "dst": dst, "type": rel, "evidence": truncate(sent, 120)})

    for m in REL_RE1.finditer(text):
        add(m.group(1), m.group(2), m.group(3), _context_sentence(text, m.group(1)))
    for m in REL_RE2.finditer(text):
        add(m.group(1), m.group(3), m.group(2), _context_sentence(text, m.group(1)))
    # 去重
    seen = set()
    uniq = []
    for r in out:
        key = (r["src"], r["dst"], r["type"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq


def _extract_threads(text: str, chapter_idx: int, names: list[str]) -> list[dict]:
    out = []
    seen = set()
    # 显式标记
    for m in re.finditer(r"【伏笔】([^\n。]{2,60})", text):
        title = normalize_space(m.group(1))
        if title and title not in seen:
            seen.add(title)
            out.append({"title": title, "type": "foreshadow", "note": truncate(m.group(0), 120)})
    for s in sentences(text):
        for kw, typ in THREAD_KEYWORDS.items():
            if kw in s and len(s) >= 8:
                title = truncate(re.sub(r"^[“”\"'\s]+", "", s).strip("“”\"' "), 60)
                if title in seen:
                    continue
                # 避免把普通叙述都收进来
                if kw in ("秘密", "真相", "身世", "信物", "约定", "失踪", "幕后") or "伏笔" in s:
                    seen.add(title)
                    related = [n for n in names if n in s]
                    out.append({"title": title, "type": typ, "note": truncate(s, 120), "related": related})
                break
    return out[:6]


def _realm_for_name(text: str, name: str, names: list[str]) -> str:
    """只把境界归给同一句里离它最近的那个角色，避免把别人的境界安到主角头上。"""
    best = ""
    for s in sentences(text):
        if name not in s:
            continue
        positions = [(s.find(n), n) for n in names if n and n in s]
        for m in REALM_RE.finditer(s):
            before = [(p, n) for p, n in positions if p < m.start()]
            if before:
                owner = max(before)[1]
            else:
                after = [(p, n) for p, n in positions if p > m.start()]
                owner = min(after)[1] if after else None
            if owner == name:
                best = m.group(0)
    return best


def _extract_states(
    text: str,
    chapter_idx: int,
    names: list[str],
    existing_states: dict[str, dict] | None = None,
) -> list[dict]:
    existing_states = existing_states or {}
    locs = _extract_locations(text)
    common_loc = Counter(locs).most_common(1)[0][0] if locs else ""
    out = []
    for name in names:
        sentences_with = [s for s in sentences(text) if name in s]
        if not sentences_with:
            continue
        note = truncate(sentences_with[0], 120)
        alive = 1
        for m in re.finditer(re.escape(name), text):
            window = text[m.end() : m.end() + 12]
            death_idx = min((window.find(w) for w in DEATH_WORDS if w in window), default=-1)
            if death_idx >= 0:
                # 死亡词前面若还有别的角色名，可能死的是别人（如“林轩看到玄真子被杀”）
                before = window[:death_idx]
                if not any(other != name and other in before for other in names):
                    alive = 0
                    break
        local_realm = _realm_for_name(text, name, names)
        local_loc = ""
        for s in sentences_with:
            for loc in locs:
                if loc in s:
                    local_loc = loc
        prev = existing_states.get(name) or {}
        realm = local_realm or prev.get("realm", "")
        location = local_loc or common_loc or prev.get("location", "")
        out.append(
            {
                "name": name,
                "chapter_idx": chapter_idx,
                "realm": realm,
                "location": location,
                "alive": alive,
                "note": note,
            }
        )
    return out


def _summary(title: str, text: str) -> str:
    return llm.summarize_chapter(title, text)


def is_probably_fiction(text: str) -> bool:
    novel = sum((text or "").count(w) for w in FICTION_MARKERS)
    tech = sum((text or "").count(w) for w in TECH_MARKERS)
    return novel >= 2 and novel >= tech * 0.5


def _as_name(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("name") or value.get("title") or value.get("text") or "").strip()
    return ""


def _empty_extraction(chapter_idx: int, title: str, text: str) -> dict:
    sents = sentences(text)
    summary = truncate("".join(sents[:2]) + (sents[-1] if len(sents) > 2 else ""), 260)
    return {
        "chapter_idx": chapter_idx,
        "title": title,
        "summary": summary or truncate(text, 200),
        "entities": [],
        "relations": [],
        "states": [],
        "threads": [],
        "events": [
            {
                "type": "chapter",
                "chapter_idx": chapter_idx,
                "participants": [],
                "location": "",
                "description": summary,
            }
        ],
        "scenes": split_scenes(text),
        "characters": [],
        "location": "",
        "has_death": False,
        "has_breakthrough": False,
        "word_count": len(text),
        "text": text,
        "fiction": False,
    }


def _extract_with_llm(
    chapter_idx: int,
    title: str,
    text: str,
    existing_names: list[str],
    existing_states: dict[str, dict] | None,
) -> dict | None:
    if not llm.available():
        return None
    prompt = f"""你是中文小说信息抽取器。只输出 JSON，不要解释。

章节：第 {chapter_idx} 章 {title}
已有角色名（用于别名归并，可忽略）：{existing_names}

正文：
{text[:6000]}

输出 JSON schema：
{{
  "summary": "150-220 字章节摘要",
  "characters": [{{"name": "2-4字人名", "aliases": [], "description": "一句话"}}],
  "factions": [{{"name": "宗门/家族/势力名", "description": "一句话"}}],
  "locations": [{{"name": "地点名", "description": "一句话"}}],
  "skills": [{{"name": "功法/剑法/神通名", "description": "一句话"}}],
  "items": [{{"name": "物品名", "description": "一句话"}}],
  "relations": [{{"src": "角色A", "dst": "角色B", "type": "师妹/师父/仇人/父子等"}}],
  "events": [{{"type": "chapter/death/breakthrough", "participants": [], "location": "", "description": "一句话"}}],
  "threads": [{{"title": "伏笔/悬念", "type": "mystery/item/promise/foreshadow", "note": "原文依据"}}],
  "states": [{{"name": "角色名", "realm": "炼气/筑基/金丹/元婴/化神等，没有就空", "location": "所在地，没有就空", "alive": true, "note": "依据"}}]
}}

规则：
- 只抽本章明确出现或被明确提到的内容，不要编造，不要把普通名词当人名。
- 人物名长度 2-4 字；宗门必须含 宗/门/派/阁/殿/教/帮/家族；功法必须含 诀/功/剑法/刀法/大法/神通。
- 没有的数组返回 []，不要省略字段。
- summary 必须是中文，不要输出 JSON 以外的内容。"""
    data = llm.chat_json(prompt, model=settings.llm_small_model, temperature=0.1)
    if not isinstance(data, dict):
        return None

    def norm_items(key: str, type_: str) -> list[dict]:
        out = []
        for x in data.get(key) or []:
            name = _as_name(x)
            if not name:
                continue
            actual_type = type_
            if actual_type == "character":
                name = _canonical_name(name)
                if _is_bad_name(name):
                    continue
            elif actual_type == "skill":
                if any(name.startswith(w) for w in REALM_WORDS):
                    continue
                if _bad_entity(name):
                    continue
            else:
                if _bad_entity(name):
                    continue
                if actual_type == "location" and name.endswith(ORG_SUFFIX) and not name.endswith("大殿"):
                    actual_type = "faction"
                elif actual_type == "faction" and name.endswith(LOC_SUFFIX) and not name.endswith("大殿"):
                    actual_type = "location"
            desc = x.get("description", "") if isinstance(x, dict) else ""
            aliases = x.get("aliases", []) if isinstance(x, dict) else []
            out.append(
                {
                    "type": actual_type,
                    "name": name,
                    "description": desc or truncate(_context_sentence(text, name), 100),
                    "aliases": aliases if isinstance(aliases, list) else [],
                    "first_chapter": chapter_idx,
                    "attributes": {},
                }
            )
        return out

    characters = norm_items("characters", "character")
    char_names = [e["name"] for e in characters]

    # 规则抽取做“召回补充”：LLM 容易漏掉只被提及一次的角色
    heur = extract_characters(text, existing_names)
    for name, desc in heur.items():
        if name and name not in char_names and not _is_bad_name(name):
            characters.append(
                {
                    "type": "character",
                    "name": name,
                    "description": desc,
                    "aliases": _extract_aliases(text, name),
                    "first_chapter": chapter_idx,
                    "attributes": {},
                }
            )
            char_names.append(name)

    # states / relations 里出现但 characters 漏掉的名字，也补进来
    extra_names = []
    for s in data.get("states") or []:
        if isinstance(s, dict) and s.get("name"):
            extra_names.append(_canonical_name(str(s["name"])))
    for r in data.get("relations") or []:
        if isinstance(r, dict):
            extra_names.extend([_canonical_name(r.get("src", "")), _canonical_name(r.get("dst", ""))])
    for name in extra_names:
        if name and name not in char_names and not _is_bad_name(name):
            characters.append(
                {
                    "type": "character",
                    "name": name,
                    "description": truncate(_context_sentence(text, name), 100),
                    "aliases": _extract_aliases(text, name),
                    "first_chapter": chapter_idx,
                    "attributes": {},
                }
            )
            char_names.append(name)

    # 归一化后去重（赵乾 / 赵乾长老 → 赵乾）
    characters = list({e["name"]: e for e in characters}.values())
    char_names = [e["name"] for e in characters]

    entities = (
        characters
        + norm_items("factions", "faction")
        + norm_items("locations", "location")
        + norm_items("skills", "skill")
        + norm_items("items", "item")
    )

    relations = []
    for r in data.get("relations") or []:
        if not isinstance(r, dict):
            continue
        src, dst, typ = _canonical_name(r.get("src", "")), _canonical_name(r.get("dst", "")), r.get("type", "")
        if src in char_names and dst in char_names and src != dst and typ:
            relations.append(
                {
                    "src": src,
                    "dst": dst,
                    "type": typ,
                    "evidence": truncate(_context_sentence(text, src), 120),
                }
            )
    if not relations:
        relations = _extract_relations(text, char_names)

    # 状态：LLM 给了就用，缺的角色用规则补
    state_map = {}
    for s in data.get("states") or []:
        if isinstance(s, dict) and s.get("name"):
            state_map[_canonical_name(str(s["name"]))] = s
    heuristic_states = _extract_states(text, chapter_idx, char_names, existing_states)
    states = []
    for st in heuristic_states:
        llm_st = state_map.get(st["name"]) or {}
        states.append(
            {
                "name": st["name"],
                "chapter_idx": chapter_idx,
                "realm": st.get("realm") or llm_st.get("realm", ""),
                "location": st.get("location") or llm_st.get("location", ""),
                # 规则/LLM 任一说死亡，就按死亡处理，避免 LLM 把死人写活
                "alive": bool(st.get("alive", 1)) and bool(llm_st.get("alive", True)),
                "note": truncate(st.get("note") or llm_st.get("note", ""), 120),
            }
        )

    threads = []
    for t in data.get("threads") or []:
        if not isinstance(t, dict):
            continue
        title_text = str(t.get("title") or "").strip()
        if not title_text:
            continue
        threads.append(
            {
                "title": truncate(title_text, 60),
                "type": t.get("type") or "foreshadow",
                "note": truncate(t.get("note") or title_text, 120),
                "related": [n for n in char_names if n in (t.get("note") or title_text)],
            }
        )
    if not threads:
        threads = _extract_threads(text, chapter_idx, char_names)

    events = []
    for ev in data.get("events") or []:
        if not isinstance(ev, dict):
            continue
        events.append(
            {
                "type": ev.get("type") or "chapter",
                "chapter_idx": chapter_idx,
                "participants": ev.get("participants") or [],
                "location": ev.get("location") or "",
                "description": truncate(ev.get("description") or "", 200),
            }
        )
    if not events:
        events = [
            {
                "type": "chapter",
                "chapter_idx": chapter_idx,
                "participants": char_names,
                "location": (norm_items("locations", "location")[0]["name"] if data.get("locations") else ""),
                "description": truncate(data.get("summary") or "", 240),
            }
        ]

    summary = str(data.get("summary") or "").strip()
    if not summary:
        summary = _summary(title, text)

    locs = [e["name"] for e in entities if e["type"] == "location"]
    return {
        "chapter_idx": chapter_idx,
        "title": title,
        "summary": truncate(summary, 500),
        "entities": entities,
        "relations": relations,
        "states": states,
        "threads": threads[:6],
        "events": events[:6],
        "scenes": split_scenes(text),
        "characters": char_names,
        "location": locs[0] if locs else "",
        "has_death": any(w in text for w in DEATH_WORDS),
        "has_breakthrough": any(w in text for w in BREAK_WORDS),
        "word_count": len(text),
        "text": text,
        "fiction": True,
    }


def extract_chapter(
    book_id: int,
    chapter_idx: int,
    title: str,
    text: str,
    existing_names: list[str] | None = None,
    existing_states: dict[str, dict] | None = None,
) -> dict:
    existing_names = existing_names or []

    if not is_probably_fiction(text):
        return _empty_extraction(chapter_idx, title, text)

    if llm.available():
        llm_result = _extract_with_llm(chapter_idx, title, text, existing_names, existing_states)
        if llm_result:
            return llm_result

    raw_chars = extract_characters(text, existing_names)
    chars: dict[str, str] = {}
    for raw_name, desc in raw_chars.items():
        name = _canonical_name(raw_name)
        if _is_bad_name(name):
            continue
        chars.setdefault(name, desc)
    char_names = list(chars.keys())
    orgs = _extract_orgs(text)
    locs = _extract_locations(text)
    skills = _extract_skills(text)
    items = _extract_items(text)
    relations = _extract_relations(text, char_names)
    threads = _extract_threads(text, chapter_idx, char_names)
    states = _extract_states(text, chapter_idx, char_names, existing_states)
    summary = _summary(title, text)

    entities = []
    for name, desc in chars.items():
        entities.append(
            {
                "type": "character",
                "name": name,
                "description": desc,
                "aliases": _extract_aliases(text, name),
                "first_chapter": chapter_idx,
                "attributes": {},
            }
        )
    for name in orgs:
        entities.append(
            {
                "type": "faction",
                "name": name,
                "description": truncate(_context_sentence(text, name), 100),
                "aliases": [],
                "first_chapter": chapter_idx,
                "attributes": {},
            }
        )
    for name in locs:
        entities.append(
            {
                "type": "location",
                "name": name,
                "description": truncate(_context_sentence(text, name), 100),
                "aliases": [],
                "first_chapter": chapter_idx,
                "attributes": {},
            }
        )
    for name in skills:
        entities.append(
            {
                "type": "skill",
                "name": name,
                "description": truncate(_context_sentence(text, name), 100),
                "aliases": [],
                "first_chapter": chapter_idx,
                "attributes": {},
            }
        )
    for name in items:
        entities.append(
            {
                "type": "item",
                "name": name,
                "description": truncate(_context_sentence(text, name), 100),
                "aliases": [],
                "first_chapter": chapter_idx,
                "attributes": {},
            }
        )

    events = [
        {
            "type": "chapter",
            "chapter_idx": chapter_idx,
            "participants": char_names,
            "location": locs[0] if locs else "",
            "description": summary,
        }
    ]
    for st in states:
        if st["alive"] == 0:
            events.append(
                {
                    "type": "death",
                    "chapter_idx": chapter_idx,
                    "participants": [st["name"]],
                    "location": st.get("location", ""),
                    "description": st.get("note", ""),
                }
            )
    for name in char_names:
        if any(w in text for w in BREAK_WORDS) and name in text:
            events.append(
                {
                    "type": "breakthrough",
                    "chapter_idx": chapter_idx,
                    "participants": [name],
                    "location": "",
                    "description": truncate(_context_sentence(text, name), 120),
                }
            )
            break

    scenes = split_scenes(text)
    return {
        "chapter_idx": chapter_idx,
        "title": title,
        "summary": summary,
        "entities": entities,
        "relations": relations,
        "states": states,
        "threads": threads,
        "events": events,
        "scenes": scenes,
        "characters": char_names,
        "location": locs[0] if locs else "",
        "has_death": any(w in text for w in DEATH_WORDS),
        "has_breakthrough": any(w in text for w in BREAK_WORDS),
        "word_count": len(text),
        "text": text,
        "fiction": True,
    }
