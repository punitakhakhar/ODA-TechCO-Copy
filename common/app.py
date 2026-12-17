from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .store import Store


def create_app(name: str, title: str, odac: str, apis: list[str], seed=None) -> tuple[FastAPI, Store]:
    app = FastAPI(title=f"{title} ({odac})", description=f"ODA component {odac}. Exposes {', '.join(apis)}.")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    store = Store(name)

    @app.get("/health", tags=["ops"])
    def health():
        return {"service": name, "component": odac, "apis": apis, "status": "up"}

    @app.post("/admin/reset", tags=["ops"])
    def reset():
        store.reset()
        if seed:
            seed(store)
        return {"reset": name}

    if seed:
        seed(store)  # seed functions are idempotent (only insert when empty)
    return app, store
