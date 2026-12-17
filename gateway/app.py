"""API gateway + static UI host + agent launcher.
/api/<service>/<path>  -> proxied to the microservice (ODA 'exposed API' boundary)
/api/agents/run        -> runs a fulfillment / assurance / billing agent via the MCP server"""
import asyncio, os, sys
import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from common.config import PORTS, url

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = FastAPI(title="ODA TechCo API Gateway")
client = httpx.AsyncClient(timeout=60)
SERVICES = [s for s in PORTS if s != "gateway"]


@app.get("/")
def root():
    return RedirectResponse("/ui/index.html")


@app.get("/api/health")
async def health():
    out = {}
    for s in SERVICES:
        try:
            out[s] = (await client.get(url(s) + "/health", timeout=2)).json()["status"]
        except Exception:
            out[s] = "down"
    return out


class AgentRun(BaseModel):
    agent: str                 # fulfillment | assurance | billing
    mode: str = "auto"         # auto | claude | rules
    goal: str | None = None


@app.post("/api/agents/run")
async def run_agent(body: AgentRun):
    if body.agent not in ("fulfillment", "assurance", "billing"):
        raise HTTPException(422, "unknown agent")
    args = [sys.executable, "-m", "agents.run_agent", body.agent, "--mode", body.mode]
    if body.goal:
        args += ["--goal", body.goal]
    proc = await asyncio.create_subprocess_exec(*args, cwd=ROOT, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=600)
    return {"agent": body.agent, "exitCode": proc.returncode, "log": out.decode(errors="replace")}


@app.api_route("/api/{service}/{path:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"])
async def proxy(service: str, path: str, request: Request):
    if service not in SERVICES:
        raise HTTPException(404, f"unknown service {service}")
    r = await client.request(request.method, f"{url(service)}/{path}", params=request.query_params,
                             content=await request.body(), headers={"content-type": request.headers.get("content-type", "application/json")})
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))


app.mount("/ui", StaticFiles(directory=os.path.join(ROOT, "ui"), html=True), name="ui")
