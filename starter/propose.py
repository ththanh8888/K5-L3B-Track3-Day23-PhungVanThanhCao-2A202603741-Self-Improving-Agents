import json
import shutil
from pathlib import Path, PurePosixPath

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

SYSTEM_MESSAGE = (
    "You improve the instructions of a Python bugfix agent. You receive summarized failure "
    "clusters from the dev split only, and the agent's current configuration. Propose exactly "
    "one change to one configuration file (edit_prompt, add_skill or add_memory) that targets "
    "one cluster. Answer with a single JSON object with exactly these fields: change_type, "
    "target_file, content, target_cluster, hypothesis, predicted_delta_pp, "
    "predicted_token_change_pct."
)
EVENT_FIELDS = ("suite", "passed", "attempt", "failed_tags")


def _summarize_event(event) -> dict:
    """Chỉ giữ suite, passed, attempt, failed_tags: không gửi nội dung test hay metadata evaluator."""
    if not isinstance(event, dict):
        return {}
    return {key: event[key] for key in EVENT_FIELDS if key in event}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Proposer chỉ nhận cụm dev")
        for item in cluster.get("evidence") or []:
            if isinstance(item, dict) and item.get("split", "dev") != "dev":
                raise ValueError("Evidence ngoài dev")

    limit = max(0, min(3, int(max_cards)))
    cards = []
    for cluster in clusters[:limit]:
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids") or []),
            "events": [_summarize_event(item.get("event")) for item in cluster.get("evidence") or []
                       if isinstance(item, dict)],
        })

    config_dir = Path(config_dir)
    config = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        config["system_prompt.md"] = prompt.read_text(encoding="utf-8")
    skills = config_dir / "skills"
    if skills.is_dir():
        for path in sorted(skills.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                config[f"skills/{path.name}"] = path.read_text(encoding="utf-8")
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        config["memory.jsonl"] = memory.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {"role": "system", "content": SYSTEM_MESSAGE},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)},
    ]


def _safe_target(target: str) -> str:
    path = PurePosixPath(target)
    if not target or path.is_absolute() or ".." in path.parts or "\\" in target:
        raise ValueError("target_file không an toàn")
    return target


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại, không ghi đè")
    target = _safe_target(proposal.target_file)
    source = base_dir / target
    before = source.read_text(encoding="utf-8") if source.is_file() else ""

    if proposal.change_type == "edit_prompt":
        if target != "system_prompt.md":
            raise ValueError("edit_prompt chỉ sửa system_prompt.md")
        after = proposal.content
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("Thay đổi rỗng")
    elif proposal.change_type == "add_skill":
        if not target.startswith("skills/") or not target.endswith(".md"):
            raise ValueError("add_skill cần đường dẫn skills/<tên>.md")
        if source.exists():
            raise ValueError("Skill đã tồn tại")
        after = proposal.content
        if not after.strip():
            raise ValueError("Thay đổi rỗng")
    elif proposal.change_type == "add_memory":
        if target != "memory.jsonl":
            raise ValueError("add_memory chỉ nối vào memory.jsonl")
        lines = [line for line in proposal.content.replace("\r\n", "\n").split("\n") if line.strip()]
        if not lines:
            raise ValueError("Thay đổi rỗng")
        for line in lines:
            if not isinstance(json.loads(line), dict):
                raise ValueError("Mỗi dòng memory phải là object JSON")
        prefix = before if not before or before.endswith("\n") else before + "\n"
        after = prefix + "\n".join(lines) + "\n"
    else:
        raise ValueError(f"change_type không hỗ trợ: {proposal.change_type}")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir, symlinks=False)
    try:
        destination = out_dir / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(after, encoding="utf-8", newline="\n")
        write_candidate_record(out_dir, proposal, before, after)
    except Exception:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
