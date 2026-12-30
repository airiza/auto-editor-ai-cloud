"""Auto Editor AI Cloud Edition - small authenticated REST wrapper."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

APP_NAME = "Auto Editor AI Cloud Edition"
DATA_DIR = Path(os.getenv("DATA_DIR", "/tmp/auto-editor-ai"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "200")) * 1024 * 1024
JOB_TTL_SECONDS = int(os.getenv("JOB_TTL_HOURS", "12")) * 3600
PROCESS_TIMEOUT = int(os.getenv("PROCESS_TIMEOUT_SECONDS", "1200"))
API_TOKEN = os.getenv("API_TOKEN", "")

app = FastAPI(title=APP_NAME, version="0.2.0", description="Authenticated Auto-Editor video processing API")
jobs: dict[str, dict] = {}
lock = threading.Lock()


def require_token(authorization: Optional[str]) -> None:
    if not API_TOKEN:
        raise HTTPException(status_code=503, detail="Server belum dikonfigurasi: API_TOKEN belum diatur.")
    expected = f"Bearer {API_TOKEN}"
    if authorization != expected:
        raise HTTPException(status_code=401, detail="Token tidak valid.")


def clean_old_jobs() -> None:
    cutoff = time.time() - JOB_TTL_SECONDS
    with lock:
        expired = [jid for jid, job in jobs.items() if job.get("created", 0) < cutoff]
        for jid in expired:
            shutil.rmtree(DATA_DIR / jid, ignore_errors=True)
            jobs.pop(jid, None)


def process_job(job_id: str, method: str, threshold: str, margin: str, export: str) -> None:
    folder = DATA_DIR / job_id
    src = folder / "input" / "uploaded_video"
    out_dir = folder / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / ("edited" + (src.suffix.lower() or ".mp4"))
    args = ["auto-editor", str(src), "--edit", f"{method}:{threshold}", "--margin", margin, "--output", str(output)]
    if export:
        args += ["--export", export]
    with lock:
        jobs[job_id]["status"] = "processing"
        jobs[job_id]["started"] = time.time()
    try:
        if not shutil.which("auto-editor"):
            raise RuntimeError("Auto-Editor CLI tidak tersedia pada image ini.")
        result = subprocess.run(args, capture_output=True, text=True, timeout=PROCESS_TIMEOUT, check=False)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "Auto-Editor gagal.")[-5000:]
            raise RuntimeError(detail)
        if not output.exists():
            # Export formats can produce a sidecar instead of the requested media file.
            candidates = [p for p in out_dir.iterdir() if p.is_file()]
            if not candidates:
                raise RuntimeError("Proses selesai tetapi file hasil tidak ditemukan.")
            output = candidates[0]
        with lock:
            jobs[job_id].update(status="completed", output=str(output), output_name=output.name,
                                log=(result.stdout or "")[-3000:])
    except subprocess.TimeoutExpired:
        with lock:
            jobs[job_id].update(status="failed", error=f"Melewati batas waktu {PROCESS_TIMEOUT} detik.")
    except Exception as exc:
        with lock:
            jobs[job_id].update(status="failed", error=str(exc))


@app.get("/health")
def health():
    return {"ok": True, "service": APP_NAME, "auto_editor_installed": bool(shutil.which("auto-editor"))}


@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse("""<!doctype html><html lang='id'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Auto Editor AI Cloud</title><body style='font:16px system-ui;max-width:720px;margin:40px auto;padding:0 18px'>
<h1>Auto Editor AI Cloud Edition</h1><p>API cloud untuk pemotongan jeda otomatis menggunakan Auto-Editor.</p>
<p>Status layanan: <a href='/health'>health check</a>. Dokumentasi API: <a href='/docs'>/docs</a>.</p>
<p><b>Catatan:</b> layanan gratis menggunakan penyimpanan sementara. Unduh hasil segera setelah proses selesai. Jangan unggah video rahasia atau sensitif.</p>
</body></html>""")


@app.post("/jobs")
async def create_job(
    file: UploadFile = File(...),
    method: str = Form("audio"),
    threshold: str = Form("0.04"),
    margin: str = Form("0.2sec"),
    export: str = Form(""),
    authorization: Optional[str] = Header(default=None),
):
    require_token(authorization)
    clean_old_jobs()
    if method not in {"audio", "motion"}:
        raise HTTPException(400, "method harus audio atau motion.")
    if not threshold or len(threshold) > 32 or any(c in threshold for c in "\r\n;|&"):
        raise HTTPException(400, "threshold tidak valid.")
    if not margin or len(margin) > 40 or any(c in margin for c in "\r\n;|&"):
        raise HTTPException(400, "margin tidak valid.")
    allowed = {"", "premiere", "resolve", "final-cut-pro", "shotcut", "kdenlive", "edl", "clip-sequence"}
    if export not in allowed:
        raise HTTPException(400, "Format export tidak didukung.")
    suffix = Path(file.filename or "video.mp4").suffix.lower()
    if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".mp3", ".wav", ".m4a", ".flac"}:
        raise HTTPException(400, "Ekstensi file tidak didukung.")
    job_id = uuid.uuid4().hex
    folder = DATA_DIR / job_id / "input"
    folder.mkdir(parents=True, exist_ok=False)
    input_path = folder / ("uploaded_video" + suffix)
    total = 0
    try:
        with input_path.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, f"Ukuran unggahan melewati batas {MAX_UPLOAD_BYTES // (1024*1024)} MB.")
                target.write(chunk)
    except Exception:
        shutil.rmtree(DATA_DIR / job_id, ignore_errors=True)
        raise
    finally:
        await file.close()
    with lock:
        jobs[job_id] = {"id": job_id, "status": "queued", "created": time.time(),
                        "input_name": file.filename, "size_bytes": total}
    # Thread avoids tying up the request while the CLI runs. On free hosting a restart may interrupt it.
    threading.Thread(target=process_job, args=(job_id, method, threshold, margin, export), daemon=True).start()
    return {"job_id": job_id, "status": "queued", "status_url": f"/jobs/{job_id}", "download_url": f"/jobs/{job_id}/download"}


@app.get("/jobs/{job_id}")
def get_job(job_id: str, authorization: Optional[str] = Header(default=None)):
    require_token(authorization)
    with lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(404, "Job tidak ditemukan atau server telah restart/masa simpan habis.")
        result = {k: v for k, v in job.items() if k not in {"output"}}
    if job.get("status") == "completed":
        result["download_url"] = f"/jobs/{job_id}/download"
    return result


@app.get("/jobs/{job_id}/download")
def download_job(job_id: str, authorization: Optional[str] = Header(default=None)):
    require_token(authorization)
    with lock:
        job = jobs.get(job_id)
        output = job.get("output") if job else None
    if not output or job.get("status") != "completed":
        raise HTTPException(404, "Hasil belum tersedia atau job tidak ditemukan.")
    path = Path(output)
    if not path.is_file():
        raise HTTPException(410, "File hasil sudah tidak tersedia.")
    return FileResponse(path, filename=job.get("output_name", path.name))
