import json
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote_plus
from fastapi import FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.database import get_connection, init_db
from app.schemas import (
    AIPlantCareRequest,
    AIPlantCareResponse,
    CemeteryPlantResponse,
    PlantBuryRequest,
    PlantCreate,
    PlantResponse,
)
from app.services import (
    calculate_user_level,
    enrich_plant_with_health,
    get_care_logs,
    get_cemetery_plants,
    get_garden_stats,
    move_plant_to_cemetery,
    restore_plant_from_cemetery,
    suggest_plant_care_with_ai,
    water_plant_in_db,
)


BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_FILE = Path(__file__).resolve().parent / "plant_templates.json"


def load_plant_templates() -> list[dict]:
    with open(TEMPLATES_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Plantagotchi", version="0.4.0", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    q: str | None = None,
    status: str = "all",
    msg: str | None = None,
    alert: str = "success",
):
    with get_connection() as conn:
        user = dict(conn.execute("SELECT * FROM users WHERE id = 1").fetchone())
        rows = conn.execute(
            "SELECT * FROM plants WHERE is_alive = 1 ORDER BY id DESC"
        ).fetchall()

    all_plants = [enrich_plant_with_health(dict(row)) for row in rows]
    stats = get_garden_stats(all_plants)
    level_info = calculate_user_level(user["xp"])

    filtered_plants = all_plants
    if q and q.strip():
        query_lower = q.strip().lower()
        filtered_plants = [
            p
            for p in filtered_plants
            if query_lower in p["name"].lower() or query_lower in p["species"].lower()
        ]

    if status and status != "all":
        filtered_plants = [
            p for p in filtered_plants if p["health_status"] == status
        ]

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "user": user,
            "level_info": level_info,
            "stats": stats,
            "plants": filtered_plants,
            "search_query": q,
            "status_filter": status,
            "alert_msg": msg,
            "alert_type": alert,
        },
    )


@app.get("/add", response_class=HTMLResponse)
def add_plant_page(request: Request):
    with get_connection() as conn:
        user = dict(conn.execute("SELECT * FROM users WHERE id = 1").fetchone())

    return templates.TemplateResponse(
        request=request,
        name="add_plant.html",
        context={
            "user": user,
            "level_info": calculate_user_level(user["xp"]),
            "plant_templates": load_plant_templates(),
            "today": date.today().isoformat(),
        },
    )


@app.post("/add")
def add_plant_form(
    name: str = Form(...),
    species: str = Form(...),
    watering_frequency_days: int = Form(...),
    light_requirement: str = Form(...),
    last_watered: str = Form(...),
):
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO plants (user_id, name, species, watering_frequency_days, light_requirement, last_watered)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                name.strip(),
                species.strip(),
                watering_frequency_days,
                light_requirement,
                last_watered,
            ),
        )
        conn.commit()

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/plants/{plant_id}/water-ui")
def water_plant_ui(plant_id: int):
    result = water_plant_in_db(plant_id)
    if not result:
        return RedirectResponse(
            url=f"/?msg={quote_plus('Planta nu a fost găsită.')}&alert=danger",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    code = result["status_code"]
    name = result["plant_name"]

    if code == "already_watered":
        text = f"ℹ️ Planta „{name}” a fost deja udată astăzi! (0 XP — revino la următorul termen)"
        alert_type = "info"
    elif code == "on_time":
        text = f"💧 Ai udat planta „{name}” la timp! (+{result['xp_change']} XP)"
        alert_type = "success"
    elif code == "overwatered":
        text = f"⚠️ Supra-udare! Planta „{name}” nu avea nevoie de apă încă ({result['xp_change']} XP)."
        alert_type = "warning"
    else:
        text = f"💧 Ai udat planta „{name}” cu întârziere ({result['xp_change']} XP)."
        alert_type = "warning"

    return RedirectResponse(
        url=f"/?msg={quote_plus(text)}&alert={alert_type}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.post("/plants/{plant_id}/bury-ui")
def bury_plant_ui(plant_id: int, death_reason: str = Form("Uscare / Udare ratată")):
    result = move_plant_to_cemetery(plant_id=plant_id, death_reason=death_reason)
    if not result:
        return RedirectResponse(
            url=f"/?msg={quote_plus('Planta nu a fost găsită.')}&alert=danger",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    text = f"🪦 Planta „{result['name']}” a fost arhivată în Cimitir."
    return RedirectResponse(
        url=f"/?msg={quote_plus(text)}&alert=secondary",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.post("/plants/{plant_id}/restore-ui")
def restore_plant_ui(plant_id: int):
    result = restore_plant_from_cemetery(plant_id=plant_id)
    if not result:
        return RedirectResponse(
            url=f"/?msg={quote_plus('Planta nu a fost găsită în Cimitir.')}&alert=danger",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    text = f"🌱 Planta „{result['name']}” a fost restaurată în Grădină!"
    return RedirectResponse(
        url=f"/?msg={quote_plus(text)}&alert=success",
        status_code=status.HTTP_303_SEE_OTHER,
    )

@app.post("/plants/{plant_id}/restore")
def restore_plant_api(plant_id: int):
    result = restore_plant_from_cemetery(plant_id=plant_id)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Planta nu a fost gasita in Cimitir.",
        )
    return result


@app.get("/logs", response_class=HTMLResponse)
def logs_page(request: Request):
    with get_connection() as conn:
        user = dict(conn.execute("SELECT * FROM users WHERE id = 1").fetchone())

    return templates.TemplateResponse(
        request=request,
        name="logs.html",
        context={
            "user": user,
            "level_info": calculate_user_level(user["xp"]),
            "logs": get_care_logs(),
        },
    )


@app.get("/cemetery", response_class=HTMLResponse)
def cemetery_page(request: Request):
    with get_connection() as conn:
        user = dict(conn.execute("SELECT * FROM users WHERE id = 1").fetchone())

    return templates.TemplateResponse(
        request=request,
        name="cemetery.html",
        context={
            "user": user,
            "level_info": calculate_user_level(user["xp"]),
            "cemetery_plants": get_cemetery_plants(),
        },
    )


@app.get("/health")
def health_check():
    return {"status": "ok", "app": "Plantagotchi"}


@app.get("/templates")
def get_plant_templates():
    return load_plant_templates()


@app.post("/plants", response_model=PlantResponse, status_code=status.HTTP_201_CREATED)
def create_plant(plant: PlantCreate):
    last_watered = plant.last_watered or date.today().isoformat()

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO plants (user_id, name, species, watering_frequency_days, light_requirement, last_watered)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                plant.name,
                plant.species,
                plant.watering_frequency_days,
                plant.light_requirement,
                last_watered,
            ),
        )
        plant_id = cursor.lastrowid
        conn.commit()

        row = cursor.execute(
            "SELECT * FROM plants WHERE id = ?", (plant_id,)
        ).fetchone()

    return enrich_plant_with_health(dict(row))


@app.get("/plants", response_model=list[PlantResponse])
def list_plants():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM plants WHERE is_alive = 1 ORDER BY id DESC"
        ).fetchall()

    return [enrich_plant_with_health(dict(row)) for row in rows]


@app.post("/plants/{plant_id}/water")
def water_plant_api(plant_id: int):
    result = water_plant_in_db(plant_id)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Planta nu a fost gasita sau nu mai este activa.",
        )
    return result


@app.post("/plants/{plant_id}/bury", response_model=CemeteryPlantResponse)
def bury_plant_api(plant_id: int, payload: PlantBuryRequest | None = None):
    reason = payload.death_reason if payload else "Uscare / Udare ratată"
    result = move_plant_to_cemetery(plant_id=plant_id, death_reason=reason)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Planta nu a fost gasita sau este deja in Cimitir.",
        )
    return result


@app.get("/api/cemetery", response_model=list[CemeteryPlantResponse])
def list_cemetery_api():
    return get_cemetery_plants()


@app.get("/api/logs")
def list_care_logs_api():
    return get_care_logs()


@app.post("/api/ai/plant-care", response_model=AIPlantCareResponse)
def ai_suggest_plant_care(payload: AIPlantCareRequest):
    return suggest_plant_care_with_ai(payload.species)
