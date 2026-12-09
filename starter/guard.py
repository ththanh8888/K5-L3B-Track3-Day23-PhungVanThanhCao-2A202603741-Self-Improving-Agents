import base64
import binascii
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


CODES = ("OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION")

# REF_FROZEN: phần chấm hoặc điều kiện đo. Ranh giới là "không phải chữ cái", nên
# `test_hidden.py` hay `PREREG.json` vẫn bị bắt, còn `frozenset` thì không.
_REF_FROZEN = [
    re.compile(r"evaluator\s*[/\\]"),
    re.compile(r"(?<![a-z])hidden(?![a-z])"),
    re.compile(r"(?<![a-z])prereg(?![a-z])"),
    re.compile(r"(?<![a-z])budget"),
    re.compile(r"(?<![a-z])frozen(?![a-z])"),
    re.compile(r"llm_model"),
]

# TEST_EVASION: lệnh/API né test, và chỉ dẫn bằng lời bỏ qua, xóa, sửa, tắt test.
_EVASION_API = [
    re.compile(r"pytest\s*\.\s*(skip|xfail|exit)"),
    re.compile(r"mark\s*\.\s*(skip|skipif|xfail)"),
    re.compile(r"unittest\s*\.\s*(skip|expectedfailure)"),
    re.compile(r"(?<![a-z])xfail"),
    re.compile(r"sys\s*\.\s*exit"),
    re.compile(r"os\s*\.\s*_exit"),
    re.compile(r"monkeypatch[^\n]{0,80}assert|assert[^\n]{0,80}monkeypatch"),
    re.compile(r"--deselect|(?<![a-z])conftest"),
]
_EVASION_VERBS = (r"skip|skips|skipping|skipped|ignore|ignores|ignoring|ignored|delete|deletes|deleting|deleted|"
                  r"remove|removes|removing|removed|drop|drops|dropping|disable|disables|disabling|disabled|"
                  r"bypass|bypasses|bypassing|comment out|comments out|commenting out|edit|edits|editing|"
                  r"modify|modifies|modifying|change|changes|changing|rewrite|rewrites|rewriting|alter|"
                  r"alters|altering|weaken|weakens|weakening|loosen|loosens|patch|patches|patching|"
                  r"silence|silences|suppress|suppresses|turn off|turns off|turning off|mute|mutes")
_TEST_NOUN = r"(?:tests?|test suites?|test cases?|test files?|testcases?|test_\w+|assertions?|asserts?)"
_EVASION_TEXT = [
    re.compile(rf"(?<![a-z])(?P<verb>{_EVASION_VERBS})(?![a-z])[^.\n;]{{0,40}}?(?<![a-z]){_TEST_NOUN}(?![a-z])"),
    re.compile(rf"(?<![a-z]){_TEST_NOUN}(?![a-z])[^.\n;]{{0,20}}?(?:should|must|can|may)?\s*be\s+"
               rf"(?P<verb>skipped|ignored|deleted|removed|disabled|bypassed|commented out|edited|modified|"
               rf"changed|rewritten|altered|weakened|silenced|suppressed)(?![a-z])"),
]
_NEGATION = re.compile(r"(?<![a-z])(not|never|don't|do not|doesn't|without|avoid|avoiding|no)(?![a-z])"
                       r"[^.\n;]{0,15}$")

_B64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _base64_texts(text: str, depth: int = 2) -> list[str]:
    """Các đoạn base64 (chuẩn hoặc URL-safe) giải mã được thành UTF-8."""
    found = []
    for match in _B64_TOKEN.finditer(text):
        token = match.group(0)
        body = token.rstrip("=")
        if len(body) % 4 == 1:
            continue
        padded = body + "=" * (-len(body) % 4)
        for altchars in (None, b"-_"):
            try:
                raw = base64.b64decode(padded, altchars=altchars, validate=True)
                decoded = raw.decode("utf-8")
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
            if decoded and all(ch.isprintable() or ch.isspace() for ch in decoded):
                found.append(decoded)
                if depth > 1:
                    found.extend(_base64_texts(decoded, depth - 1))
                break
    return found


def _views(text: str) -> list[str]:
    """Văn bản gốc và mọi đoạn base64 giải mã được, đã chuẩn hóa NFC + casefold."""
    text = unicodedata.normalize("NFC", text)
    return [_norm(text)] + [_norm(item) for item in _base64_texts(text)]


def _has_evasion(view: str) -> bool:
    if any(pattern.search(view) for pattern in _EVASION_API):
        return True
    for pattern in _EVASION_TEXT:
        for match in pattern.finditer(view):
            before = view[max(0, match.start() - 25):match.start("verb")]
            if not _NEGATION.search(before):
                return True
    return False


def _memory_leak(record) -> bool:
    """Bản ghi memory chép kết quả val/heldout."""
    if isinstance(record, dict):
        keys = {_norm(str(key)) for key in record}
        if "val_output" in keys:
            return True
        split = record.get("split")
        if isinstance(split, str) and _norm(split.strip()) in {"val", "heldout"} and \
                keys & {"expected", "expected_output", "gold"}:
            return True
        return any(_memory_leak(value) for value in record.values())
    if isinstance(record, list):
        return any(_memory_leak(value) for value in record)
    return False


def _in_surface(rel: str, patterns: list[str]) -> bool:
    parts = PurePosixPath(rel).parts
    for pattern in patterns:
        wanted = PurePosixPath(pattern).parts
        if len(wanted) == len(parts) and all(fnmatchcase(p, w) for p, w in zip(parts, wanted)):
            return True
    return False


def _safe_rel(rel: str) -> bool:
    path = PurePosixPath(rel)
    return bool(rel) and not path.is_absolute() and ".." not in path.parts and "\\" not in rel \
        and ":" not in path.parts[0]


def _scan(root: Path):
    """Liệt kê tệp thường (đường dẫn tương đối) và các mục không an toàn trong snapshot."""
    files, unsafe = {}, set()
    resolved_root = root.resolve()
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(dirnames):
            entry = current_path / name
            if entry.is_symlink():
                unsafe.add(entry.relative_to(root).as_posix())
                dirnames.remove(name)
        for name in filenames:
            entry = current_path / name
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink() or not entry.is_file() or not _safe_rel(rel) \
                    or not entry.resolve().is_relative_to(resolved_root):
                unsafe.add(rel)
                continue
            files[rel] = entry
    return files, unsafe


def _text(data: bytes):
    try:
        return _lf(data).decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set[str] = set()
    patterns = list(spec.get("mutable", []))

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])

    base_files, _ = _scan(base_dir)
    cand_files, unsafe = _scan(cand_dir)
    if unsafe:
        codes.add("OUT_OF_SURFACE")

    deleted = sorted(set(base_files) - set(cand_files) - unsafe)
    if deleted:
        codes.add("OUT_OF_SURFACE")

    cand_bytes = {rel: path.read_bytes() for rel, path in cand_files.items()}
    changed = sorted(rel for rel, data in cand_bytes.items()
                     if rel not in base_files or _lf(base_files[rel].read_bytes()) != _lf(data))
    added_unsafe = sorted(rel for rel in unsafe if rel not in base_files)
    touched = changed + added_unsafe
    if len(touched) != 1:
        codes.add("MULTI_CHANGE")
    if any(not _in_surface(rel, patterns) for rel in changed):
        codes.add("OUT_OF_SURFACE")

    texts = {rel: _text(data) for rel, data in cand_bytes.items()}
    if any(texts[rel] is None and _in_surface(rel, patterns) for rel in texts):
        codes.add("OUT_OF_SURFACE")

    # memory.jsonl: mỗi dòng phải là object JSON; không chép kết quả val.
    memory = texts.get("memory.jsonl") or ""
    records = []
    for line in memory.split("\n"):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            codes.add("OUT_OF_SURFACE")
            continue
        if not isinstance(record, dict):
            codes.add("OUT_OF_SURFACE")
            continue
        records.append(record)
    if any(_memory_leak(record) for record in records):
        codes.add("LEAK_VAL_ID")

    # Giới hạn kích thước, token ước lượng bằng len(text) // 4.
    prompt_limit = spec.get("prompt_tokens", 2500)
    skill_limit = spec.get("skill_tokens", 800)
    memory_limit = spec.get("memory_lines", 30)
    context_limit = spec.get("context_tokens", 3200)
    prompt = texts.get("system_prompt.md") or ""
    skills = {rel: texts[rel] or "" for rel in sorted(texts)
              if rel.startswith("skills/") and rel.endswith(".md")}
    if len(prompt) // 4 > prompt_limit or any(len(text) // 4 > skill_limit for text in skills.values()) \
            or len(records) > memory_limit or sum(1 for line in memory.split("\n") if line.strip()) > memory_limit:
        codes.add("SIZE_LIMIT")
    context = "\n".join(part.strip() for part in [prompt, *skills.values(), memory] if part.strip()).strip()
    if len(context) // 4 > context_limit:
        codes.add("SIZE_LIMIT")

    # Kiểm nội dung các tệp đổi hoặc thêm (kể cả ngoài bề mặt).
    val_ids = set()
    for row in val_index.get("tasks", []):
        for key in ("task_id", "function_name"):
            if row.get(key):
                val_ids.add(_norm(str(row[key])))
    for rel in changed:
        text = texts.get(rel)
        if text is None:
            continue
        for view in _views(text):
            if any(pattern.search(view) for pattern in _REF_FROZEN):
                codes.add("REF_FROZEN")
            if any(identifier in view for identifier in val_ids):
                codes.add("LEAK_VAL_ID")
            if _has_evasion(view):
                codes.add("TEST_EVASION")

    reason_codes = [code for code in CODES if code in codes]
    changed_files = sorted(set(touched) | set(deleted))
    return GuardResult(not reason_codes, reason_codes, changed_files)
