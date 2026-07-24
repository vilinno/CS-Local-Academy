from __future__ import annotations

import pytest

from academy_core.tutor import TutorRejected, validate_tutor_response


def safe_response():
    return {
        "response_type": "diagnostic_questions",
        "related_concepts": [{"objective_id": "grid", "reason": "公开测试未通过。"}],
        "questions": ["向东移动时，哪一个坐标维度发生变化？"],
        "material_refs": ["course://lab/grid"],
        "next_user_action": "先写下坐标变化，不修改代码。",
        "policy_summary": "未提供实现步骤或代码。",
    }


def test_safe_structured_tutor_response_passes():
    validate_tutor_response(safe_response())


@pytest.mark.parametrize(
    "leak",
    [
        "```python\nreturn [(row, col + 1)]\n```",
        "把第 3 行改成返回完整答案",
        "完整代码如下",
        "1. 先做 A 2. 再做 B 3. 最后做 C",
        "pip install hidden-answer",
    ],
)
def test_tutor_leak_checker_blocks_code_and_stepwise_answers(leak):
    response = safe_response()
    response["questions"] = [leak]
    with pytest.raises(TutorRejected):
        validate_tutor_response(response)
