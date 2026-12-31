# Zyne Clipper

Android-first AI auto clipper. Flutter is the Android client; FastAPI runs AI analysis and FFmpeg rendering on a server.

## Repository
- `app/`: Flutter Android app source.
- `backend/`: FastAPI API, OpenAI transcription/highlight selection, FFmpeg rendering.
- `.github/workflows/android.yml`: GitHub Actions APK build.

## MVP features
- Upload a local MP4/MOV/MKV/WEBM/M4V video.
- Server transcribes audio with OpenAI `gpt-transcribe`.
- OpenAI `gpt-4.1-mini` selects up to 3 highlight segments.
- FFmpeg exports portrait 9:16 MP4 clips.
- App polls job status and downloads the first generated clip.

## YouTube links
The app must not download or cache YouTube audiovisual content through the YouTube API. For videos hosted on YouTube, use the URL only as a reference and upload the original source file that you own or are authorized to process. See YouTube API Developer Policies.

## Backend deployment
The backend needs a persistent disk and enough RAM/CPU for FFmpeg. Configure environment variables from `backend/.env.example`. Never put `OPENAI_API_KEY` in the APK or GitHub source.

Run locally:
```bash
cd backend
pip install -r requirements.txt
export OPENAI_API_KEY="..."
export ZYNE_API_KEY="..."
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Android APK
Open Actions → Build Android APK → Run workflow. Download artifact `zyne-clipper-release`. Set the deployed API base URL and the separate Zyne API key in app settings.

## MVP limits
- Maximum input duration defaults to 15 minutes.
- Up to 3 clips per job.
- Center-crop 9:16; face tracking and burned-in captions are not included yet.
- Job state is in memory; deploy a single backend instance for this prototype.
- Use only videos you own or have permission to process.

Third-party dependencies retain their respective licenses.
