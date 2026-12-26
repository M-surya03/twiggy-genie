import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Mount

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


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    mcp_app = create_mcp_app()
    mcp_mount.app = mcp_app
    async with mcp_app.router.lifespan_context(mcp_app):
        simulator_task = None
        if settings.app_env != "test":
            simulator_task = asyncio.create_task(run_order_simulator())
        try:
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
    allow_origins=[
        origin.strip()
        for origin in settings.cors_allowed_origins.split(",")
        if origin.strip()
    ],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Accept", "Authorization", "Content-Type", "Last-Event-ID"],
)


@app.exception_handler(ServiceError)
async def handle_service_error(_: Request, error: ServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"code": error.code, "detail": error.message},
    )


app.include_router(auth_router)
app.include_router(cart_router)
app.include_router(catalog_router)
app.include_router(order_router)
app.include_router(group_router)
app.include_router(voice_router)
app.include_router(eval_router)
mcp_mount = Mount(path="/mcp", app=create_mcp_app())
app.router.routes.append(mcp_mount)