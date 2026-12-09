import pytest

from doclab.question_evidence import EvidenceStatus, assess_question_evidence


@pytest.mark.parametrize(("question", "passage", "expected"), [
    ("How often should filters be inspected?", "Inspect the filters twice per year.", EvidenceStatus.SUFFICIENT),
    ("How often should filters be inspected?", "An inspection takes 20 minutes.", EvidenceStatus.INSUFFICIENT),
    ("电子副本建议保存在哪些存储介质中？", "请将电子副本备份到移动硬盘。", EvidenceStatus.SUFFICIENT),
    ("电子副本建议保存在哪些存储介质中？", "电子副本需要加密。移动硬盘已报废。", EvidenceStatus.INSUFFICIENT),
    ("哪些存储介质需要销毁？", "老旧闪存及废弃硬盘应销毁。", EvidenceStatus.SUFFICIENT),
])
def test_requested_detail_needs_matching_evidence(question, passage, expected):
    assert assess_question_evidence(question, [passage]) is expected
