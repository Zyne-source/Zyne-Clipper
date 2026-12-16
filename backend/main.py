import os, re, uuid, shutil, subprocess
from pathlib import Path
from typing import Any
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from faster_whisper import WhisperModel

ROOT = Path(os.getenv("DATA_DIR", "/data"))
UPLOADS = ROOT / "uploads"
OUTPUTS = ROOT / "outputs"
UPLOADS.mkdir(parents=True, exist_ok=True)
OUTPUTS.mkdir(parents=True, exist_ok=True)
MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(1024 * 1024 * 1024)))
API_KEY = os.getenv("ZYNE_API_KEY", "")
MODEL_SIZE = os.getenv("WHISPER_MODEL", "small")
JOBS: dict[str, dict[str, Any]] = {}
app = FastAPI(title="Zyne Clipper API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","), allow_methods=["GET", "POST"], allow_headers=["*"])

def authorize(key: str | None):
    if API_KEY and key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

def run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60 * 60)
    if p.returncode:
        raise RuntimeError((p.stderr or "Media command failed")[-1800:])
    return p.stdout.strip()

def duration_of(path: Path) -> float:
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)]))

def make_srt(segments, start: float, end: float, target: Path):
    def stamp(value):
        ms = max(0, int(value * 1000))
        h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"
    lines=[]; n=1
    for seg in segments:
        a=max(float(seg.start), start); b=min(float(seg.end), end)
        txt=re.sub(r"\s+", " ", seg.text).strip()
        if b>a and txt:
            lines += [str(n), f"{stamp(a-start)} --> {stamp(b-start)}", txt, ""]
            n += 1
    target.write_text("\n".join(lines), encoding="utf-8")

def process_job(job_id: str, source: Path):
    job=JOBS[job_id]
    try:
        job.update(status="processing", message="Menganalisis audio dan mencari highlight…")
        model=WhisperModel(MODEL_SIZE, device=os.getenv("WHISPER_DEVICE","cpu"), compute_type=os.getenv("WHISPER_COMPUTE_TYPE","int8"))
        segments, info=model.transcribe(str(source), beam_size=1, vad_filter=True)
        segments=list(segments)
        total=duration_of(source)
        candidates=[]
        for seg in segments:
            text=seg.text.strip()
            words=len(text.split())
            span=float(seg.end)-float(seg.start)
            if words >= 4 and span >= 2:
                keywords=("ternyata","akhirnya","wow","gila","hebat","menang","kalah","penting","rahasia","because","finally","amazing","secret","win","lost","incredible")
                bonus=sum(1 for w in keywords if w in text.lower())
                score=(min(words,30)*0.04)+(min(span,12)*0.12)+bonus*0.7+max(0.0,1.0-float(seg.avg_logprob)*-1)*0.1
                candidates.append((score,max(0.0,float(seg.start)-8),min(total,float(seg.end)+12)))
        if not candidates:
            candidates=[(1.0,0.0,min(total,30.0))]
        candidates.sort(key=lambda x:x[0], reverse=True)
        chosen=[]
        for score,start,end in candidates:
            start=max(0.0,start); end=min(total,end)
            if end-start < 8: continue
            if all(end < a or start > b for _,a,b in chosen):
                chosen.append((score,start,end))
            if len(chosen)>=3: break
        if not chosen: chosen=[(1.0,0.0,min(total,30.0))]
        chosen.sort(key=lambda x:x[1])
        results=[]
        for i,(_,start,end) in enumerate(chosen,1):
            job.update(message=f"Mengekspor clip {i}/{len(chosen)}…")
            out=OUTPUTS / f"{job_id}_{i}.mp4"
            # Center-crop to portrait 9:16. Server-side FFmpeg keeps the phone lightweight.
            vf="scale='if(gte(iw/ih,9/16),-2,720)':'if(gte(iw/ih,9/16),1280,-2)',crop=720:1280"
            run(["ffmpeg","-y","-ss",f"{start:.3f}","-i",str(source),"-t",f"{end-start:.3f}","-vf",vf,"-c:v","libx264","-preset","veryfast","-crf","23","-c:a","aac","-b:a","128k","-movflags","+faststart",str(out)])
            results.append({"name":out.name,"url":f"/files/{out.name}","start":round(start,2),"end":round(end,2)})
        job.update(status="completed",message=f"Selesai: {len(results)} clip dibuat.",clips=results,download_url=results[0]["url"])
    except Exception as exc:
        job.update(status="failed",message=f"Pemrosesan gagal: {str(exc)[:700]}")
    finally:
        try: source.unlink(missing_ok=True)
        except Exception: pass

@app.get("/health")
def health():
    return {"status":"ok","service":"Zyne Clipper API"}

@app.post("/jobs")
async def create_job(background_tasks: BackgroundTasks, file: UploadFile = File(...), x_api_key: str | None = Header(default=None)):
    authorize(x_api_key)
    suffix=Path(file.filename or "").suffix.lower()
    if suffix not in {".mp4",".mov",".mkv",".webm",".m4v"}:
        raise HTTPException(status_code=415,detail="Unsupported video format")
    job_id=uuid.uuid4().hex
    target=UPLOADS / f"{job_id}{suffix}"
    size=0
    try:
        with target.open("wb") as dest:
            while chunk:=await file.read(1024*1024):
                size += len(chunk)
                if size > MAX_BYTES: raise HTTPException(status_code=413,detail="Video is too large")
                dest.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    JOBS[job_id]={"id":job_id,"status":"queued","message":"Video diterima; antrean dimulai."}
    background_tasks.add_task(process_job,job_id,target)
    return JOBS[job_id]

@app.get("/jobs/{job_id}")
def get_job(job_id: str, x_api_key: str | None = Header(default=None)):
    authorize(x_api_key)
    if job_id not in JOBS: raise HTTPException(status_code=404,detail="Job not found")
    return JOBS[job_id]

@app.get("/files/{filename}")
def get_file(filename: str, x_api_key: str | None = Header(default=None)):
    authorize(x_api_key)
    path=(OUTPUTS / Path(filename).name).resolve()
    if path.parent != OUTPUTS.resolve() or not path.is_file(): raise HTTPException(status_code=404,detail="File not found")
    return FileResponse(path,media_type="video/mp4",filename=path.name)
