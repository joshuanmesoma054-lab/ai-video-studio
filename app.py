import os, uuid, asyncio, subprocess, shutil
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import requests

ROOT = Path(__file__).parent
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
PEXELS_KEY = os.getenv("PEXELS_API_KEY", "")
app = FastAPI(title="AI Video Studio")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

class GenerateRequest(BaseModel):
    script: str
    title: str = "My video"
    voice: str = "en-US-GuyNeural"
    orientation: str = "portrait"
    footage_queries: list[str] = []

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
def search(q: str, x_pexels_key: str = Header(default="")):
    api_key = x_pexels_key or PEXELS_KEY
    if not api_key:
        raise HTTPException(400, "Add your free Pexels API key in the app settings first.")
    r = requests.get("https://api.pexels.com/videos/search",
        headers={"Authorization": api_key},
        params={"query": q, "per_page": 8, "orientation": "portrait"}, timeout=30)
    if r.status_code != 200:
        raise HTTPException(r.status_code, "Pexels search failed. Check your API key.")
    data = r.json()
    results = []
    for v in data.get("videos", []):
        choices = sorted(v.get("video_files", []), key=lambda x: (x.get("width",0)*x.get("height",0)))
        usable = [x for x in choices if x.get("link") and x.get("file_type") == "video/mp4"]
        if usable:
            f = usable[0]
            results.append({"id":v["id"], "url":f["link"], "duration":v.get("duration",0),
                            "width":f.get("width"), "height":f.get("height"),
                            "photographer":v.get("user",{}).get("name","Pexels creator"),
                            "page":v.get("url","")})
    return results

@app.post("/api/generate")
async def generate(req: GenerateRequest, x_pexels_key: str = Header(default="")):
    api_key = x_pexels_key or PEXELS_KEY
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
        if not api_key:
            raise HTTPException(400, "Add your free Pexels API key in app settings.")
        clips = []
        for i, query in enumerate(queries[:12]):
            r = requests.get("https://api.pexels.com/videos/search",
                headers={"Authorization": api_key},
                params={"query":query,"per_page":5,"orientation":req.orientation},timeout=30)
            r.raise_for_status()
            vids = r.json().get("videos", [])
            if not vids:
                continue
            v = vids[i % len(vids)]
            mp4s = [x for x in v.get("video_files",[]) if x.get("file_type")=="video/mp4" and x.get("link")]
            if not mp4s:
                continue
            mp4s.sort(key=lambda x: abs((x.get("width",720)) - (720 if req.orientation=="portrait" else 1280)))
            path = work / f"clip{i}.mp4"
            with requests.get(mp4s[0]["link"],stream=True,timeout=90) as dl:
                dl.raise_for_status()
                with open(path,"wb") as f:
                    for chunk in dl.iter_content(1024*1024):
                        if chunk: f.write(chunk)
            clips.append(path)
        if not clips:
            raise HTTPException(404, "No stock clips found. Try broader footage keywords.")
        # Create normalized segments, then concatenate and trim to narration length.
        w,h = (720,1280) if req.orientation=="portrait" else (1280,720)
        normalized=[]
        for i, clip in enumerate(clips):
            target = work / f"norm{i}.mp4"
            vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps=25,setsar=1"
            subprocess.run(["ffmpeg","-y","-i",str(clip),"-t","8","-vf",vf,
                "-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p",str(target)],
                check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            normalized.append(target)
        listing=work/"clips.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in normalized))
        joined=work/"joined.mp4"
        subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(listing),
            "-c","copy",str(joined)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        output=work/"final.mp4"
        subprocess.run(["ffmpeg","-y","-stream_loop","-1","-i",str(joined),"-i",str(audio),"-map","0:v:0","-map","1:a:0",
            "-shortest","-c:v","copy","-c:a","aac","-b:a","160k","-movflags","+faststart",str(output)],
            check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        return {"job":job,"download":f"/api/download/{job}","message":"Video created"}
    except HTTPException:
        shutil.rmtree(work,ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(work,ignore_errors=True)
        raise HTTPException(500, f"Video creation failed: {str(e)[:240]}")

@app.get("/api/download/{job}")
def download(job: str):
    path=OUT/job/"final.mp4"
    if not path.exists(): raise HTTPException(404,"Video not found")
    return FileResponse(path,media_type="video/mp4",filename="ai-video.mp4")
