import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.routing import Mount, Route
from starlette.types import Receive, Scope, Send

from twiggy.db import get_db
from twiggy.settings import settings
from twiggy.mcp_server import MCPBearerMiddleware, create_mcp_app
from twiggy.routes.auth_routes import router as auth_router
from twiggy.routes.cart_routes import router as cart_router
from twiggy.routes.catalog_routes import router as catalog_router
from twiggy.routes.group_routes import router as group_router
from twiggy.routes.eval_routes import router as eval_router
from twiggy.routes.order_routes import router as order_router
from twiggy.routes.voice_routes import router as voice_router
from twiggy.services.errors import ServiceError
from twiggy.simulator import run_order_simulator
from twiggy.agent.graph import create_agent_graph
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from twiggy.routes import voice_routes

_LOGGER = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    eval_enabled = (
        settings.app_env == "production" and settings.enable_eval_endpoint
    )
    _LOGGER.info(
        "eval endpoint: %s (app_env=%s)",
        "enabled" if eval_enabled else "disabled",
        settings.app_env,
    )
    mcp_app = create_mcp_app()
    mcp_mount.app = mcp_app
    async with mcp_app.router.lifespan_context(mcp_app):
        simulator_task = None
        if settings.app_env != "test":
            simulator_task = asyncio.create_task(run_order_simulator())
        try:
            if settings.database_url.startswith("postgresql"):
                conn_string = settings.database_url.replace(
                    "postgresql+psycopg://",
                    "postgresql://",
                    1,
                )
                async with AsyncPostgresSaver.from_conn_string(conn_string) as checkpointer:
                    await checkpointer.setup()
                    voice_routes.agent_graph = create_agent_graph(checkpointer)
                    yield
            else:
                yield
        finally:
            if simulator_task is not None:
                simulator_task.cancel()
                try:
                    await simulator_task
                except asyncio.CancelledError:
                    pass


app = FastAPI(lifespan=lifespan)
app.add_middleware(MCPBearerMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Accept", "Authorization", "Content-Type", "Last-Event-ID"],
)


@app.get("/health", tags=["health"])
def health(db: Session = Depends(get_db)) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "unavailable"},
        )
    return JSONResponse(content={"status": "ok", "database": "ok"})


@app.exception_handler(ServiceError)
async def handle_service_error(_: Request, error: ServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"code": error.code, "detail": error.message},
    )


class _MCPDirectEndpoint:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        child_scope = dict(scope)
        root_path = scope.get("root_path", "")
        child_scope["app_root_path"] = scope.get("app_root_path", root_path)
        child_scope["root_path"] = f"{root_path}/mcp"
        child_scope["path"] = f"{root_path}/mcp/"
        child_scope["raw_path"] = b"/mcp/"
        await mcp_mount.app(child_scope, receive, send)


app.include_router(auth_router)
app.include_router(cart_router)
app.include_router(catalog_router)
app.include_router(order_router)
app.include_router(group_router)
app.include_router(voice_router)
app.include_router(eval_router)
mcp_mount = Mount(path="/mcp", app=create_mcp_app())
app.router.routes.append(
    Route("/mcp", endpoint=_MCPDirectEndpoint(), methods=None, include_in_schema=False)
)
app.router.routes.append(mcp_mount)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("twiggy.main:app", host="0.0.0.0", port=settings.port)