import os
import asyncio
import subprocess
import requests
import json
from fastapi import FastAPI, BackgroundTasks, UploadFile, File, Form
from fastapi.responses import JSONResponse
from typing import Optional

app = FastAPI(title="SmashCam Cloud AI Service")

UPLOAD_DIR = "uploads"
PROCESSED_DIR = "processed"

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

async def run_ffmpeg(input_path: str, output_path: str):
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-vf", "crop=ih*(9/16):ih,scale=1080:1920",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        output_path
    ]

    print(f"Running FFmpeg: {' '.join(cmd)}")
    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate()

    if process.returncode != 0:
        print(f"FFmpeg failed: {stderr.decode()}")
        return False
    return True

async def process_video_pipeline(match_id: str, file_path: str, webhook_url: Optional[str], mock_mode: bool):
    try:
        print(f"Starting pipeline for Match {match_id}. Mock Mode: {mock_mode}")
        output_path = os.path.join(PROCESSED_DIR, f"{match_id}_highlight.mp4")

        if mock_mode:
            print("Running in MOCK AI Mode. Generating dummy highlights...")
            await asyncio.sleep(2)
            highlights = [{"start": 0, "end": 5}, {"start": 10, "end": 15}]
            heatmap_data = "heatmap_generated"
            mvp = "Player 1"
        else:
            print("Running in REAL AI Mode (not fully implemented in sandbox).")
            highlights = []
            heatmap_data = ""
            mvp = ""

        print("Rendering highlight video via FFmpeg...")
        success = await run_ffmpeg(file_path, output_path)

        if not success:
            raise Exception("Video rendering failed.")

        if webhook_url:
            print(f"Sending webhook to {webhook_url}")
            mock_s3_url = f"https://mock-s3.com/smashcam/{match_id}_highlight.mp4"

            payload = {
                "match_id": match_id,
                "status": "COMPLETED",
                "highlight_url": mock_s3_url,
                "stats": {
                    "mvp": mvp,
                    "heatmap": heatmap_data
                }
            }

            try:
                loop = asyncio.get_event_loop()
                response = await loop.run_in_executor(None, lambda: requests.post(webhook_url, json=payload))
                print(f"Webhook sent. Response: {response.status_code}")
            except Exception as e:
                print(f"Failed to send webhook: {e}")

        print(f"Pipeline for {match_id} completed successfully.")

    except Exception as e:
        print(f"Pipeline error for {match_id}: {e}")

@app.post("/api/process_video")
async def process_video(
    background_tasks: BackgroundTasks,
    match_id: str = Form(...),
    webhook_url: Optional[str] = Form(None),
    mock_mode: bool = Form(True),
    file: UploadFile = File(...)
):
    try:
        file_path = os.path.join(UPLOAD_DIR, f"{match_id}_{file.filename}")

        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)

        background_tasks.add_task(process_video_pipeline, match_id, file_path, webhook_url, mock_mode)

        return JSONResponse(status_code=202, content={
            "message": "Video received. Processing started.",
            "match_id": match_id
        })

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "SmashCam.CloudAI"}
