from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import db
from app.attribution import dimension_attribution
from app.graph import run_question
from app.overview import get_overview
from app.storage import initialize


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_result = initialize()
    yield


app = FastAPI(title="Synthetic Cross-border ChatBI Demo", version="0.1.0", lifespan=lifespan)
STATIC_DIR = Path(__file__).resolve().parent / "static"
PORTFOLIO_DIR = Path(__file__).resolve().parent.parent / "portfolio"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/portfolio/assets", StaticFiles(directory=PORTFOLIO_DIR / "assets"), name="portfolio-assets")
app.mount("/chatbi/assets", StaticFiles(directory=PORTFOLIO_DIR / "assets"), name="chatbi-portfolio-assets")


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/portfolio/", include_in_schema=False)
def portfolio():
    return FileResponse(PORTFOLIO_DIR / "index.html")


@app.get("/chatbi/", include_in_schema=False)
def chatbi_portfolio():
    return FileResponse(PORTFOLIO_DIR / "index.html")


class AskRequest(BaseModel):
    question: str = Field(min_length=4, max_length=500)
    dimension_override: Literal["none", "site", "channel", "sku", "platform", "logistics_status", "pay_date"] | None = None


@app.get("/health")
def health():
    try:
        with db.engine.connect() as connection:
            count = connection.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()
        return {"status": "ok", "database": db.engine.dialect.name, "orders": count}
    except Exception as error:
        return {"status": "degraded", "database": db.engine.dialect.name, "reason": str(error)}


app.add_api_route("/chatbi/health", health, methods=["GET"], include_in_schema=False)


@app.get("/overview")
def overview():
    try:
        return get_overview()
    except Exception as error:
        raise HTTPException(500, detail=f"Overview failed: {type(error).__name__}: {error}") from error


@app.post("/ask")
def ask(request: AskRequest):
    try:
        result = run_question(request.question, request.dimension_override)
        if result.get("status") != "ok":
            raise HTTPException(422, detail={
                "answer": result.get("answer"),
                "repair_log": result.get("repair_log", []),
                "trace": result.get("trace", []),
            })
        return {
            "intent": result["intent"],
            "metric": result["metric"],
            "dimension": result["dimension"],
            "window_days": result.get("window_days", 7),
            "window_range": result.get("window_range", []),
            "window_label": result.get("window_label", ""),
            "answer": result["answer"],
            "rows": result["result"],
            "sql": result["sql"],
            "sql_source": result["sql_source"],
            "safety_notes": result.get("safety_notes", []),
            "explain": result["explain"],
            "retrieval": result["retrieval"],
            "ranked_context": result["ranked_context"],
            "repair_rounds": result.get("retries", 0),
            "repair_log": result.get("repair_log", []),
            "trace": result.get("trace", []),
            "attribution": result.get("attribution"),
            "insights": result.get("insights", {}),
            "follow_ups": result.get("follow_ups", []),
        }
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(422, detail=f"Query failed: {type(error).__name__}: {error}") from error


app.add_api_route("/chatbi/ask", ask, methods=["POST"], include_in_schema=False)


@app.get("/attribute")
def attribute(question: str, dimension: str = "site"):
    try:
        return dimension_attribution(question, dimension)
    except Exception as error:
        raise HTTPException(422, detail=str(error)) from error


app.add_api_route("/chatbi/attribute", attribute, methods=["GET"], include_in_schema=False)
