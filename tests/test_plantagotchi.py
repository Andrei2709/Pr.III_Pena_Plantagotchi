import sqlite3
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient

from app import database, main, services
from app.main import app


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    """Creeaza o baza de date SQLite temporara 100% izolata pentru fiecare test."""
    test_db = tmp_path / "test_plantagotchi.db"

    def _get_test_connection(db_path=None):
        conn = sqlite3.connect(test_db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    monkeypatch.setattr(database, "get_connection", _get_test_connection)
    monkeypatch.setattr(services, "get_connection", _get_test_connection)
    monkeypatch.setattr(main, "get_connection", _get_test_connection)

    database.init_db()
    return test_db


# --- 1. Teste unitare pentru algoritmul de sanatate (#10) ---

def test_health_status_optim():
    today = date(2026, 12, 14)
    last_watered = (today - timedelta(days=2)).isoformat()  # frecventa 7 -> mai sunt 5 zile
    result = services.calculate_plant_health(last_watered, 7, today=today)

    assert result["days_remaining"] == 5
    assert result["health_status"] == "Optim"
    assert result["badge_color"] == "success"


def test_health_status_insetat():
    today = date(2026, 12, 14)
    last_watered = (today - timedelta(days=7)).isoformat()  # frecventa 7 -> 0 zile ramase
    result = services.calculate_plant_health(last_watered, 7, today=today)

    assert result["days_remaining"] == 0
    assert result["health_status"] == "Însetat"
    assert result["badge_color"] == "warning"


def test_health_status_risc():
    today = date(2026, 12, 14)
    last_watered = (today - timedelta(days=10)).isoformat()  # intarziere 3 zile
    result = services.calculate_plant_health(last_watered, 7, today=today)

    assert result["days_remaining"] == -3
    assert result["health_status"] == "Risc"
    assert result["badge_color"] == "danger"


# --- 2. Teste unitare pentru calculul XP si anti-spam (#9 & #20) ---

def test_xp_on_time():
    today = date(2026, 12, 14)
    last_watered = (today - timedelta(days=6)).isoformat()  # mai ramane 1 zi -> la timp
    xp_change, code = services.calculate_watering_xp(last_watered, 7, today=today)

    assert xp_change == 10
    assert code == "on_time"


def test_xp_already_watered_today_antispam():
    today = date(2026, 12, 14)
    xp_change, code = services.calculate_watering_xp(today.isoformat(), 7, today=today)

    assert xp_change == 0
    assert code == "already_watered"


def test_xp_overwatered_penalty():
    today = date(2026, 12, 14)
    last_watered = (today - timedelta(days=1)).isoformat()  # mai sunt 6 zile -> prea devreme
    xp_change, code = services.calculate_watering_xp(last_watered, 7, today=today)

    assert xp_change == -5
    assert code == "overwatered"


def test_xp_late_penalty():
    today = date(2026, 12, 14)
    last_watered = (today - timedelta(days=9)).isoformat()  # 2 zile intarziere
    xp_change, code = services.calculate_watering_xp(last_watered, 7, today=today)

    assert xp_change == -5
    assert code == "late"


# --- 3. Teste pentru sistemul de niveluri ---

def test_user_levels():
    assert services.calculate_user_level(0)["title"] == "🌱 Începător"
    assert services.calculate_user_level(35)["title"] == "🌿 Grădinar Amator"
    assert services.calculate_user_level(80)["title"] == "🌳 Botanist"
    assert services.calculate_user_level(200)["title"] == "👑 Maestru al Junglei"


# --- 4. Teste de integrare API & Baza de date (CRUD, Udare, Cimitir, AI) ---

def test_full_plant_lifecycle_api(isolated_db, monkeypatch):
    client = TestClient(app)

    # 1. Health check
    resp_health = client.get("/health")
    assert resp_health.status_code == 200
    assert resp_health.json()["status"] == "ok"

    # 2. Adaugare planta udata acum 7 zile (exact la termen -> +10 XP la udare)
    seven_days_ago = (date.today() - timedelta(days=7)).isoformat()
    resp_create = client.post(
        "/plants",
        json={
            "name": "Monstera Test",
            "species": "Monstera",
            "watering_frequency_days": 7,
            "light_requirement": "Medie",
            "last_watered": seven_days_ago,
        },
    )
    assert resp_create.status_code == 201
    plant_data = resp_create.json()
    plant_id = plant_data["id"]
    assert plant_data["health_status"] == "Însetat"

    # 3. Udare la timp -> +10 XP
    resp_water = client.post(f"/plants/{plant_id}/water")
    assert resp_water.status_code == 200
    assert resp_water.json()["xp_change"] == 10
    assert resp_water.json()["total_xp"] == 10

    # 4. A doua udare in aceeasi zi -> blocata de anti-spam (0 XP)
    resp_spam = client.post(f"/plants/{plant_id}/water")
    assert resp_spam.status_code == 200
    assert resp_spam.json()["xp_change"] == 0
    assert resp_spam.json()["total_xp"] == 10

    # 5. Mutare in Cimitir (Soft Delete)
    resp_bury = client.post(
        f"/plants/{plant_id}/bury",
        json={"death_reason": "Test arhivare"},
    )
    assert resp_bury.status_code == 200
    assert client.get("/plants").json() == []
    assert len(client.get("/api/cemetery").json()) == 1

    # 6. Restaurare din Cimitir
    resp_restore = client.post(f"/plants/{plant_id}/restore")
    assert resp_restore.status_code == 200
    assert len(client.get("/plants").json()) == 1

    # 7. Testare endpoint AI in modul fallback determinist
    monkeypatch.setattr(services, "_get_gemini_api_key", lambda: "")
    resp_ai = client.post("/api/ai/plant-care", json={"species": "Lavanda"})
    assert resp_ai.status_code == 200
    ai_json = resp_ai.json()
    assert ai_json["watering_frequency_days"] == 10
    assert ai_json["light_requirement"] == "Ridicata"
