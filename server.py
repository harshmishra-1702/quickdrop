import aiofiles
import qrcode
import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse

app=FastAPI();

BASE_DIR = Path(__file__).parent
SHARED_DIR = BASE_DIR / "shared"
SHARED_DIR.mkdir(exist_ok=True)
CHUK_SIZE = 1024*1024
PORT = 8000

clients: Set[WebSocket] = set()

def get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"

async def broadcast_refresh():
    dead = set()
    for ws in clients:
        try:
            await ws.send_text("refresh")
        except Exception:
            dead.add(ws)
    clients.difference_update(dead)

@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    return FileResponse(BASE_DIR / "index.html")

@app.get("/info")
async def get_info():
    ip = get_local_ip()
    return{"url": f"http://{ip}:{PORT}"}

@app.get("/files")
async def list_files():
    items = []
    for p in SHARED_DIR.iterdir():
        if p.is_file():
            stat = p.stat()
            items.append({"name": p.name, "size": stat.st_size, "mtime":stat.st_mtime})
    items.sort(key=lambda x: x["mtime"], reverse=True)        

@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    safe_name = Path(file.filename or "unnamed_file").name
    dest = SHARED_DIR / safe_name

    async with aiofiles.open(dest,"wb") as out:
        while chunk:= await file.read(CHUNK_SIZE):
            await out.write(chunk)

    await broadcast_refresh()
    return {"status": "ok", "name": safe_name}

@app.get("/download/{filename}")
async def download_file(filename: str):
    safe_name = Path(filename).name
    target = SHARED_DIR / safe_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target, media_type="application/octet-stream", filename=safe_name)

@app.delete("/files/{filename}")
async def delete_file(filename: str):
    safe_name = Path(filename).name
    target = SHARED_DIR / safe_name
    if target.is_file():
        target.unlink()
        await broadcast_refresh()
    return {"status": "deleted"}

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    try:
        while True:
            await ws.receivw_text()
    except WebSocketDisconnect:
        clients.discard(ws)

if __name__ == "__main__":
    local_ip = get_local_ip()
    url = f"http://{local_ip}:{PORT}"
    print(f"\nQuickDrop Local Turbo running at: {url}\n")

    qr=qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.print_ascii(invert=True)

    uvicorn.run(app, host="0.0.0.0", port=PORT)