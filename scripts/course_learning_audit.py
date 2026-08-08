"""课程包真实学习证据链审计。

这个审计不是内容质量的自动评分器，也不替代项目所有者的真实试学。
它只检查课程包是否具备可执行的学习证据结构，防止把静态页面、点击按钮
或没有确定性验证的占位内容伪装成一个可学习单元。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
from typing import Any

import yaml


# 与教学核心的 CourseRef 约束保持一致，避免审计放过随后无法导入的引用。
COURSE_REF_PATTERN = re.compile(r"^course://([a-z-]+)/([a-z][a-z0-9-]{1,63})$")
ENTITY_COLLECTIONS = {
    "objectives": "objective",
    "units": "unit",
    "lessons": "lesson",
    "resources": "resource",
    "assessment_groups": "assessment-group",
    "assessment_items": "assessment-item",
    "labs": "lab",
    "environments": "environment",
    "rubrics": "rubric",
    "tutor_policies": "tutor-policy",
    "visualizations": "visualization",
}
REQUIRED_STAGE_ORDER = ("retrieval", "instruction", "practice", "reflection")


def _ref_id(value: Any, expected_type: str) -> str | None:
    if not isinstance(value, str):
        return None
    match = COURSE_REF_PATTERN.fullmatch(value)
    if not match or match.group(1) != expected_type:
        return None
    return match.group(2)


def _title(value: Any, fallback: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, Mapping):
        for key in ("zh-CN", "en"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return fallback


def _load_documents(files: Mapping[str, bytes]) -> tuple[list[tuple[str, dict[str, Any]]], list[str]]:
    documents: list[tuple[str, dict[str, Any]]] = []
    errors: list[str] = []
    for path, content in sorted(files.items()):
        if not path.endswith((".yaml", ".yml")):
            continue
        try:
            value = yaml.safe_load(content.decode("utf-8"))
        except (UnicodeDecodeError, yaml.YAMLError):
            errors.append(f"yaml_unreadable:{path}")
            continue
        if not isinstance(value, dict):
            errors.append(f"yaml_not_object:{path}")
            continue
        documents.append((path, value))
    return documents, errors


def _index_entities(
    documents: Sequence[tuple[str, dict[str, Any]]],
) -> tuple[dict[tuple[str, str], dict[str, Any]], list[str]]:
    entities: dict[tuple[str, str], dict[str, Any]] = {}
    errors: list[str] = []
    for path, document in documents:
        for collection_name, entity_type in ENTITY_COLLECTIONS.items():
            collection = document.get(collection_name, [])
            if collection == []:
                continue
            if not isinstance(collection, list):
                errors.append(f"collection_not_list:{path}:{collection_name}")
                continue
            for item in collection:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    errors.append(f"entity_id_missing:{path}:{collection_name}")
                    continue
                entity_id = item["id"]
                key = (entity_type, entity_id)
                if key in entities:
                    errors.append(f"duplicate_entity:{entity_type}:{entity_id}")
                    continue
                entities[key] = item
    return entities, errors


def _resolve(
    entities: Mapping[tuple[str, str], dict[str, Any]],
    value: Any,
    expected_type: str,
) -> tuple[str | None, dict[str, Any] | None]:
    entity_id = _ref_id(value, expected_type)
    if entity_id is None:
        return None, None
    return entity_id, entities.get((expected_type, entity_id))


def _local_text(files: Mapping[str, bytes], path: Any) -> tuple[bool, str]:
    if not isinstance(path, str) or not path or path.startswith(("/", "\\")):
        return False, "invalid_path"
    normalized = PurePosixPath(path)
    if normalized.as_posix() != path or ".." in normalized.parts:
        return False, "invalid_path"
    content = files.get(path)
    if content is None:
        return False, "missing_file"
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return False, "invalid_utf8"
    if not text.strip():
        return False, "empty_file"
    return True, "ok"


def _resource_is_real(files: Mapping[str, bytes], resource: Mapping[str, Any]) -> str | None:
    path = resource.get("path")
    if path is not None:
        valid, reason = _local_text(files, path)
        return None if valid else reason
    url = resource.get("url")
    if isinstance(url, str) and url.startswith("https://"):
        return None
    return "resource_has_no_local_file_or_https_url"


def _required_stage_evidence_error(stage_key: Any, stage: Mapping[str, Any]) -> str | None:
    """检查必需阶段是否真的能向学习者提供内容或可执行练习。"""

    if stage_key not in REQUIRED_STAGE_ORDER:
        return None
    minutes = stage.get("estimated_minutes")
    if (
        isinstance(minutes, bool)
        or not isinstance(minutes, (int, float))
        or minutes <= 0
    ):
        return f"stage_duration_invalid:{stage_key}"
    resource_refs = stage.get("resource_refs")
    if stage_key in {"retrieval", "instruction", "reflection"}:
        if not isinstance(resource_refs, list) or not resource_refs:
            return f"stage_evidence_missing:{stage_key}"
    elif stage_key == "practice":
        if not isinstance(stage.get("assessment_group_ref"), str):
            return "stage_evidence_missing:practice"
    return None


def _assessment_error(item: Mapping[str, Any]) -> str | None:
    item_type = item.get("type")
    options = item.get("options", [])
    option_ids = {
        option.get("id")
        for option in options
        if isinstance(option, Mapping) and isinstance(option.get("id"), str)
    }
    if item_type == "single_choice":
        correct = item.get("correct_option_id")
        if not option_ids or not isinstance(correct, str) or correct not in option_ids:
            return "single_choice_not_deterministic"
        return None
    if item_type == "multiple_choice":
        correct = item.get("correct_option_ids")
        if not option_ids or not isinstance(correct, list) or not correct:
            return "multiple_choice_not_deterministic"
        if not all(isinstance(value, str) for value in correct) or not set(correct) <= option_ids:
            return "multiple_choice_not_deterministic"
        return None
    if item_type == "true_false":
        return None if isinstance(item.get("correct_answer"), bool) else "true_false_not_deterministic"
    if item_type in {"short_text", "structured_text"}:
        minimum = item.get("minimum_characters")
        if not isinstance(minimum, int) or not 1 <= minimum <= 4000:
            return "text_evidence_minimum_invalid"
        return None
    return "assessment_type_not_supported"


def _audit_lab(
    files: Mapping[str, bytes],
    entities: Mapping[tuple[str, str], dict[str, Any]],
    lab_id: str,
    lab: Mapping[str, Any],
    errors: list[str],
) -> dict[str, Any]:
    workspace = lab.get("workspace")
    runner = lab.get("runner")
    limits = lab.get("limits")
    grading = lab.get("grading")
    report: dict[str, Any] = {
        "id": lab_id,
        "starter": False,
        "tests": False,
        "runner": False,
        "limits": False,
    }
    if not isinstance(workspace, Mapping):
        errors.append(f"lab_workspace_missing:{lab_id}")
    else:
        starter_dir = workspace.get("starter_dir")
        if isinstance(starter_dir, str):
            prefix = starter_dir.rstrip("/") + "/"
            starter_files = [
                path for path in files
                if path.startswith(prefix) and not path.endswith("/")
            ]
            report["starter"] = bool(starter_files)
        if not report["starter"]:
            errors.append(f"lab_starter_missing:{lab_id}")
        editable = workspace.get("editable")
        if not isinstance(editable, list) or not editable:
            errors.append(f"lab_editable_surface_missing:{lab_id}")
        elif isinstance(starter_dir, str):
            prefix = starter_dir.rstrip("/") + "/"
            editable_files = [
                path[len(prefix):]
                for path in files
                if path.startswith(prefix) and not path.endswith("/")
            ]
            if not any(
                isinstance(pattern, str)
                and any(fnmatchcase(path, pattern) for path in editable_files)
                for pattern in editable
            ):
                errors.append(f"lab_editable_file_missing:{lab_id}")

    if not isinstance(grading, Mapping):
        errors.append(f"lab_grading_missing:{lab_id}")
    else:
        tests_path = grading.get("visible_tests_path")
        if isinstance(tests_path, str):
            prefix = tests_path.rstrip("/") + "/"
            test_files = [
                path for path in files
                if path.startswith(prefix) and path.endswith((".py", ".yaml", ".json"))
            ]
            report["tests"] = bool(test_files)
        if not report["tests"]:
            errors.append(f"lab_visible_tests_missing:{lab_id}")
        groups = grading.get("required_test_groups")
        if not isinstance(groups, list) or not groups:
            errors.append(f"lab_test_groups_missing:{lab_id}")

    if not isinstance(runner, Mapping):
        errors.append(f"lab_runner_missing:{lab_id}")
    else:
        environment_ref = runner.get("environment_ref")
        command = runner.get("command")
        environment_id, environment = _resolve(entities, environment_ref, "environment")
        report["runner"] = (
            environment_id is not None
            and environment is not None
            and isinstance(command, Mapping)
            and isinstance(command.get("executable"), str)
            and isinstance(command.get("args", []), list)
            and all(isinstance(value, str) and "\x00" not in value for value in command.get("args", []))
        )
        if not report["runner"]:
            errors.append(f"lab_runner_not_executable:{lab_id}")

    if not isinstance(limits, Mapping):
        errors.append(f"lab_limits_missing:{lab_id}")
    else:
        required_limits = ("cpu", "memory_mb", "pids", "timeout_seconds", "output_bytes")
        report["limits"] = all(
            isinstance(limits.get(key), (int, float)) and limits.get(key) > 0
            for key in required_limits
        )
        if not report["limits"]:
            errors.append(f"lab_limits_invalid:{lab_id}")

    return report


def audit_learning_package(
    document: Mapping[str, Any],
    files: Mapping[str, bytes],
    *,
    required_units: Sequence[str] | None = None,
) -> dict[str, Any]:
    """审计课程包是否为每个要求的单元提供真实学习证据。"""

    documents, errors = _load_documents(files)
    entities, entity_errors = _index_entities(documents)
    errors.extend(entity_errors)

    unit_entities = {
        entity_id: item
        for (entity_type, entity_id), item in entities.items()
        if entity_type == "unit"
    }
    completion = document.get("completion")
    declared = completion.get("required_units") if isinstance(completion, Mapping) else None
    if required_units is not None:
        selected_units = list(dict.fromkeys(required_units))
    elif declared == "all-core":
        selected_units = sorted(
            entity_id
            for entity_id, item in unit_entities.items()
            if item.get("kind") == "core"
        )
    elif isinstance(declared, list) and all(isinstance(value, str) for value in declared):
        selected_units = list(dict.fromkeys(declared))
    else:
        selected_units = sorted(unit_entities)

    if not selected_units:
        errors.append("required_units_empty")

    unit_reports: list[dict[str, Any]] = []
    for unit_id in selected_units:
        unit_errors: list[str] = []
        unit = unit_entities.get(unit_id)
        if unit is None:
            unit_reports.append({"id": unit_id, "passed": False, "errors": ["unit_missing"]})
            errors.append(f"unit_missing:{unit_id}")
            continue

        objective_refs = unit.get("objective_refs")
        if not isinstance(objective_refs, list) or not objective_refs:
            unit_errors.append("objectives_missing")
        else:
            for reference in objective_refs:
                objective_id, objective = _resolve(entities, reference, "objective")
                if objective_id is None or objective is None:
                    unit_errors.append(f"objective_reference_invalid:{reference}")

        lesson_refs = unit.get("lesson_refs")
        if not isinstance(lesson_refs, list) or not lesson_refs:
            unit_errors.append("lessons_missing")
            lesson_refs = []
        lab_refs = unit.get("lab_refs")
        if not isinstance(lab_refs, list):
            unit_errors.append("labs_invalid")
            lab_refs = []
        if unit.get("kind") == "core" and not lab_refs:
            unit_errors.append("core_lab_missing")

        lesson_reports: list[dict[str, Any]] = []
        for reference in lesson_refs:
            lesson_id, lesson = _resolve(entities, reference, "lesson")
            if lesson_id is None or lesson is None:
                unit_errors.append(f"lesson_reference_invalid:{reference}")
                continue
            lesson_errors: list[str] = []
            if _ref_id(lesson.get("unit_ref"), "unit") != unit_id:
                lesson_errors.append("lesson_unit_mismatch")
            lesson_objectives = lesson.get("objective_refs")
            if not isinstance(lesson_objectives, list) or not lesson_objectives:
                lesson_errors.append("lesson_objectives_missing")
            else:
                for objective_ref in lesson_objectives:
                    objective_id, objective = _resolve(entities, objective_ref, "objective")
                    if objective_id is None or objective is None:
                        lesson_errors.append(f"lesson_objective_reference_invalid:{objective_ref}")

            stages = lesson.get("stages")
            stage_keys = [
                stage.get("key")
                for stage in stages
                if isinstance(stage, Mapping)
            ] if isinstance(stages, list) else []
            if not isinstance(stages, list) or not stages:
                lesson_errors.append("stages_missing")
                stages = []
            if len(stage_keys) != len(set(stage_keys)):
                lesson_errors.append("stages_duplicated")
            allowed_stage_keys = {
                "resume",
                "retrieval",
                "instruction",
                "practice",
                "lab",
                "assessment",
                "reflection",
                "review",
            }
            invalid_stage_keys = sorted(
                str(stage_key)
                for stage_key in stage_keys
                if stage_key not in allowed_stage_keys
            )
            if invalid_stage_keys:
                lesson_errors.append(f"stages_invalid:{','.join(invalid_stage_keys)}")
            missing_stages = [stage for stage in REQUIRED_STAGE_ORDER if stage not in stage_keys]
            if missing_stages:
                lesson_errors.append(f"stages_missing:{','.join(missing_stages)}")
            stage_positions = [stage_keys.index(stage) for stage in REQUIRED_STAGE_ORDER if stage in stage_keys]
            if stage_positions != sorted(stage_positions):
                lesson_errors.append("stages_out_of_order")

            stage_by_key = {
                stage.get("key"): stage
                for stage in stages
                if isinstance(stage, Mapping) and isinstance(stage.get("key"), str)
            }
            referenced_resources: set[str] = set()
            for stage in stages:
                if not isinstance(stage, Mapping):
                    lesson_errors.append("stage_not_object")
                    continue
                stage_evidence_error = _required_stage_evidence_error(stage.get("key"), stage)
                if stage_evidence_error:
                    lesson_errors.append(stage_evidence_error)
                resources = stage.get("resource_refs", [])
                if not isinstance(resources, list):
                    lesson_errors.append(f"resource_refs_invalid:{stage.get('key')}")
                    continue
                for resource_ref in resources:
                    resource_id, resource = _resolve(entities, resource_ref, "resource")
                    if resource_id is None or resource is None:
                        lesson_errors.append(f"resource_reference_invalid:{resource_ref}")
                        continue
                    referenced_resources.add(resource_id)
                    resource_error = _resource_is_real(files, resource)
                    if resource_error:
                        lesson_errors.append(f"resource_not_real:{resource_id}:{resource_error}")

            practice = stage_by_key.get("practice")
            group_id, group = _resolve(
                entities,
                practice.get("assessment_group_ref") if isinstance(practice, Mapping) else None,
                "assessment-group",
            )
            assessment_count = 0
            if group_id is None or group is None:
                lesson_errors.append("practice_assessment_group_missing")
            else:
                if group.get("required") is not True:
                    lesson_errors.append(f"assessment_group_not_required:{group_id}")
                item_refs = group.get("item_refs")
                if not isinstance(item_refs, list) or not item_refs:
                    lesson_errors.append(f"assessment_items_missing:{group_id}")
                else:
                    for item_ref in item_refs:
                        item_id, item = _resolve(entities, item_ref, "assessment-item")
                        if item_id is None or item is None:
                            lesson_errors.append(f"assessment_item_reference_invalid:{item_ref}")
                            continue
                        assessment_count += 1
                        assessment_error = _assessment_error(item)
                        if assessment_error:
                            lesson_errors.append(f"assessment_not_deterministic:{item_id}:{assessment_error}")

            reflection = stage_by_key.get("reflection")
            if isinstance(reflection, Mapping):
                reflection_resources = reflection.get("resource_refs", [])
                if not reflection_resources and not str(reflection.get("content", "")).strip():
                    lesson_errors.append("reflection_evidence_missing")

            delayed_review = lesson.get("delayed_review")
            if not isinstance(delayed_review, Mapping):
                lesson_errors.append("delayed_review_missing")
            else:
                delay_days = delayed_review.get("delay_days")
                if not isinstance(delay_days, int) or delay_days < 1:
                    lesson_errors.append("delayed_review_delay_invalid")
                if not isinstance(delayed_review.get("prompt"), str) or not delayed_review["prompt"].strip():
                    lesson_errors.append("delayed_review_prompt_missing")

            lesson_reports.append(
                {
                    "id": lesson_id,
                    "title": _title(lesson.get("title"), lesson_id),
                    "passed": not lesson_errors,
                    "errors": lesson_errors,
                    "stages": {stage: stage in stage_keys for stage in REQUIRED_STAGE_ORDER},
                    "assessment_count": assessment_count,
                    "resource_count": len(referenced_resources),
                    "delayed_review": isinstance(delayed_review, Mapping),
                }
            )
            unit_errors.extend(f"lesson:{lesson_id}:{error}" for error in lesson_errors)

        lab_reports: list[dict[str, Any]] = []
        for reference in lab_refs:
            lab_id, lab = _resolve(entities, reference, "lab")
            if lab_id is None or lab is None:
                unit_errors.append(f"lab_reference_invalid:{reference}")
                continue
            lab_errors: list[str] = []
            lab_report = _audit_lab(files, entities, lab_id, lab, lab_errors)
            lab_report["passed"] = not lab_errors
            lab_report["errors"] = lab_errors
            lab_reports.append(lab_report)
            unit_errors.extend(f"lab:{lab_id}:{error}" for error in lab_errors)

        unit_report = {
            "id": unit_id,
            "title": _title(unit.get("title"), unit_id),
            "kind": unit.get("kind"),
            "passed": not unit_errors,
            "errors": unit_errors,
            "lesson_count": len(lesson_reports),
            "lab_count": len(lab_reports),
            "lessons": lesson_reports,
            "labs": lab_reports,
        }
        unit_reports.append(unit_report)
        errors.extend(f"unit:{unit_id}:{error}" for error in unit_errors)

    return {
        "passed": not errors,
        "required_unit_ids": selected_units,
        "unit_count": len(unit_reports),
        "units": unit_reports,
        "errors": errors,
    }
