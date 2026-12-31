import json, os, re, shutil, subprocess, uuid
from pathlib import Path
from urllib.parse import urlparse
from typing import Any
from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from openai import OpenAI

ROOT = Path(os.getenv("DATA_DIR", "/data"))
UPLOADS, OUTPUTS, TEMP = ROOT / "uploads", ROOT / "outputs", ROOT / "temp"
for folder in (UPLOADS, OUTPUTS, TEMP):
    folder.mkdir(parents=True, exist_ok=True)

MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(1024 * 1024 * 1024)))
MAX_DURATION = int(os.getenv("MAX_DURATION_SECONDS", "900"))
API_KEY = os.getenv("ZYNE_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
TRANSCRIBE_MODEL = os.getenv("OPENAI_TRANSCRIBE_MODEL", "gpt-transcribe")
TEXT_MODEL = os.getenv("OPENAI_TEXT_MODEL", "gpt-4.1-mini")
CHUNK_SECONDS = 30
JOBS: dict[str, dict[str, Any]] = {}

app = FastAPI(title="Zyne Clipper API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

def authorize(key: str | None):
    if not API_KEY:
        raise HTTPException(status_code=503, detail="Server API key is not configured.")
    if key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

def run(cmd: list[str], timeout: int = 3600) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError((p.stderr or "Media command failed")[-1800:])
    return p.stdout.strip()

def duration_of(path: Path) -> float:
    return float(run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ], timeout=60))

def transcribe_chunks(source: Path, job: dict):
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY belum dipasang di server.")
    client = OpenAI(api_key=OPENAI_API_KEY)
    total = duration_of(source)
    if total <= 0 or total > MAX_DURATION:
        raise RuntimeError(f"Durasi video harus 1 sampai {MAX_DURATION // 60} menit.")
    chunks = []
    count = int((total + CHUNK_SECONDS - 1) // CHUNK_SECONDS)
    for i in range(count):
        start = i * CHUNK_SECONDS
        length = min(CHUNK_SECONDS, total - start)
        audio = TEMP / f"{job['id']}_{i}.mp3"
        job.update(message=f"Transkripsi AI: bagian {i + 1}/{count}…")
        run([
            "ffmpeg", "-y", "-ss", str(start), "-i", str(source), "-t", str(length),
            "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(audio)
        ], timeout=180)
        try:
            with audio.open("rb") as f:
                result = client.audio.transcriptions.create(
                    model=TRANSCRIBE_MODEL,
                    file=f,
                    response_format="text"
                )
            text = str(result).strip()
        finally:
            audio.unlink(missing_ok=True)
        if text:
            chunks.append({
                "index": i,
                "start": round(start, 2),
                "end": round(start + length, 2),
                "text": text[:2500]
            })
    return total, chunks

def choose_highlights(chunks: list[dict], job: dict):
    if not chunks:
        return []
    client = OpenAI(api_key=OPENAI_API_KEY)
    compact = [{"index": c["index"], "start": c["start"], "end": c["end"], "transcript": c["text"]} for c in chunks]
    job.update(message="AI sedang memilih momen terbaik…")
    response = client.chat.completions.create(
        model=TEXT_MODEL,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an editor selecting engaging short-form video moments. "
                    "Return JSON only: {\"clips\":[{\"index\":integer,\"reason\":string,\"score\":integer}]}. "
                    "Select at most 3 distinct chunks. Prefer complete thoughts, useful tips, "
                    "surprising statements, humor, strong reactions, or clear story moments. "
                    "Avoid intros, silence, repetition, and incomplete sentences. Do not invent content."
                )
            },
            {"role": "user", "content": json.dumps(compact, ensure_ascii=False)}
        ],
        temperature=0.2
    )
    data = json.loads(response.choices[0].message.content or "{}")
    by_index = {c["index"]: c for c in chunks}
    selected = []
    for item in data.get("clips", [])[:3]:
        try:
            chunk = by_index[int(item["index"])]
            selected.append({
                **chunk,
                "reason": str(item.get("reason", "AI highlight"))[:180],
                "score": max(0, min(100, int(item.get("score", 70))))
            })
        except (KeyError, TypeError, ValueError):
            continue
    if not selected:
        selected = sorted(chunks, key=lambda c: len(c["text"]), reverse=True)[:min(3, len(chunks))]
    return sorted(selected, key=lambda c: c["start"])

def process_job(job_id: str, source: Path):
    job = JOBS[job_id]
    try:
        job.update(status="processing", message="Mengecek video…")
        total, chunks = transcribe_chunks(source, job)
        selected = choose_highlights(chunks, job)
        if not selected:
            raise RuntimeError("Tidak ada percakapan yang cukup jelas untuk dipotong.")
        results = []
        for i, clip in enumerate(selected, 1):
            job.update(message=f"Mengekspor klip {i}/{len(selected)}…")
            # A small lead-in/out keeps the selected spoken moment from feeling abrupt.
            start = max(0.0, float(clip["start"]) - 2.0)
            end = min(total, float(clip["end"]) + 2.0)
            out = OUTPUTS / f"{job_id}_{i}.mp4"
            vf = "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280"
            run([
                "ffmpeg", "-y", "-ss", f"{start:.3f}", "-i", str(source),
                "-t", f"{end - start:.3f}", "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)
            ], timeout=1800)
            results.append({
                "name": out.name,
                "url": f"/files/{out.name}",
                "start": round(start, 2),
                "end": round(end, 2),
                "score": clip.get("score", 70),
                "reason": clip.get("reason", "AI highlight"),
                "transcript": clip.get("text", "")
            })
        job.update(
            status="completed",
            message=f"Selesai: {len(results)} klip berhasil dibuat.",
            clips=results,
            download_url=results[0]["url"]
        )
    except Exception as exc:
        job.update(status="failed", message=f"Pemrosesan gagal: {str(exc)[:700]}")
    finally:
        source.unlink(missing_ok=True)

@app.get("/health")
def health():
    return {"status": "ok", "service": "Zyne Clipper API", "version": "0.2.0"}

@app.post("/jobs")
async def create_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    source_url: str | None = Form(default=None),
    x_api_key: str | None = Header(default=None)
):
    authorize(x_api_key)
    if source_url:
        parsed = urlparse(source_url.strip())
        allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"}
        if parsed.scheme != "https" or parsed.hostname not in allowed_hosts:
            raise HTTPException(status_code=400, detail="Masukkan tautan YouTube HTTPS yang valid.")
        source_url = source_url.strip()[:500]
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".mp4", ".mov", ".mkv", ".webm", ".m4v"}:
        raise HTTPException(status_code=415, detail="Format video tidak didukung.")
    job_id = uuid.uuid4().hex
    target = UPLOADS / f"{job_id}{suffix}"
    size = 0
    try:
        with target.open("wb") as dest:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="Ukuran video terlalu besar.")
                dest.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    JOBS[job_id] = {"id": job_id, "status": "queued", "message": "Video diterima; antrean dimulai.", "source_url": source_url}
    background_tasks.add_task(process_job, job_id, target)
    return JOBS[job_id]

@app.get("/jobs/{job_id}")
def get_job(job_id: str, x_api_key: str | None = Header(default=None)):
    authorize(x_api_key)
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
    return JOBS[job_id]

@app.get("/files/{filename}")
def get_file(filename: str, x_api_key: str | None = Header(default=None)):
    authorize(x_api_key)
    path = (OUTPUTS / Path(filename).name).resolve()
    if path.parent != OUTPUTS.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="File tidak ditemukan.")
    return FileResponse(path, media_type="video/mp4", filename=path.name)
