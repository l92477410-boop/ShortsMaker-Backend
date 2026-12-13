import os
import subprocess
import uuid
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="ShortsMaker AI Video Renderer")

# Izinkan frontend di GitHub Pages mengakses backend ini
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://l92477410-boop.github.io",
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
    start_sec: float
    end_sec: float


@app.get("/")
def health_check():
    return {"status": "ok", "message": "ShortsMaker AI backend with yt-dlp & FFmpeg is ready"}


@app.post("/render-clip")
def render_clip(req: RenderRequest):
    if req.end_sec <= req.start_sec:
        raise HTTPException(status_code=400, detail="end_sec harus lebih besar dari start_sec")

    clip_id = str(uuid.uuid4())[:8]
    source_path = os.path.join(WORK_DIR, f"source_{clip_id}.mp4")
    output_filename = f"shorts_{clip_id}.mp4"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    # 1. Ambil video sumber via yt-dlp (format MP4 terbaik <= 1080p agar proses lebih cepat & stabil)
    yt_cmd = [
        "yt-dlp",
        "-f", "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format", "mp4",
        "--no-playlist",
        "-o", source_path,
        req.video_url,
    ]

    try:
        subprocess.run(yt_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as e:
        raise HTTPException(
            status_code=500,
            detail=f"yt-dlp gagal mengambil video: {e.stderr.decode('utf-8', errors='ignore')[-400:]}",
        )

    # 2. Potong rentang waktu & crop ke rasio 9:16 (1080x1920) via FFmpeg
    vf_filter = "crop=ih*9/16:ih,scale=1080:1920"
    ff_cmd = [
        "ffmpeg",
        "-y",
        "-ss", str(req.start_sec),
        "-to", str(req.end_sec),
        "-i", source_path,
        "-vf", vf_filter,
        "-c:v", "libx264",
        "-crf", "20",
        "-preset", "fast",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        output_path,
    ]

    try:
        subprocess.run(ff_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as e:
        raise HTTPException(
            status_code=500,
            detail=f"FFmpeg gagal memproses klip: {e.stderr.decode('utf-8', errors='ignore')[-400:]}",
        )
    finally:
        if os.path.exists(source_path):
            os.remove(source_path)

    return {
        "status": "success",
        "filename": output_filename,
        "download_url": f"/download/{output_filename}",
    }


@app.get("/download/{filename}")
def download_clip(filename: str):
    safe_name = os.path.basename(filename)
    file_path = os.path.join(OUTPUT_DIR, safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File klip tidak ditemukan")
    return FileResponse(path=file_path, media_type="video/mp4", filename=safe_name)
