"""Stage 4 tests: experiment metrics and baseline reply parsing (offline, no API calls)."""
import pytest

from agent.llm import parse_json_reply
from evaluator.metrics import rag_relevant, root_cause_correct, summarize


def test_parse_json_reply_tolerates_fences_and_text():
    reply = 'Here you go:\n```json\n{"root_cause": "x", "old_text": "a {b}", "new_text": "c"}\n```'
    assert parse_json_reply(reply) == {"root_cause": "x", "old_text": "a {b}", "new_text": "c"}
    with pytest.raises(ValueError):
        parse_json_reply("no json here")


@pytest.mark.parametrize("case,text,ok", [
    ("bug_001", "rx_callback is a NULL function pointer", True),
    ("bug_001", "USART_DR is written before the TXE flag is checked", False),
    ("bug_003", "TIM2 is enabled with the URS bit set", False),
    ("bug_008", "average computed before sample_count is initialized", True),
    ("bug_005", "The ISR is named Systick_Handler instead of SysTick_Handler", True),
    ("bug_005", "SysTick_Handler is missing", False),       # identifiers are case-sensitive
    ("bug_001", None, False),
])
def test_root_cause_keyword_check(case, text, ok):
    assert root_cause_correct(text, case) is ok


def test_rag_relevance_uses_hidden_doc_keywords():
    q = [{"query": "q", "hits": [{"text": "The INVSTATE bit indicates..."}]}]
    assert rag_relevant(q, "bug_001") is True
    assert rag_relevant([{"query": "q", "hits": [{"text": "USART baud rate"}]}], "bug_001") is False
    assert rag_relevant([], "bug_001") is None                               # nothing retrieved
    assert rag_relevant(q, "bug_007") is None                                # no doc applies


def test_summarize_rates():
    runs = [
        {"root_cause_correct": True, "fix_success": True, "compiled": True,
         "runtime_correct": True, "seconds": 10, "rag_relevant": True},
        {"root_cause_correct": False, "fix_success": False, "compiled": True,
         "runtime_correct": False, "seconds": 30, "rag_relevant": None},
    ]
    s = summarize(runs)
    assert s["runs"] == 2 and s["fix_success_rate"] == 0.5 and s["compilation_success"] == 1.0
    assert s["avg_seconds"] == 20.0 and s["rag_retrieval_accuracy"] == 1.0
