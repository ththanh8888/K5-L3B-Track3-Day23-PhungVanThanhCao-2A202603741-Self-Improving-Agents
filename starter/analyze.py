import json
from dataclasses import dataclass


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def _require_dev(row) -> None:
    if not isinstance(row, dict):
        raise ValueError("Mỗi dòng trace phải là object JSON")
    if row.get("split") != "dev":
        raise SplitError(f"Dòng trace không thuộc dev: split={row.get('split')!r}")


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows = []
    with open(path, encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSON lỗi ở dòng {number}: {exc}") from exc
            _require_dev(row)
            rows.append(row)
    return rows


def _first_tag(row: dict):
    """Tag lỗi đầu tiên của tác vụ: ưu tiên failed_tags của row, rồi tới event."""
    for tag in row.get("failed_tags") or []:
        if isinstance(tag, str) and tag:
            return tag
    for event in row.get("events") or []:
        if isinstance(event, dict) and event.get("type") == "test_result":
            for tag in event.get("failed_tags") or []:
                if isinstance(tag, str) and tag:
                    return tag
    return None


def _failed_events(row: dict) -> list[dict]:
    """Event test_result thật (đúng như trong trace) mà tác vụ bị trượt."""
    return [event for event in row.get("events") or []
            if isinstance(event, dict) and event.get("type") == "test_result" and event.get("passed") is False]


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")
    for row in rows:
        _require_dev(row)

    groups: dict[str, dict] = {}
    for row in rows:
        if row.get("passed") is not False:
            continue
        task_id, family = row.get("task_id"), row.get("family")
        tag = _first_tag(row)
        if not task_id or not family or not tag:
            continue
        group = groups.setdefault(f"{family}:{tag}", {"task_ids": set(), "evidence": {}})
        group["task_ids"].add(task_id)
        for event in _failed_events(row):
            marker = (task_id, json.dumps(event, sort_keys=True, ensure_ascii=False))
            group["evidence"].setdefault(marker, {"task_id": task_id, "split": row["split"], "event": event})

    clusters = []
    for key, group in groups.items():
        evidence = [group["evidence"][marker] for marker in sorted(group["evidence"])]
        if len(group["task_ids"]) < min_size or len(evidence) < 2:
            continue
        clusters.append(Cluster(key=key, task_ids=sorted(group["task_ids"]), evidence=evidence))
    # Cụm lớn trước, cùng cỡ thì theo khóa: thứ tự tất định cho proposer lấy 3 card đầu.
    clusters.sort(key=lambda cluster: (-len(cluster.task_ids), cluster.key))
    return clusters
