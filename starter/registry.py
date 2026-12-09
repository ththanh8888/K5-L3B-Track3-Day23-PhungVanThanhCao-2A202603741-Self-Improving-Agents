import os
import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot

SMOKE_REQUIRED = 3


def _require_smoke(result) -> str:
    """Bản đích phải qua đủ 3/3 smoke trước khi đổi ACTIVE."""
    try:
        passed, total = result["passed"], result["total"]
    except (KeyError, TypeError) as exc:
        raise ReleaseBlocked("Kết quả smoke không hợp lệ") from exc
    if total != SMOKE_REQUIRED or passed != total:
        raise ReleaseBlocked(f"Smoke chưa đạt: {smoke_label(result)}")
    return smoke_label(result)


def _active(registry_dir: Path) -> str:
    try:
        return (registry_dir / "ACTIVE").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    # 1. Duyệt tường minh và đúng phiên bản.
    if approve is not True:
        raise ReleaseBlocked("Release cần phê duyệt tường minh (--approve)")
    if version != "v1":
        raise ReleaseBlocked("Chỉ release được v1")

    from tools import lock as candidate_lock

    lock, gate_report = Path(lock), Path(gate_report)
    workspace = lock.parent.parent
    registry = workspace / "versions"

    try:
        # 2. Ứng viên và PREREG còn khớp lúc khóa.
        locked = candidate_lock.verify(workspace, lock)
        # 3. Gate ACCEPT, gắn đúng lock.
        report = read_json(gate_report)
        if report.get("decision") != "ACCEPT" or report.get("exit_code") != 0:
            raise ReleaseBlocked("Gate không ACCEPT, không được release")
        if report.get("lock_hash") != file_hash(lock):
            raise ReleaseBlocked("Biên bản gate không gắn với lock hiện tại")
        if report.get("cand_hash") != locked["cand_hash"] or report.get("prereg_hash") != locked["prereg_hash"]:
            raise ReleaseBlocked("Biên bản gate khác ứng viên hoặc PREREG đã khóa")
        candidate = candidate_lock.candidate_path(workspace, locked["candidate"])
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Không xác minh được lock hoặc gate: {exc}") from exc

    created = False
    target = registry / version
    try:
        with tempfile.TemporaryDirectory() as folder:
            # 4. Bản sao tạm với checksum memory mới.
            staged = Path(folder) / version
            shutil.copytree(candidate, staged, symlinks=False)
            state = read_json(staged / "state.json")
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(staged / "state.json", state)
            snapshot_hash = tree_hash(staged)

            # 5. Smoke trên bản sao trước khi động vào registry.
            label = _require_smoke(smoke(staged, workspace))

            # 6. Đặt snapshot vào registry, rồi mới đổi ACTIVE.
            if target.exists() or target.is_symlink():
                if target.is_symlink() or not target.is_dir() or tree_hash(target) != snapshot_hash:
                    raise ReleaseBlocked("versions/v1 đã tồn tại với nội dung khác")
            else:
                partial = registry / f".{version}.tmp"
                if partial.exists():
                    shutil.rmtree(partial)
                shutil.copytree(staged, partial, symlinks=False)
                os.replace(partial, target)
                created = True
        write_json(registry / f"{version}.sha256.json", {"snapshot_hash": snapshot_hash})
        snapshot(registry, version)
        atomic_text(registry / "ACTIVE", version + "\n")
    except ReleaseBlocked:
        if created:
            shutil.rmtree(target, ignore_errors=True)
            (registry / f"{version}.sha256.json").unlink(missing_ok=True)
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if created:
            shutil.rmtree(target, ignore_errors=True)
            (registry / f"{version}.sha256.json").unlink(missing_ok=True)
        raise ReleaseBlocked(f"Release lỗi, giữ nguyên ACTIVE: {exc}") from exc
    return {"active": version, "smoke": label, "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    registry_dir = Path(registry_dir)
    # 1. Snapshot đích hợp lệ: schema state, checksum memory, manifest.
    path, state = snapshot(registry_dir, to)
    # 2. Đích phải chạy được trước khi đổi con trỏ.
    try:
        result = smoke(path)
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Smoke lỗi: {exc}") from exc
    label = _require_smoke(result)
    # 3. Đổi ACTIVE nguyên tử; đã đúng đích thì không ghi lại.
    if _active(registry_dir) != to:
        try:
            atomic_text(registry_dir / "ACTIVE", to + "\n")
        except OSError as exc:
            raise ReleaseBlocked(f"Không đổi được ACTIVE: {exc}") from exc
    restored = _active(registry_dir) == to and file_hash(path / "memory.jsonl") == state["memory_sha256"]
    return {
        "active": to,
        "smoke": label,
        "state_restored": restored,
        "state_sha256": file_hash(path / "state.json"),
        "memory_sha256": state["memory_sha256"],
    }
