# AI Video Studio — starter project

A phone-friendly web app that turns a script into narrated MP4 video with stock footage from Pexels.

## What works
- Mobile-friendly browser interface
- Pexels video search and clip previews
- Text-to-speech narration with Edge TTS voices
- Vertical (9:16) and landscape (16:9) MP4 rendering
- FFmpeg assembly and MP4 download

## Before publishing
This is a starter build, not a hosted website yet. It needs a server with FFmpeg. Free hosting plans may sleep, impose CPU/time/storage limits, or change their terms. There is no guaranteed unlimited free cloud video generation.

### Run locally
1. Install Python 3.11+ and FFmpeg.
2. Open a terminal in this folder.
3. Run: `pip install -r requirements.txt`
4. Run: `uvicorn app:app --host 0.0.0.0 --port 8000`
5. Open `http://localhost:8000` on the device running the server.

### Deploy
1. Create a GitHub repository and upload these project files.
2. Create a Render account and connect the repository as a Docker web service.
3. Deploy. The included `render.yaml` is a starting point; choose the free plan if offered.
4. Open the deployed URL on your Android phone and add your Pexels API key in the app.

## Pexels API
Get a free API key at https://www.pexels.com/api/. Pexels has usage limits and licensing rules. Review the current terms before publishing videos.

## Important production notes
- The starter accepts a Pexels key in the browser and sends it to the backend in a request header. This is suitable only for private testing. Before public deployment, configure `PEXELS_API_KEY` as a server-side environment variable and remove the public key field from the UI. Never expose a private API key in a public repository.
- Edge TTS is an unofficial client to Microsoft's online speech service; availability, voices and terms can change. Do not assume unlimited commercial use.
- Add authentication, per-user job isolation, file cleanup, rate limits and storage controls before allowing public users.
- Footage selection is automated from search terms, not semantic scene-by-scene matching. Edit the footage keywords to improve results.
