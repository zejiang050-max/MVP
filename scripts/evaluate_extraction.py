from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.docnode_assistant.config import load_config
from src.docnode_assistant.llm_client import NodeExtractor
from src.docnode_assistant.models import TextSegment
from src.docnode_assistant.templates import apply_template_fields, build_template_query
from src.docnode_assistant.validators import find_evidence, validate_records


SAMPLE_DIR = PROJECT_ROOT / "evaluation" / "gold_samples"


@dataclass
class EvalStats:
    total_fields: int = 0
    hit_fields: int = 0
    missing_fields: int = 0
    value_matches: int = 0
    evidence_hits: int = 0

    def add(self, other: "EvalStats") -> None:
        self.total_fields += other.total_fields
        self.hit_fields += other.hit_fields
        self.missing_fields += other.missing_fields
        self.value_matches += other.value_matches
        self.evidence_hits += other.evidence_hits

    @property
    def value_match_rate(self) -> float:
        return self.value_matches / self.total_fields if self.total_fields else 0.0

    @property
    def evidence_hit_rate(self) -> float:
        return self.evidence_hits / self.total_fields if self.total_fields else 0.0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    sample_files = sorted(SAMPLE_DIR.glob("*.gold.json"))
    if not sample_files:
        print(f"No gold samples found in {SAMPLE_DIR}")
        return 1

    config = load_config()
    extractor = NodeExtractor(config)
    total = EvalStats()
    by_template: dict[str, EvalStats] = defaultdict(EvalStats)

    for gold_path in sample_files:
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        source_path = gold_path.with_name(gold["source"])
        source_text = source_path.read_text(encoding="utf-8")
        template_id = gold["template_id"]
        template_name = gold.get("template_name", template_id)
        segments = [TextSegment(text=source_text, location=source_path.name)]
        query = build_template_query(template_id, "zh")

        result = extractor.extract(query=query, segments=segments, output_language="zh")
        records = apply_template_fields(template_id, [node.to_dict() for node in result.nodes])
        records = validate_records(template_id, records, segments)

        stats = compare_records(records, gold["nodes"], source_text, segments)
        total.add(stats)
        by_template[template_name].add(stats)
        print_report_line(template_name, source_path.name, stats)

    print("\nOverall")
    print_stats(total)
    print("\nBy template")
    for template_name, stats in by_template.items():
        print_report_line(template_name, "ALL", stats)
    return 0


def compare_records(
    predicted: list[dict[str, str]],
    gold_nodes: list[dict[str, str]],
    source_text: str,
    segments: list[TextSegment],
) -> EvalStats:
    predicted_by_name = {record.get("name", ""): record for record in predicted}
    stats = EvalStats(total_fields=len(gold_nodes))
    for gold in gold_nodes:
        name = gold.get("name", "")
        record = predicted_by_name.get(name)
        if record is None or is_not_found(record.get("value", "")):
            stats.missing_fields += 1
            continue
        stats.hit_fields += 1
        if values_match(record.get("value", ""), gold.get("value", "")):
            stats.value_matches += 1
        evidence = record.get("evidence", "")
        if evidence and evidence in source_text or find_evidence(evidence, segments).found:
            stats.evidence_hits += 1
    return stats


def values_match(predicted: str, gold: str) -> bool:
    left = normalize_text(predicted)
    right = normalize_text(gold)
    if not left or not right:
        return False
    if left in right or right in left:
        return True
    return similarity(left, right) >= 0.78


def similarity(left: str, right: str) -> float:
    import difflib

    return difflib.SequenceMatcher(None, left, right).ratio()


def normalize_text(value: str) -> str:
    return "".join(str(value or "").lower().split())


def is_not_found(value: str) -> bool:
    return normalize_text(value) in {"", "未找到", "notfound", "none", "null", "n/a"}


def print_report_line(template_name: str, sample_name: str, stats: EvalStats) -> None:
    print(
        f"{template_name} | {sample_name} | "
        f"总字段数={stats.total_fields} "
        f"命中字段数={stats.hit_fields} "
        f"未找到字段数={stats.missing_fields} "
        f"值匹配率={stats.value_match_rate:.2%} "
        f"evidence可定位率={stats.evidence_hit_rate:.2%}"
    )


def print_stats(stats: EvalStats) -> None:
    print(f"总字段数: {stats.total_fields}")
    print(f"命中字段数: {stats.hit_fields}")
    print(f"未找到字段数: {stats.missing_fields}")
    print(f"值匹配率: {stats.value_match_rate:.2%}")
    print(f"evidence 可定位率: {stats.evidence_hit_rate:.2%}")


if __name__ == "__main__":
    raise SystemExit(main())
