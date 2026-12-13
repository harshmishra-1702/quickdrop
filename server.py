import socket
from pathlib import Path
from typing import Dict, List, Set

import aiofiles
import qrcode
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

app = FastAPI()

BASE_DIR = Path(__file__).parent
SHARED_DIR = BASE_DIR / "shared"
SHARED_DIR.mkdir(exist_ok=True)
CHUNK_SIZE = 1024 * 1024  # 1 MB
PORT = 8000

clients: Set[WebSocket] = set()
chat_history: List[Dict] = []

# Preload any existing files in shared/
for p in sorted(SHARED_DIR.iterdir(), key=lambda x: x.stat().st_mtime):
    if p.is_file():
        chat_history.append({"type": "file", "name": p.name, "size": p.stat().st_size, "sender_id": "server"})


class MessagePayload(BaseModel):
    text: str
    sender_id: str


def get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


async def broadcast(payload: Dict):
    dead = set()
    for ws in clients:
        try:
            await ws.send_json(payload)
        except Exception:
            dead.add(ws)
    clients.difference_update(dead)


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/info")
async def get_info():
    return {"url": f"http://{get_local_ip()}:{PORT}"}


@app.get("/history")
async def get_history():
    return chat_history


@app.post("/message")
async def post_message(payload: MessagePayload):
    item = {"type": "text", "text": payload.text, "sender_id": payload.sender_id}
    chat_history.append(item)
    await broadcast(item)
    return {"status": "ok"}


@app.post("/upload")
async def upload_file(file: UploadFile = File(...), sender_id: str = Form("unknown")):
    safe_name = Path(file.filename or "unnamed_file").name
    dest = SHARED_DIR / safe_name

    size = 0
    async with aiofiles.open(dest, "wb") as out:
        while chunk := await file.read(CHUNK_SIZE):
            await out.write(chunk)
            size += len(chunk)

    item = {"type": "file", "name": safe_name, "size": size, "sender_id": sender_id}
    chat_history.append(item)
    await broadcast(item)
    return {"status": "ok", "name": safe_name}


@app.get("/download/{filename}")
async def download_file(filename: str):
    safe_name = Path(filename).name
    target = SHARED_DIR / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target, media_type="application/octet-stream", filename=safe_name)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        clients.discard(ws)


if __name__ == "__main__":
    url = f"http://{get_local_ip()}:{PORT}"
    print(f"\nQuickDrop Local Turbo running at: {url}\n")
    qr = qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.print_ascii(invert=True)
    uvicorn.run(app, host="0.0.0.0", port=PORT)