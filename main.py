import os
import shutil
import logging
import asyncio
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel
import yt_dlp

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("yt_downloader")

app = FastAPI(title="YouTube Audio Downloader")

DOWNLOAD_DIR = "./downloads"
TARGET_COOKIE_FILE = "/tmp/cookies.txt"

class DownloadRequest(BaseModel):
    url: str

def setup_cookies() -> str | None:
    """
    Looks for YouTube cookies from:
    1. /etc/secrets/www.youtube.com_cookies.txt (Render Secret File with domain name)
    2. /etc/secrets/cookies.txt (Render Secret File default)
    3. Any *.txt file in /etc/secrets/
    4. COOKIES_FILE environment variable path
    5. ./www.youtube.com_cookies.txt or ./cookies.txt
    6. YOUTUBE_COOKIES environment variable string content

    Copies or writes valid non-empty cookies to writable /tmp/cookies.txt and returns path.
    """
    env_cookie_path = os.environ.get("COOKIES_FILE")
    possible_paths = [
        "/etc/secrets/www.youtube.com_cookies.txt",
        "/etc/secrets/cookies.txt",
        env_cookie_path,
        "./www.youtube.com_cookies.txt",
        "./cookies.txt",
    ]

    # Automatically check any txt or cookie file inside Render secrets directory
    if os.path.isdir("/etc/secrets"):
        try:
            for filename in os.listdir("/etc/secrets"):
                full_path = os.path.join("/etc/secrets", filename)
                if full_path not in possible_paths and (filename.endswith(".txt") or "cookie" in filename.lower()):
                    possible_paths.append(full_path)
        except Exception as e:
            logger.warning(f"Failed to scan /etc/secrets directory: {e}")

    for source_path in possible_paths:
        if source_path and os.path.isfile(source_path) and os.path.getsize(source_path) > 0:
            try:
                os.makedirs(os.path.dirname(TARGET_COOKIE_FILE), exist_ok=True)
                shutil.copyfile(source_path, TARGET_COOKIE_FILE)
                logger.info(f"Successfully copied cookies from {source_path} to {TARGET_COOKIE_FILE}")
                return TARGET_COOKIE_FILE
            except Exception as e:
                logger.warning(f"Failed to copy cookie file from {source_path}: {e}")

    cookies_content = os.environ.get("YOUTUBE_COOKIES")
    if cookies_content and cookies_content.strip():
        try:
            os.makedirs(os.path.dirname(TARGET_COOKIE_FILE), exist_ok=True)
            with open(TARGET_COOKIE_FILE, "w", encoding="utf-8") as f:
                f.write(cookies_content.strip())
            return TARGET_COOKIE_FILE
        except Exception as e:
            logger.warning(f"Failed to write YOUTUBE_COOKIES string to file: {e}")

    if os.path.isfile(TARGET_COOKIE_FILE) and os.path.getsize(TARGET_COOKIE_FILE) > 0:
        return TARGET_COOKIE_FILE

    return None

def remove_file(path: str):
    """Background task to remove temporary downloaded file after response is sent."""
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass

def find_downloaded_mp3(ydl, info) -> str:
    """Helper to locate the converted MP3 file from yt_dlp info dictionary."""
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

    return file_path

def log_available_formats(url: str, cookie_path: str | None = None):
    """Performs a dry run format extraction to log all available YouTube formats in server logs."""
    dry_opts = {
        'quiet': True,
        'no_warnings': False,
        'remote_components': ['ejs:github'],
    }
    if cookie_path and os.path.exists(cookie_path) and os.path.getsize(cookie_path) > 0:
        dry_opts['cookiefile'] = cookie_path

    try:
        with yt_dlp.YoutubeDL(dry_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info and 'formats' in info:
                fmt_summary = []
                for f in info['formats']:
                    f_id = f.get('format_id', '?')
                    ext = f.get('ext', '?')
                    vcodec = f.get('vcodec', 'none')
                    acodec = f.get('acodec', 'none')
                    note = f.get('format_note', '')
                    fmt_summary.append(f"[{f_id}] ext={ext} acodec={acodec} vcodec={vcodec} ({note})")

                logger.info(f"Available formats for {url} ({len(info['formats'])} total):\n" + "\n".join(fmt_summary[:25]))
            else:
                logger.warning(f"Dry run extraction for {url} returned no format list.")
    except Exception as dry_e:
        logger.error(f"Dry run format check failed for {url}: {dry_e}")

def process_download_sync(url: str) -> str:
    """Executes yt-dlp download and FFmpeg audio conversion in a background thread pool."""
    ydl_opts = {
        'format': 'bestaudio[abr<=128]/bestaudio[ext=m4a]/bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '128',
        }],
        'postprocessor_args': {
            'FFmpegExtractAudio': ['-q:a', '5', '-b:a', '128k']
        },
        'outtmpl': os.path.join(DOWNLOAD_DIR, '%(title)s.%(ext)s'),
        'restrictfilenames': True,
        'noplaylist': True,
        'writethumbnails': False,
        'writesubtitles': False,
        'writeannotations': False,
        'writeinfojson': False,
        'sleep_interval': 2,
        'max_sleep_interval': 5,
        'quiet': True,
        'no_warnings': True,
        'remote_components': ['ejs:github'],
    }

    # Attach cookiefile if cookie file exists or was created
    cookie_path = setup_cookies()
    if cookie_path and os.path.exists(cookie_path) and os.path.getsize(cookie_path) > 0:
        ydl_opts['cookiefile'] = cookie_path

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return find_downloaded_mp3(ydl, info)

    except yt_dlp.utils.DownloadError as e:
        err_msg = str(e)
        logger.warning(f"Primary yt-dlp download attempt failed for {url}: {err_msg}")

        # Check for format error or bot/cookie authentication error
        is_format_error = "format" in err_msg.lower() or "requested format" in err_msg.lower()
        is_bot_error = "sign in" in err_msg.lower() or "bot" in err_msg.lower() or "confirm" in err_msg.lower()

        if is_format_error or is_bot_error or 'cookiefile' in ydl_opts:
            logger.info("Executing fallback retry attempt without cookiefile restriction and with broader format selection...")
            log_available_formats(url, cookie_path=None)

            fallback_opts = ydl_opts.copy()
            fallback_opts.pop('cookiefile', None)
            fallback_opts['format'] = 'bestaudio/best'

            try:
                with yt_dlp.YoutubeDL(fallback_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    return find_downloaded_mp3(ydl, info)
            except Exception as retry_err1:
                logger.warning(f"Fallback attempt 1 failed ({retry_err1}), attempting final fallback with format 'best'...")
                fallback_opts['format'] = 'best'
                try:
                    with yt_dlp.YoutubeDL(fallback_opts) as ydl:
                        info = ydl.extract_info(url, download=True)
                        return find_downloaded_mp3(ydl, info)
                except Exception as final_err:
                    logger.error(f"Final fallback yt-dlp download retry failed for {url}: {final_err}")
                    clean_msg = str(final_err).replace("ERROR:", "").replace("[youtube]", "").strip()
                    raise HTTPException(
                        status_code=400,
                        detail=f"Download failed: {clean_msg}. YouTube cookies may need to be refreshed."
                    )
        else:
            clean_msg = err_msg.replace("ERROR:", "").replace("[youtube]", "").strip()
            raise HTTPException(status_code=400, detail=f"Download failed: {clean_msg}")

    except yt_dlp.utils.ExtractorError as e:
        logger.error(f"yt-dlp ExtractorError for {url}: {e}")
        msg = str(e).replace("ERROR:", "").replace("[youtube]", "").strip()
        raise HTTPException(status_code=400, detail=f"Extraction failed: {msg}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error downloading {url}: {e}")
        raise HTTPException(status_code=400, detail=f"An error occurred while downloading: {str(e)}")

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

    file_path = await asyncio.to_thread(process_download_sync, url)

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
