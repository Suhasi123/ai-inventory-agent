
"""FastAPI application entrypoint and MCP client lifecycle."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai.mcp_client import MCPClientManager
from app.ai.orchestrator import GenerateResponseFn, InventoryOrchestrator
from app.api.routes import router
from app.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def create_app(
    *,
    db_path: Path | str | None = None,
    api_key: str | None = None,
    model_name: str | None = None,
    base_url: str | None = None,
    max_tool_iterations: int = 6,
    generate_fn: GenerateResponseFn | None = None,
) -> FastAPI:
    settings = get_settings()

    resolved_api_key = settings.xai_api_key if api_key is None else api_key
    resolved_model = settings.xai_model if model_name is None else model_name
    resolved_base_url = settings.xai_base_url if base_url is None else base_url

    mcp_client = MCPClientManager(db_path=db_path)
    orchestrator = InventoryOrchestrator(
        mcp_client=mcp_client,
        api_key=resolved_api_key,
        model_name=resolved_model,
        base_url=resolved_base_url,
        max_tool_iterations=max_tool_iterations,
        generate_fn=generate_fn,
    )

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        async with mcp_client:
            app_instance.state.mcp_client = mcp_client
            app_instance.state.orchestrator = orchestrator
            app_instance.state.model_name = resolved_model
            yield

    application = FastAPI(
        title="AI Inventory Management Agent",
        version="1.0.0",
        lifespan=lifespan,
    )

    origins = [
        origin.strip()
        for origin in settings.cors_origins.split(",")
        if origin.strip()
    ]

    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.state.mcp_client = mcp_client
    application.state.orchestrator = orchestrator
    application.state.model_name = resolved_model
    application.include_router(router)

    return application


app = create_app()
