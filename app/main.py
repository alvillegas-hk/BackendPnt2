from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html, get_redoc_html
from fastapi.openapi.utils import get_openapi
from scalar_fastapi import get_scalar_api_reference
import logging
from app.infrastructure.config.settings import get_settings
from app.shared.infrastructure.database.database import engine
from app.shared.infrastructure.database.models import Base
from app.shared.infrastructure.database.seed_users import seed_si_no_existe
from app.shared.api.routes import auth_routes, users_routes, game_routes, connection_routes

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_si_no_existe()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Backend API para gestión de usuarios y puntuaciones del juego",
    lifespan=lifespan,
)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=settings.app_name,
        version=settings.app_version,
        description="Backend API para gestión de usuarios y puntuaciones del juego",
        routes=app.routes,
    )

    openapi_schema["components"]["securitySchemes"] = {
        "Bearer": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": "Token JWT. Obtenlo en POST /auth/login"
        }
    }

    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi

# Orígenes permitidos: el frontend en Railway y localhost (cualquier puerto) para pruebas.
# Con allow_credentials=True no se puede usar "*": el navegador rechaza la respuesta.
# Orígenes extra (por ejemplo el dominio de Vercel) se agregan con la variable
# CORS_ORIGINS, separados por coma.
_origenes_extra = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://frontendpnt2-production.up.railway.app", *_origenes_extra],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)

app.include_router(auth_routes.router)
app.include_router(users_routes.router)
app.include_router(game_routes.router)
app.include_router(connection_routes.router)


@app.get("/", tags=["health"])
async def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version
    }


@app.get("/scalar", include_in_schema=False)
async def scalar_html():
    return get_scalar_api_reference(
        openapi_url=app.openapi_url,
        title=app.title,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
