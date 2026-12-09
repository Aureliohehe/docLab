"""Local checks for explicit factual details in retrieved question evidence."""

import re
import unicodedata
from enum import Enum, auto

CLAUSES = re.compile(r"[,，;；。！？?]|\band\s+(?=what|which|where|when|who|how)\b|以及|并且", re.I)
SENTENCES = re.compile(r"(?<=[.!?])\s+|[。！？；;\n]+")
COUNT = (
    r"(?:\d+(?:[.,]\d+)?|[零〇一二两三四五六七八九十百千万点]+|"
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand))"
)
TIME_UNIT = r"(?:s|sec(?:ond)?s?|min(?:ute)?s?|h|hrs?|hours?|days?|weeks?|months?|years?)\b"
TIME_LENGTH = COUNT + r"\s*[- ]?\s*" + TIME_UNIT
CHINESE_TIME_UNIT = r"(?:秒|分钟|小时|天|日|周|星期|月|年)"
STORAGE_MEDIA = (
    r"\b(?:usb(?: flash)? drives?|flash drives?|memory cards?|external (?:hard )?drives?|external ssds?)\b"
    r"|(?:可移动)?闪存|U盘|移动硬盘|外(?:置|部)硬盘|存储卡"
)
STORAGE_ACTION = r"\b(?:sav\w+|stor\w+|back\s+up|backups?|cop(?:y|ies|ied))\b|保存|存放|存储|储存|备份|复制"
STORAGE_QUESTION = (
    r"(?=.*(?:\b(?:sav(?:e|ed|ing)|stor(?:e|ed|ing)|back\s+up)\b|保存|存放|备份|写入))"
    r"(?=.*(?:存储介质|储存介质|存放介质|\b(?:storage media|storage devices?)\b))"
)
MEASUREMENT_UNITS = (
    (r"\bvoltage\b|电压", r"volts?\b|v\b|mv\b|kv\b|毫伏|千伏|伏(?:特)?"),
    (r"\bpressure\b|压力|压强", r"bars?\b|psi\b|[mk]?pa\b|巴|兆帕|千帕|帕(?:斯卡)?"),
    (r"\btemperature\b|温度", r"°\s*[cf]\b|degrees?\b|celsius\b|fahrenheit\b|摄氏度|华氏度|度"),
)
MEASUREMENTS = tuple((re.compile(subject, re.I), re.compile(COUNT + r"\s*(?:" + unit + ")", re.I))
                     for subject, unit in MEASUREMENT_UNITS)
MEASUREMENT_PROMPT = re.compile(r"\b(?:what (?:is|was) the|how (?:much|high|low))\b", re.I)
MEASUREMENT_DETAIL = re.compile(r"\s*(?:$|\b(?:of|at|in|across|during|under|for|before|after)\b)", re.I)
CHINESE_MEASUREMENT_DETAIL = re.compile(r"(?:值)?(?:是|为)?(?:多少(?![钱元])|几(?:伏|巴|帕|度))")
WARRANTY = re.compile(r"\bwarrant(?:y|ies)\b|保修|质保", re.I)
RULES = (
    (
        r"\bhow (?:often|frequently)\b|多久[^，。！？]{0,14}一次|每隔多久|频率是多少",
        r"\bevery\s+(?:" + COUNT + r"\s+)?" + TIME_UNIT + r"|"
        r"\b(?:once|twice|" + COUNT + r"\s+times?)\s+(?:per|each|a|an)\s+" + TIME_UNIT + r"|"
        r"\b(?:daily|weekly|monthly|quarterly|annually|yearly)\b|"
        + TIME_LENGTH + r"\s+intervals?\b|(?:每隔?|间隔)\s*(?:" + COUNT + r"\s*(?:个)?)?" + CHINESE_TIME_UNIT,
        re.I,
    ),
    (
        r"\b(?:how long|duration)\b|多久|多长时间|期限|时长|(?:几|多少)\s*" + CHINESE_TIME_UNIT + r"(?:以)?内",
        TIME_LENGTH + r"|" + COUNT + r"\s*(?:个)?" + CHINESE_TIME_UNIT,
        re.I,
    ),
    (
        STORAGE_QUESTION,
        r"(?=.*(?:" + STORAGE_ACTION + r"))(?=.*(?:" + STORAGE_MEDIA + r"))",
        re.I,
    ),
    (
        r"(?:哪种|哪类|什么)(?:样的)?信封[^。！？]{0,12}(?:寄回|邮寄)|(?:寄回|邮寄)[^。！？]{0,12}(?:哪种|哪类|什么)信封",
        r"(?:已付邮资|预付(?:邮资)?|回邮|随附|附带|随件|贴(?:好|有)?邮票)[^，。！？]{0,6}信封",
        0,
    ),
    (
        r"用哪(?:种|一门)语言填写|填写[^，。！？]{0,14}(?:哪种|哪一门)语言",
        r"用\s*(?:英文|英语|中文|汉语|西班牙语)\s*填写",
        0,
    ),
    (
        r"哪些(?:住房|住宅|房屋)(?:财务)?(?:文件|材料|证明)",
        r"(?:住房|住宅|房屋)[^。！？]{0,60}(?:租赁协议|租约|房贷|房屋贷款|房契|房产证)",
        0,
    ),
    (
        r"证明宠物(?:归属|所有权)[^。！？]{0,12}(?:哪些|什么)|(?:哪些|什么)[^。！？]{0,12}证明宠物(?:归属|所有权)",
        r"宠物所有权文件|宠物(?:登记|领养|注册)(?:证明|文件|记录)",
        0,
    ),
    (
        r"\bwhere\b.*\b(?:ducts?|exhaust)\b.*\bdischarg\w+\b",
        r"\bdischarg\w+\s+(?:directly\s+)?(?:into|to)\s+(?:the\s+)?(?:crawlspaces?|attics?|walls?|outdoors)\b",
        re.I,
    ),
    (
        r"\b(?:on what (?:day|date)|what date)\b|\bwhen (?:was|were|did)\b.*\b(?:approve[ds]?|schedul\w+|"
        r"publish\w+|held|release\w+)\b|哪天|星期几|周几|几月几日",
        r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|yesterday|today|tomorrow)\b|"
        r"\b(?:jan(?:uary)?|feb(?:ruary)?|march|april|may|june|july|aug(?:ust)?|sep(?:tember)?|"
        r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}\b|"
        r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b|(?:星期|周)[一二三四五六日天]|"
        r"[0-9一二三四五六七八九十]{1,3}月[0-9一二三四五六七八九十]{1,3}[日号]|昨日|今天|明日",
        re.I,
    ),
    (
        r"\bwhere\b.*\b(?:measur\w+|stor\w+|kept|perform\w+|located|held)\b|哪里|哪儿|在哪|哪个实验室",
        r"\b(?:in|at|on|inside)\s+(?:the\s+)?(?:lab(?:oratory)?|bay|room|building|warehouse|shelf|facility|site)\b"
        r"|\b(?:in|at)\s+(?-i:[A-Z][a-z]+)\b"
        r"|在[^。；!?]{0,14}(?:实验室|车间|机房|仓库|货架|办公室|会议室|厂区|场地)"
        r"|(?:位于|存放于)[^。；!?]{1,14}",
        re.I,
    ),
    (
        r"\bwho\s+(?:signed|was (?:the )?signatory)\b|谁[^，。！？]{0,15}签[署字]|签[署字]人是谁",
        r"(?i:\b(?:signed by|signatory (?:is|was))\s+)[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b"
        r"|\b[A-Z][a-z]+\s+[A-Z][a-z]+\s+(?i:signed)\b"
        r"|由[\u3400-\u9fff]{2,8}签[署字]|签[署字]人(?:是|为|[:：])[\u3400-\u9fff]{2,8}",
        0,
    ),
)
DETAIL_CHECKS = tuple((re.compile(question, re.I), re.compile(answer, flags)) for question, answer, flags in RULES)


class EvidenceStatus(Enum):
    SUFFICIENT = auto()
    PARTIAL = auto()
    INSUFFICIENT = auto()


def question_detail_checks(question: str, passages: list[str]) -> list[bool]:
    """Return the results for recognizable requests within the question."""
    question = unicodedata.normalize("NFKC", question)
    sentences = [sentence for passage in passages for sentence in SENTENCES.split(unicodedata.normalize("NFKC", passage))]
    checks = []
    for clause in CLAUSES.split(question):
        detail = next((answer for prompt, answer in DETAIL_CHECKS if prompt.search(clause)), None)
        if detail is not None:
            candidates = sentences
            if WARRANTY.search(clause):
                candidates = [sentence for sentence in sentences if WARRANTY.search(sentence)]
            checks.append(any(detail.search(sentence) for sentence in candidates))
            continue
        for subject, value in MEASUREMENTS:
            measurement = subject.search(clause)
            if measurement is None:
                continue
            suffix = clause[measurement.end():]
            asks_for_value = CHINESE_MEASUREMENT_DETAIL.match(suffix) or (
                MEASUREMENT_PROMPT.search(clause[:measurement.start()]) and MEASUREMENT_DETAIL.match(suffix)
            )
            if asks_for_value:
                checks.append(any(subject.search(sentence) and value.search(sentence) for sentence in sentences))
    return checks


def assess_question_evidence(question: str, passages: list[str]) -> EvidenceStatus:
    """Check each recognizable request, leaving open-ended questions to the model."""
    checks = question_detail_checks(question, passages)
    if all(checks):
        return EvidenceStatus.SUFFICIENT
    return EvidenceStatus.PARTIAL if any(checks) else EvidenceStatus.INSUFFICIENT
