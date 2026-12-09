"""Local checks for explicit factual details in retrieved question evidence."""

import re
import unicodedata

CLAUSES = re.compile(r"[,，;；。！？?]|\band\s+(?=what|where|when|who|how)\b|以及|并且", re.I)
SENTENCES = re.compile(r"(?<=[.!?])\s+|[。！？；;\n]+")
COUNT = (
    r"(?:\d+(?:[.,]\d+)?|[零〇一二两三四五六七八九十百千万点]+|"
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand))"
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
        r"\b(?:how long|duration|how often)\b|多久|多长时间|期限|时长",
        COUNT + r"\s*[- ]?\s*(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b|"
        + COUNT + r"\s*(?:个)?(?:秒|分钟|小时|天|日|周|星期|月|年)",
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


def question_has_evidence(question: str, passages: list[str]) -> bool:
    """Check recognizable details, leaving open-ended questions to the model."""
    question = unicodedata.normalize("NFKC", question)
    sentences = [sentence for passage in passages for sentence in SENTENCES.split(unicodedata.normalize("NFKC", passage))]
    for clause in CLAUSES.split(question):
        detail = next((answer for prompt, answer in DETAIL_CHECKS if prompt.search(clause)), None)
        if detail is not None:
            candidates = sentences
            if WARRANTY.search(clause):
                candidates = [sentence for sentence in sentences if WARRANTY.search(sentence)]
            if not any(detail.search(sentence) for sentence in candidates):
                return False
            continue
        for subject, value in MEASUREMENTS:
            measurement = subject.search(clause)
            if measurement is None:
                continue
            suffix = clause[measurement.end():]
            asks_for_value = CHINESE_MEASUREMENT_DETAIL.match(suffix) or (
                MEASUREMENT_PROMPT.search(clause[:measurement.start()]) and MEASUREMENT_DETAIL.match(suffix)
            )
            if asks_for_value and not any(subject.search(sentence) and value.search(sentence) for sentence in sentences):
                return False
    return True
