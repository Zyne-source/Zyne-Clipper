# Zyne Clipper

Android client with a separate server-side video processing API. AI inference and FFmpeg rendering run on the server, not on the phone.

## Layout
- app/: Flutter application source template.
- backend/: FastAPI processing service (to be added).
- .github/workflows/android.yml: cloud Android APK build.

## Build APK
Push to main or run Actions → Build Android APK → Run workflow. The APK is uploaded as artifact zyne-clipper-release.

## Backend
The Android app requires a separately deployed API. Configure its base URL and optional API key in app settings. Heavy processing needs a server with sufficient RAM and disk.

## MVP scope
Local video upload, server-side transcription/highlight selection, FFmpeg clip rendering, job status and MP4 download are the planned first milestone. Portrait center-crop is planned; face tracking, YouTube integration and production queue/storage are not included in this first Android build.

Original project code is intended to use the MIT License. Third-party dependencies retain their own licenses.