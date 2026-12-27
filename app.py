
import os, uuid, asyncio, subprocess, shutil
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests

ROOT = Path(__file__).parent
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

PIXABAY_KEY = os.getenv("PIXABAY_API_KEY", "")
PIXABAY_URL = "https://pixabay.com/api/videos/"

app = FastAPI(title="AI Video Studio")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

class GenerateRequest(BaseModel):
    script: str
    title: str = "My video"
    voice: str = "en-US-GuyNeural"
    orientation: str = "portrait"
    footage_queries: list[str] = []

def pixabay_search(query, per_page=8):
    if not PIXABAY_KEY:
        raise HTTPException(400, "Pixabay API key is not configured on Render.")

    try:
        response = requests.get(
            PIXABAY_URL,
            params={
                "key": PIXABAY_KEY,
                "q": query[:100],
                "per_page": per_page,
                "safesearch": "true"
            },
            timeout=30
        )
        response.raise_for_status()
        return response.json().get("hits", [])
    except requests.RequestException:
        raise HTTPException(502, "Pixabay search failed. Please try again.")

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "static" / "index.html").read_text()

@app.get("/api/voices")
def voices():
    return [
        {"id":"en-US-GuyNeural","name":"Guy — US male"},
        {"id":"en-US-ChristopherNeural","name":"Christopher — US male"},
        {"id":"en-US-JennyNeural","name":"Jenny — US female"},
        {"id":"en-GB-RyanNeural","name":"Ryan — UK male"},
        {"id":"en-GB-SoniaNeural","name":"Sonia — UK female"},
        {"id":"en-NG-AbeoNeural","name":"Abeo — Nigerian English male"},
        {"id":"en-NG-EzinneNeural","name":"Ezinne — Nigerian English female"}
    ]

@app.get("/api/search")
def search(q: str):
    hits = pixabay_search(q)

    results = []
    for video in hits:
        sizes = video.get("videos", {})
        choices = [
            sizes.get("medium"),
            sizes.get("small"),
            sizes.get("large"),
            sizes.get("tiny")
        ]

        usable = [v for v in choices if v and v.get("url")]

        if usable:
            clip = usable[0]
            results.append({
                "id": video["id"],
                "url": clip["url"],
                "duration": video.get("duration", 0),
                "width": clip.get("width"),
                "height": clip.get("height"),
                "photographer": video.get("user", "Pixabay creator"),
                "page": video.get("pageURL", "")
            })

    return results

@app.post("/api/generate")
async def generate(req: GenerateRequest):
    if not shutil.which("ffmpeg"):
        raise HTTPException(500, "FFmpeg is not installed on the server.")

    if not req.script.strip():
        raise HTTPException(400, "Paste a script first.")

    try:
        import edge_tts
    except ImportError:
        raise HTTPException(500, "Text-to-speech package is missing.")

    job = uuid.uuid4().hex[:10]
    work = OUT / job
    work.mkdir()

    try:
        audio = work / "narration.mp3"
        communicate = edge_tts.Communicate(req.script, req.voice)
        await communicate.save(str(audio))

        queries = req.footage_queries or [req.title]
        clips = []

        for i, query in enumerate(queries[:12]):
            hits = pixabay_search(query, per_page=5)

            if not hits:
                continue

            video = hits[i % len(hits)]
            sizes = video.get("videos", {})

            target_ratio = 9 / 16 if req.orientation == "portrait" else 16 / 9

            choices = [
                v for v in sizes.values()
                if v and v.get("url") and v.get("width") and v.get("height")
            ]

            if not choices:
                continue

            selected = min(
                choices,
                key=lambda v: abs((v["width"] / v["height"]) - target_ratio)
            )

            path = work / f"clip{i}.mp4"

            with requests.get(selected["url"], stream=True, timeout=90) as dl:
                dl.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in dl.iter_content(1024 * 1024):
                        if chunk:
                            f.write(chunk)

            clips.append(path)

        if not clips:
            raise HTTPException(404, "No stock clips found. Try broader footage keywords.")

        w, h = (720, 1280) if req.orientation == "portrait" else (1280, 720)
        normalized = []

        for i, clip in enumerate(clips):
            target = work / f"norm{i}.mp4"
            vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=25,setsar=1"

            subprocess.run([
                "ffmpeg", "-y", "-i", str(clip), "-t", "8",
                "-vf", vf, "-an", "-c:v", "libx264",
                "-preset", "veryfast", "-pix_fmt", "yuv420p",
                str(target)
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            normalized.append(target)

        listing = work / "clips.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in normalized))

        joined = work / "joined.mp4"

        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(listing), "-c", "copy", str(joined)
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        output = work / "final.mp4"

        subprocess.run([
            "ffmpeg", "-y", "-stream_loop", "-1",
            "-i", str(joined), "-i", str(audio),
            "-map", "0:v:0", "-map", "1:a:0",
            "-shortest", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", str(output)
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        return {
            "job": job,
            "download": f"/api/download/{job}",
            "message": "Video created"
        }

    except HTTPException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(500, f"Video creation failed: {str(e)[:240]}")

@app.get("/api/download/{job}")
def download(job: str):
    path = OUT / job / "final.mp4"
    if not path.exists():
        raise HTTPException(404, "Video not found")
    return FileResponse(path, media_type="video/mp4", filename="ai-video.mp4")
