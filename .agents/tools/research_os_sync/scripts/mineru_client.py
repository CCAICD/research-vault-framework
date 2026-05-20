"""
MinerU API Client for Zotero-BibTeX → Source Markdown Sync.

Handles PDF/text parsing via MinerU Precision Parsing API (v4).
Token read from MINERU_API_TOKEN or a local ignored secret file.
Never hard-codes credentials.

Safety features:
  - Serial processing by default (max 3 concurrent if configured)
  - Exponential backoff on transient failures
  - Checkpoint resume to survive restarts
  - Partial retry on failed items only

API Flow:
  1. POST /api/v4/file-urls/batch → get batch_id + signed upload URLs
  2. PUT files to signed URLs
  3. GET /api/v4/extract-results/batch/{batch_id} → poll until done
  4. Download result zip, extract full.md
"""

import hashlib
import io
import json
import logging
import os
import time
import zipfile
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

MINERU_API_BASE = "https://mineru.net"
BATCH_UPLOAD_ENDPOINT = "/api/v4/file-urls/batch"
BATCH_RESULT_ENDPOINT = "/api/v4/extract-results/batch"

MAX_FILES_PER_BATCH = 50
MAX_FILE_SIZE_MB = 200
MAX_PAGES = 200
MAX_FILENAME_LENGTH = 128
MAX_DATA_ID_LENGTH = 128

# Retry / backoff settings
MAX_RETRIES = 5
BASE_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 60.0
BACKOFF_MULTIPLIER = 2.0

# Concurrency: serial by default, max 3 if parallel enabled
DEFAULT_MAX_CONCURRENT = 1
MAX_CONCURRENT_LIMIT = 3
LOCAL_TOKEN_PATHS = (
    Path(".agents/tools/research_os_sync/secrets/mineru_api_token.txt"),
    Path(".claude/research_os_sync/secrets/mineru_api_token.txt"),
)


def load_mineru_token(vault_root: Path | None = None) -> tuple[str, str]:
    """Load MinerU token from env first, then a local ignored secret file."""
    env_token = os.environ.get("MINERU_API_TOKEN", "").strip()
    if env_token:
        return env_token, "env:MINERU_API_TOKEN"

    roots: list[Path] = []
    if vault_root is not None:
        roots.append(vault_root)
    roots.append(Path.cwd())

    for root in roots:
        for local_token_path in LOCAL_TOKEN_PATHS:
            token_path = root / local_token_path
            if token_path.exists():
                token = token_path.read_text(encoding="utf-8", errors="replace").strip()
                if token:
                    return token, str(token_path)

    return "", str((vault_root or Path.cwd()) / LOCAL_TOKEN_PATHS[0])


class MinerUError(Exception):
    """MinerU API error."""
    pass


class MinerUAuthError(MinerUError):
    """Authentication error (token expired/invalid)."""
    pass


class MinerULimitError(MinerUError):
    """File exceeds MinerU limits."""
    pass


class MinerUClient:
    """Client for MinerU Precision Parsing API v4.

    Supports serial processing, exponential backoff, checkpoint resume.
    """

    def __init__(
        self,
        token: str | None = None,
        model_version: str = "vlm",
        max_concurrent: int = DEFAULT_MAX_CONCURRENT,
        vault_root: Path | None = None,
    ):
        loaded_token, token_source = load_mineru_token(vault_root)
        self.token = token or loaded_token
        self.token_source = "explicit" if token else token_source
        self.model_version = model_version
        self.max_concurrent = min(max_concurrent, MAX_CONCURRENT_LIMIT)
        self._session = requests.Session()
        self._session.headers.update({
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        })

    @property
    def has_token(self) -> bool:
        return bool(self.token)

    def check_file_limits(self, filepath: Path) -> dict[str, Any]:
        if not filepath.exists():
            return {"ok": False, "reason": f"File not found: {filepath}"}
        size_mb = filepath.stat().st_size / (1024 * 1024)
        if size_mb > MAX_FILE_SIZE_MB:
            return {"ok": False, "reason": f"File too large: {size_mb:.1f}MB > {MAX_FILE_SIZE_MB}MB"}
        if len(filepath.name) > MAX_FILENAME_LENGTH:
            return {"ok": False, "reason": f"Filename too long: {len(filepath.name)} > {MAX_FILENAME_LENGTH}"}
        stem = filepath.stem
        if len(stem) > MAX_DATA_ID_LENGTH:
            return {"ok": False, "reason": f"Stem too long for data_id: {len(stem)} > {MAX_DATA_ID_LENGTH}"}
        return {"ok": True, "reason": ""}

    # ------------------------------------------------------------------
    # Checkpoint
    # ------------------------------------------------------------------

    def load_checkpoint(self, checkpoint_path: Path) -> dict[str, Any]:
        """Load a checkpoint file for resume."""
        if checkpoint_path.exists():
            try:
                with open(checkpoint_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                pass
        return {"batch_id": None, "completed": [], "failed": [], "pending": []}

    def save_checkpoint(self, checkpoint_path: Path, state: dict[str, Any]) -> None:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with open(checkpoint_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2, default=str)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def batch_parse(
        self,
        files: list[Path],
        output_dir: Path,
        poll_interval: int = 5,
        max_wait_seconds: int = 1800,
        checkpoint_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Submit files for batch parsing with checkpoint resume.

        Processes files serially (or max concurrent per batch).
        Supports exponential backoff on transient failures.
        Supports checkpoint resume if checkpoint_dir is provided.
        """
        if not self.has_token:
            raise MinerUAuthError("MINERU_API_TOKEN not set")
        if not files:
            return {"success": [], "failed": [], "errors": []}

        # Load checkpoint
        checkpoint_path = None
        if checkpoint_dir:
            checkpoint_dir.mkdir(parents=True, exist_ok=True)
            batch_hash = _batch_hash(files)
            checkpoint_path = checkpoint_dir / f"mineru_checkpoint_{batch_hash}.json"

        state = self.load_checkpoint(checkpoint_path) if checkpoint_path else {
            "batch_id": None, "completed": [], "failed": [], "pending": [
                str(f) for f in files
            ],
        }

        # Resume: filter out already-completed files
        completed_set = set(state.get("completed", []))
        remaining = [f for f in files if str(f) not in completed_set]

        if not remaining:
            logger.info("All files already completed (checkpoint resume)")
            return state.get("results", {"success": [], "failed": [], "errors": []})

        results: dict[str, Any] = {"success": [], "failed": [], "errors": []}

        # Process in batches with backoff
        for i in range(0, len(remaining), MAX_FILES_PER_BATCH):
            batch = remaining[i:i + MAX_FILES_PER_BATCH]
            batch_results = self._process_batch_with_backoff(
                batch, output_dir, poll_interval, max_wait_seconds,
            )
            results["success"].extend(batch_results.get("success", []))
            results["failed"].extend(batch_results.get("failed", []))
            results["errors"].extend(batch_results.get("errors", []))

            # Update checkpoint
            if checkpoint_path:
                state["completed"] = list(completed_set | {
                    f.get("file", "")
                    for f in batch_results.get("success", [])
                    if f.get("file")
                })
                state["failed"] = list(set(state.get("failed", [])) | {
                    f.get("file", "") for f in batch_results.get("failed", [])
                })
                state["results"] = results
                self.save_checkpoint(checkpoint_path, state)

        return results

    # ------------------------------------------------------------------
    # Internal: batch with backoff
    # ------------------------------------------------------------------

    def _process_batch_with_backoff(
        self,
        files: list[Path],
        output_dir: Path,
        poll_interval: int,
        max_wait_seconds: int,
    ) -> dict[str, Any]:
        """Process a batch with exponential backoff on transient failures."""
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES):
            try:
                return self._process_batch(
                    files, output_dir, poll_interval, max_wait_seconds,
                )
            except MinerUAuthError:
                raise  # Don't retry auth errors
            except MinerULimitError:
                raise  # Don't retry limit errors
            except requests.exceptions.HTTPError as e:
                last_error = e
                self._handle_http_error(e)
            except Exception as e:
                last_error = e

            if attempt < MAX_RETRIES - 1:
                delay = min(
                    BASE_BACKOFF_SECONDS * (BACKOFF_MULTIPLIER ** attempt),
                    MAX_BACKOFF_SECONDS,
                )
                logger.warning(
                    "Batch attempt %d/%d failed: %s. Retrying in %.1fs...",
                    attempt + 1, MAX_RETRIES, e, delay,
                )
                time.sleep(delay)

        # All retries exhausted
        return {
            "success": [],
            "failed": [{"file": str(f), "reason": str(last_error)} for f in files],
            "errors": [{"phase": "batch_exhausted", "error": str(last_error)}],
        }

    # ------------------------------------------------------------------
    # Internal: single batch processing
    # ------------------------------------------------------------------

    def _process_batch(
        self,
        files: list[Path],
        output_dir: Path,
        poll_interval: int,
        max_wait_seconds: int,
    ) -> dict[str, Any]:
        batch_results: dict[str, Any] = {"success": [], "failed": [], "errors": []}

        # Step 1: Request upload URLs
        file_objects = []
        for fp in files:
            name = fp.name
            if len(name) > MAX_FILENAME_LENGTH:
                name = name[:MAX_FILENAME_LENGTH - len(fp.suffix)] + fp.suffix
            stem = fp.stem
            safe_id = _sanitize_data_id(stem)
            if len(safe_id) > MAX_DATA_ID_LENGTH:
                safe_id = safe_id[:MAX_DATA_ID_LENGTH]
            file_objects.append({"name": name, "data_id": safe_id})

        try:
            resp = self._session.post(
                f"{MINERU_API_BASE}{BATCH_UPLOAD_ENDPOINT}",
                json={"files": file_objects, "model_version": self.model_version},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.exceptions.HTTPError as e:
            self._handle_http_error(e)
            batch_results["errors"].append({
                "phase": "upload_url_request",
                "error": str(e),
                "files": [f.name for f in files],
            })
            return batch_results
        except Exception as e:
            logger.error("Failed to request upload URLs: %s", e)
            batch_results["errors"].append({
                "phase": "upload_url_request", "error": str(e),
            })
            return batch_results

        if data.get("code") != 0:
            batch_results["errors"].append({
                "phase": "upload_url_request",
                "error": data.get("msg", "Unknown error"),
            })
            return batch_results

        batch_id = data["data"]["batch_id"]
        file_urls = data["data"]["file_urls"]
        if len(file_urls) != len(files):
            batch_results["errors"].append({
                "phase": "upload_url_mismatch",
                "error": f"Got {len(file_urls)} URLs for {len(files)} files",
            })
            return batch_results

        # Step 2: Upload files to signed URLs (serial, no concurrency)
        upload_results = []
        for j, (fp, upload_url) in enumerate(zip(files, file_urls)):
            try:
                with open(fp, "rb") as f:
                    put_resp = requests.put(upload_url, data=f, timeout=300)
                upload_results.append({
                    "file": str(fp),
                    "data_id": file_objects[j]["data_id"],
                    "success": put_resp.status_code == 200,
                    "status_code": put_resp.status_code,
                })
            except Exception as e:
                upload_results.append({
                    "file": str(fp),
                    "data_id": file_objects[j]["data_id"],
                    "success": False,
                    "error": str(e),
                })

        failed_uploads = [r for r in upload_results if not r["success"]]
        for r in failed_uploads:
            batch_results["failed"].append({
                "file": r["file"],
                "reason": r.get("error", f"Upload failed: HTTP {r.get('status_code', 'unknown')}"),
            })

        # Step 3: Poll for results with backoff
        start_time = time.time()
        file_data_ids = {r["data_id"] for r in upload_results if r["success"]}
        data_id_to_file = {
            r["data_id"]: r["file"]
            for r in upload_results
            if r["success"]
        }
        file_name_to_file = {
            Path(r["file"]).name: r["file"]
            for r in upload_results
            if r["success"]
        }
        file_name_to_data_id = {
            Path(r["file"]).name: r["data_id"]
            for r in upload_results
            if r["success"]
        }
        poll_attempt = 0

        while time.time() - start_time < max_wait_seconds:
            poll_attempt += 1
            try:
                resp = self._session.get(
                    f"{MINERU_API_BASE}{BATCH_RESULT_ENDPOINT}/{batch_id}",
                    timeout=30,
                )
                resp.raise_for_status()
                result_data = resp.json()
            except Exception as e:
                logger.error("Poll attempt %d failed: %s", poll_attempt, e)
                delay = min(BASE_BACKOFF_SECONDS * (1.5 ** min(poll_attempt, 6)), 30)
                time.sleep(delay)
                continue

            if result_data.get("code") != 0:
                time.sleep(poll_interval)
                continue

            data_payload = result_data.get("data", {})
            files_result = (
                data_payload.get("extract_result")
                or data_payload.get("files")
                or []
            )
            all_done = True
            seen_data_ids: set[str] = set()

            for file_result in files_result:
                data_id = file_result.get("data_id", "")
                file_name = file_result.get("file_name", "")
                state = file_result.get("state", "")
                result_key = data_id or file_name
                seen_data_ids.add(data_id)

                if state == "done" and result_key in (file_data_ids | set(file_name_to_file)):
                    if data_id:
                        file_data_ids.discard(data_id)
                    elif file_name:
                        file_data_ids.discard(file_name_to_data_id.get(file_name, ""))
                    zip_url = file_result.get("full_zip_url", "")
                    if zip_url:
                        try:
                            md_content = self._download_and_extract(
                                zip_url, output_dir, data_id or Path(file_name).stem,
                            )
                            if md_content:
                                orig_file = data_id_to_file.get(data_id) or file_name_to_file.get(file_name)
                                batch_results["success"].append({
                                    "data_id": data_id or file_name,
                                    "file": str(orig_file) if orig_file else result_key,
                                    "md_content": md_content,
                                    "output_dir": str(output_dir / (data_id or Path(file_name).stem)),
                                })
                            else:
                                batch_results["failed"].append({
                                    "file": data_id_to_file.get(data_id) or file_name_to_file.get(file_name) or result_key,
                                    "reason": "No full.md found in zip",
                                })
                        except Exception as e:
                            batch_results["failed"].append({
                                "file": data_id_to_file.get(data_id) or file_name_to_file.get(file_name) or result_key,
                                "reason": f"Download/extract failed: {e}",
                            })
                    else:
                        batch_results["failed"].append({
                            "file": data_id_to_file.get(data_id) or file_name_to_file.get(file_name) or result_key,
                            "reason": "No zip URL in response",
                        })
                elif state == "failed":
                    if data_id:
                        file_data_ids.discard(data_id)
                    elif file_name:
                        file_data_ids.discard(file_name_to_data_id.get(file_name, ""))
                    batch_results["failed"].append({
                        "file": data_id_to_file.get(data_id) or file_name_to_file.get(file_name) or result_key,
                        "reason": file_result.get("err_msg", "Unknown failure"),
                    })
                elif state in ("waiting-file", "pending", "running", "converting"):
                    all_done = False

            seen_data_ids.discard("")
            if file_data_ids - seen_data_ids and not any(
                r.get("file_name", "") in file_name_to_file for r in files_result
            ):
                all_done = False

            if all_done:
                break
            time.sleep(poll_interval)

        # Remaining unfinished
        for rid in file_data_ids:
            batch_results["failed"].append({
                "file": data_id_to_file.get(rid, rid),
                "reason": "Timed out waiting for processing",
            })

        return batch_results

    # ------------------------------------------------------------------
    # Download & extract
    # ------------------------------------------------------------------

    def _download_and_extract(
        self, zip_url: str, output_dir: Path, data_id: str,
    ) -> str | None:
        for attempt in range(3):
            try:
                resp = requests.get(zip_url, timeout=120)
                resp.raise_for_status()
                break
            except Exception as e:
                if attempt == 2:
                    logger.error("Failed to download zip: %s", e)
                    raise
                time.sleep(BASE_BACKOFF_SECONDS * (2 ** attempt))
        else:
            return None

        extract_dir = output_dir / data_id
        extract_dir.mkdir(parents=True, exist_ok=True)

        try:
            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                if "full.md" in zf.namelist():
                    md_content = zf.read("full.md").decode("utf-8", errors="replace")
                    (extract_dir / "full.md").write_text(md_content, encoding="utf-8")
                    return md_content
                else:
                    zf.extractall(extract_dir)
                    full_md = extract_dir / "full.md"
                    if full_md.exists():
                        return full_md.read_text(encoding="utf-8", errors="replace")
                    for md_file in extract_dir.glob("**/*.md"):
                        return md_file.read_text(encoding="utf-8", errors="replace")
                    return None
        except zipfile.BadZipFile as e:
            logger.error("Bad zip from %s: %s", zip_url, e)
            raise
        except Exception as e:
            logger.error("Failed to extract: %s", e)
            raise

    # ------------------------------------------------------------------
    # Error handling
    # ------------------------------------------------------------------

    def _handle_http_error(self, error: requests.exceptions.HTTPError) -> None:
        if error.response is not None:
            status = error.response.status_code
            if status in (401, 403):
                raise MinerUAuthError(
                    f"MinerU authentication failed (HTTP {status}). "
                    "Please update MINERU_API_TOKEN."
                ) from error


# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------

def _sanitize_data_id(name: str) -> str:
    import re
    safe = re.sub(r"[^a-zA-Z0-9_\-.]", "_", name)
    safe = re.sub(r"_+", "_", safe)
    return safe.strip("_") or "unnamed"


def _batch_hash(files: list[Path]) -> str:
    """Deterministic hash for a list of files for checkpoint identification."""
    names = sorted(f.name for f in files)
    return hashlib.sha256("|".join(names).encode()).hexdigest()[:12]


def make_safe_mineru_name(filepath: Path) -> tuple[str, str]:
    suffix = filepath.suffix
    stem = filepath.stem
    data_id = _sanitize_data_id(stem)
    if len(data_id) > MAX_DATA_ID_LENGTH:
        data_id = data_id[:MAX_DATA_ID_LENGTH]
    name = _sanitize_data_id(stem) + suffix
    if len(name) > MAX_FILENAME_LENGTH:
        max_stem = MAX_FILENAME_LENGTH - len(suffix)
        name = _sanitize_data_id(stem[:max_stem]) + suffix
    return name, data_id
