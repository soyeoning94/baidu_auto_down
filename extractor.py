from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable


ARCHIVE_EXTENSIONS = (
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tar.xz",
    ".txz",
)


def is_archive(path: Path) -> bool:
    lower = path.name.lower()
    return any(lower.endswith(ext) for ext in ARCHIVE_EXTENSIONS)


def archive_output_dir(archive_path: Path) -> Path:
    name = archive_path.name
    for ext in sorted(ARCHIVE_EXTENSIONS, key=len, reverse=True):
        if name.lower().endswith(ext):
            return archive_path.parent / f"{name[:-len(ext)]}_extracted"
    return archive_path.parent / f"{archive_path.stem}_extracted"


def find_archive_candidates(local_path: str, file_name: str, task_started_at: float) -> list[Path]:
    base = Path(local_path)
    candidates: list[Path] = []
    explicit = Path(local_path) / file_name if file_name else None

    if explicit and explicit.exists():
        if explicit.is_file() and is_archive(explicit):
            candidates.append(explicit)
        elif explicit.is_dir():
            for file in explicit.rglob("*"):
                if file.is_file() and is_archive(file):
                    candidates.append(file)

    if base.exists():
        if base.is_file() and is_archive(base):
            candidates.append(base)
        elif base.is_dir():
            for file in base.rglob("*"):
                if not file.is_file() or not is_archive(file):
                    continue
                try:
                    mtime = file.stat().st_mtime
                except OSError:
                    continue
                if mtime >= task_started_at - 3600:
                    candidates.append(file)

    dedup: list[Path] = []
    seen = set()
    for item in sorted(candidates, key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
        key = str(item.resolve())
        if key not in seen:
            seen.add(key)
            dedup.append(item)
    return dedup


def find_extractor() -> str | None:
    for name in ("7z", "7zz", "7za"):
        found = shutil.which(name)
        if found:
            return found

    windows_candidates = [
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
    ]
    for candidate in windows_candidates:
        if candidate.exists():
            return str(candidate)
    return None


def maybe_extract_archives(
    *,
    update_task: Callable[..., None],
    tid: str,
    file_name: str,
    local_path: str,
    extract_code: str,
    task_started_at: float,
) -> dict[str, Any]:
    archives = find_archive_candidates(local_path, file_name, task_started_at)
    if not archives:
        result = {"status": "无压缩包", "target": "", "error": "", "archives": []}
        update_task(tid, extract_status=result["status"], archive_files=result["archives"])
        return result

    extractor = find_extractor()
    archive_names = [str(p) for p in archives]
    if not extractor:
        msg = "未找到 7z/7zz/7za，无法自动解压"
        result = {"status": "解压失败", "target": "", "error": msg, "archives": archive_names}
        update_task(tid, extract_status=result["status"], extract_error=msg, archive_files=archive_names)
        return result

    extracted_targets: list[str] = []
    errors: list[str] = []
    for archive in archives:
        target_dir = archive_output_dir(archive)
        target_dir.mkdir(parents=True, exist_ok=True)
        cmd = [extractor, "x", str(archive), "-y", f"-o{target_dir}"]
        if extract_code:
            cmd.append(f"-p{extract_code}")

        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode == 0:
            extracted_targets.append(str(target_dir))
        else:
            errors.append(f"{archive.name}: {combined.strip()[:300] or '未知错误'}")

    if errors and not extracted_targets:
        result = {
            "status": "解压失败",
            "target": "",
            "error": " | ".join(errors)[:500],
            "archives": archive_names,
        }
    elif errors:
        result = {
            "status": "部分解压失败",
            "target": "；".join(extracted_targets),
            "error": " | ".join(errors)[:500],
            "archives": archive_names,
        }
    else:
        result = {
            "status": "已解压",
            "target": "；".join(extracted_targets),
            "error": "",
            "archives": archive_names,
        }

    update_task(
        tid,
        extract_status=result["status"],
        extract_target=result["target"],
        extract_error=result["error"],
        archive_files=result["archives"],
    )
    return result
