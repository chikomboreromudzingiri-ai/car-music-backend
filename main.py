import os
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel
import yt_dlp

app = FastAPI(title="YouTube Audio Downloader")

DOWNLOAD_DIR = "./downloads"
COOKIE_FILE_PATH = "/tmp/cookies.txt"

class DownloadRequest(BaseModel):
    url: str

def setup_cookies() -> str | None:
    """Writes YOUTUBE_COOKIES environment variable content to /tmp/cookies.txt if present."""
    cookies_content = os.environ.get("YOUTUBE_COOKIES")
    if cookies_content and cookies_content.strip():
        try:
            os.makedirs(os.path.dirname(COOKIE_FILE_PATH), exist_ok=True)
            with open(COOKIE_FILE_PATH, "w", encoding="utf-8") as f:
                f.write(cookies_content.strip())
            return COOKIE_FILE_PATH
        except Exception as e:
            print(f"Warning: Failed to write cookie file: {e}")
            return None
    elif os.path.exists(COOKIE_FILE_PATH):
        return COOKIE_FILE_PATH
    return None

def remove_file(path: str):
    """Background task to remove temporary downloaded file after response is sent."""
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass

@app.get("/health")
async def health_check():
    """Health check endpoint to verify server is running."""
    return {"status": "ok"}

@app.post("/download")
async def download_audio(request: DownloadRequest, background_tasks: BackgroundTasks):
    url = request.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)

    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': os.path.join(DOWNLOAD_DIR, '%(title)s.%(ext)s'),
        'restrictfilenames': True,
        'noplaylist': True,
        'quiet': True,
        'no_warnings': True,
    }

    # Attach cookiefile if YOUTUBE_COOKIES environment variable or cookie file exists
    cookie_path = setup_cookies()
    if cookie_path and os.path.exists(cookie_path):
        ydl_opts['cookiefile'] = cookie_path

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info is None:
                raise HTTPException(
                    status_code=400,
                    detail="Failed to extract video information. The video may be private or unavailable."
                )

            file_path = None
            # Check requested_downloads first for the converted file path
            if 'requested_downloads' in info and info['requested_downloads']:
                for download in info['requested_downloads']:
                    fp = download.get('filepath')
                    if fp and os.path.exists(fp):
                        file_path = fp
                        break

            # Fallback to pre-postprocessor filename with .mp3 extension
            if not file_path or not os.path.exists(file_path):
                base_filepath = ydl.prepare_filename(info)
                mp3_filepath = os.path.splitext(base_filepath)[0] + ".mp3"
                if os.path.exists(mp3_filepath):
                    file_path = mp3_filepath

            if not file_path or not os.path.exists(file_path):
                raise HTTPException(
                    status_code=400,
                    detail="Downloaded MP3 file was not found on server."
                )

    except yt_dlp.utils.DownloadError as e:
        msg = str(e).replace("ERROR:", "").replace("[youtube]", "").strip()
        raise HTTPException(status_code=400, detail=f"Download failed: {msg}")
    except yt_dlp.utils.ExtractorError as e:
        msg = str(e).replace("ERROR:", "").replace("[youtube]", "").strip()
        raise HTTPException(status_code=400, detail=f"Extraction failed: {msg}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"An error occurred while downloading: {str(e)}")

    filename = os.path.basename(file_path)
    background_tasks.add_task(remove_file, file_path)

    return FileResponse(
        path=file_path,
        media_type="audio/mpeg",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        background=background_tasks,
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
