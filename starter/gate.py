# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
import math
from fractions import Fraction

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci

# Sai số dấu phẩy động khi so ngưỡng có dấu bằng (vd. Δtoken tính ra 20.000000000000004).
EPS = 1e-9


class EvidenceError(ValueError):
    pass


def _ids(rows, label: str, expected: set) -> dict:
    seen = {}
    for row in rows:
        task_id = row.task_id
        if task_id in seen:
            raise EvidenceError(f"Nhánh {label} có task_id trùng: {task_id}")
        seen[task_id] = row
    missing, extra = expected - set(seen), set(seen) - expected
    if missing or extra:
        raise EvidenceError(f"Nhánh {label} khác tập task_id đã khóa: thiếu {len(missing)}, thừa {len(extra)}")
    return seen


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        raise EvidenceError("Khóa thiếu danh sách tác vụ")
    for key in ("base_hash", "cand_hash", "evaluator_hash", "budget_hash", "lock_hash"):
        if not isinstance(lock.get(key), str) or not lock[key]:
            raise EvidenceError(f"Khóa thiếu {key}")
    if not isinstance(base, list) or not isinstance(cand, list):
        raise EvidenceError("Trace phải là danh sách dòng")

    branches = {}
    for label, rows in (("v0", base), ("v1", cand)):
        parsed = []
        for row in rows:
            if not isinstance(row, dict):
                raise EvidenceError(f"Nhánh {label} có dòng không phải object")
            try:
                parsed.append(TraceRow.from_dict(row))
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                raise EvidenceError(f"Nhánh {label} có dòng sai hợp đồng trace: {exc}") from exc
        branches[label] = _ids(parsed, label, set(lock["tasks"]))

    identity = set()
    config = {"v0": lock["base_hash"], "v1": lock["cand_hash"]}
    for label, rows in branches.items():
        for task_id, row in rows.items():
            meta = lock["tasks"][task_id]
            if row.split != "val":
                raise EvidenceError(f"{task_id} ({label}) không thuộc split val")
            if row.version != label:
                raise EvidenceError(f"{task_id} ghi version {row.version!r}, cần {label}")
            if row.config_hash != config[label]:
                raise EvidenceError(f"{task_id} ({label}) có config_hash khác khóa")
            if row.task_hash != meta.get("sha256"):
                raise EvidenceError(f"{task_id} ({label}) có task_hash khác khóa")
            if row.family != meta.get("family") or row.protected is not meta.get("protected"):
                raise EvidenceError(f"{task_id} ({label}) có family hoặc protected khác khóa")
            if row.evaluator_hash != lock["evaluator_hash"]:
                raise EvidenceError(f"{task_id} ({label}) có evaluator_hash khác khóa")
            if row.budget_hash != lock["budget_hash"]:
                raise EvidenceError(f"{task_id} ({label}) có budget_hash khác khóa")
            if row.lock_hash != lock["lock_hash"]:
                raise EvidenceError(f"{task_id} ({label}) có lock_hash khác khóa")
            call_ids = row.usage.get("call_ids")
            if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                    or not all(isinstance(item, str) and item for item in call_ids)
                    or len(set(call_ids)) != len(call_ids)):
                raise EvidenceError(f"{task_id} ({label}) có usage.call_ids không hợp lệ")
            identity.add((row.mode, row.model, row.seed, row.run_id))
    if len(identity) != 1:
        raise EvidenceError("Hai nhánh không cùng mode, model, seed và run_id")

    for i, task_id in enumerate(sorted(lock["tasks"])):
        first, second = ("v0", "v1") if i % 2 == 0 else ("v1", "v0")
        if branches[first][task_id].pair_order != 2 * i or branches[second][task_id].pair_order != 2 * i + 1:
            raise EvidenceError(f"Sai pair_order ở {task_id}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for row in sorted(base, key=lambda item: item["task_id"]):
        task_id = row["task_id"]
        before_ok, after_ok = bool(row["passed"]), bool(after[task_id]["passed"])
        if before_ok and after_ok:
            table["n11"] += 1
        elif not before_ok and not after_ok:
            table["n00"] += 1
        else:
            direction = "b" if after_ok else "c"
            is_protected = task_id in protected
            table[direction] += 1
            if direction == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": task_id, "family": row.get("family", ""),
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    for value in (b, c):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = Fraction(sum(math.comb(m, i) for i in range(min(b, c) + 1)), 2 ** m)
    return float(min(Fraction(1), 2 * tail))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    b, c = stats["b"], stats["c"]
    gain = b - c
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b − c = {gain} thấp hơn min_net_gain = {prereg['min_net_gain']}")
    if c > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {c} vượt max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Số bài protected bị làm hỏng c_protected = {stats['c_protected']} "
                       f"vượt max_protected_broken = {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {stats['critical']} vượt max_critical = {prereg['max_critical']}")
    token = stats["token_increase_pct"]
    if token > prereg["max_token_increase_pct"] + EPS:
        reasons.append(f"Token mỗi tác vụ tăng {token:.2f} % vượt max_token_increase_pct = "
                       f"{prereg['max_token_increase_pct']} %")
    if prereg.get("require_significance"):
        p_value = stats["p_value"]
        if p_value > prereg["alpha"] + EPS:
            reasons.append(f"p McNemar = {p_value:.4f} lớn hơn alpha = {prereg['alpha']}")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
