# Car USB Music

A lightweight Android companion app and FastAPI audio extraction backend built to turn shared YouTube tracks into clean, playable `.mp3` files ready for a car stereo USB drive.

## How It Works
1. **Share from YouTube:** Tap **Share** on any track in the YouTube Android app and select **Car USB Music**.
2. **Convert & Compress:** The FastAPI backend uses `yt-dlp` and `ffmpeg` to extract and compress the audio into a car-friendly `.mp3` file.
3. **Save Locally for USB Transfer:** The app saves the `.mp3` directly into `Music/CarUSB` on your phone with built-in playback preview, storage tracking, and manual USB export readiness.

## Features
- **One-Tap Share Receiver (`ACTION_SEND`):** Send links straight from YouTube without copying and pasting URLs.
- **Car-Ready MP3 Output:** Automatic audio extraction and MP3 encoding via `yt-dlp` + `ffmpeg`.
- **Smart Server Wake & Conversion States:** Detects cold starts vs. warm backend sessions with clear progress feedback.
- **Local Library & Mini-Player:** Preview downloaded tracks, check file sizes, and manage your `Music/CarUSB` folder before copying files to a flash drive.

## Tech Stack
- **Android App:** Kotlin, Jetpack Compose, Material 3
- **Backend API:** Python, FastAPI, `yt-dlp`, `ffmpeg`, Docker (deployed on Render)

## Disclaimer
Intended for personal offline listening and archival of audio you have the right to download. Respect YouTube's Terms of Service and copyright laws.
