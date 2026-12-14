import os
import subprocess
import uuid
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="ShortsMaker AI Video Renderer")

# Izinkan frontend di GitHub Pages mengakses backend ini
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://192477410-boop.github.io",
        "http://localhost:3000",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

WORK_DIR = "work_files"
OUTPUT_DIR = "rendered_clips"
os.makedirs(WORK_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)


class RenderRequest(BaseModel):
    video_url: str
    start_sec: float = 0.0
    end_sec: float = 30.0
    topic: Optional[str] = None
    angle: Optional[str] = None
    duration_target: Optional[str] = None


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "message": "ShortsMaker AI backend with yt-dlp & ffmpeg is ready",
    }


@app.post("/render-clip")
def render_clip(req: RenderRequest):
    if req.start_sec < 0:
        raise HTTPException(
            status_code=400, detail="start_sec tidak boleh kurang dari 0"
        )
    if req.end_sec <= req.start_sec:
        raise HTTPException(
            status_code=400, detail="end_sec harus lebih besar dari start_sec"
        )
    if (req.end_sec - req.start_sec) > 120:
        raise HTTPException(
            status_code=400, detail="Durasi klip maksimal 120 detik per permintaan"
        )

    clip_id = str(uuid.uuid4())[:8]
    source_path = os.path.join(WORK_DIR, f"source_{clip_id}.mp4")
    output_filename = f"shorts_{clip_id}.mp4"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    # 1. Ambil video sumber via yt-dlp dengan runtime JavaScript Deno
    yt_cmd = [
        "yt-dlp",
        "--js-runtimes",
        "deno",
        "-f",
        "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format",
        "mp4",
        "--no-playlist",
        "-o",
        source_path,
        req.video_url,
    ]

    # 2. Potong rentang waktu & crop ke rasio 9:16 (1080x1920) via FFmpeg
    vf_filter = "crop=ih*9/16:ih,scale=1080:1920"
    ff_cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        str(req.start_sec),
        "-to",
        str(req.end_sec),
        "-i",
        source_path,
        "-vf",
        vf_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        output_path,
    ]

    try:
        try:
            subprocess.run(
                yt_cmd,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(
                status_code=504,
                detail="Proses unduh video melewati batas waktu (timeout)",
            )
        except subprocess.CalledProcessError as e:
            err_msg = e.stderr.decode("utf-8", errors="ignore")[-600:]
            raise HTTPException(
                status_code=500,
                detail=f"yt-dlp gagal mengambil video: {err_msg}",
            )

        if not os.path.exists(source_path):
            raise HTTPException(
                status_code=500,
                detail="File sumber video tidak ditemukan setelah unduhan",
            )

        try:
            subprocess.run(
                ff_cmd,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(
                status_code=504,
                detail="Proses render FFmpeg melewati batas waktu (timeout)",
            )
        except subprocess.CalledProcessError as e:
            err_msg = e.stderr.decode("utf-8", errors="ignore")[-600:]
            raise HTTPException(
                status_code=500,
                detail=f"FFmpeg gagal memproses klip: {err_msg}",
            )

        if not os.path.exists(output_path):
            raise HTTPException(
                status_code=500,
                detail="File hasil render tidak ditemukan",
            )

        return FileResponse(
            path=output_path,
            media_type="video/mp4",
            filename=output_filename,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Terjadi kesalahan tak terduga pada server: {str(e)}",
        )
    finally:
        if os.path.exists(source_path):
            try:
                os.remove(source_path)
            except OSError:
                pass
