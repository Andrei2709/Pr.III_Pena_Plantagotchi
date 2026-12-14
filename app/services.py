from datetime import date, timedelta
from app.database import get_connection

import json
import os
import urllib.error
import urllib.request

from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def _get_gemini_api_key() -> str:
    """Citeste GEMINI_API_KEY din mediul sistemului sau din fisierul local .env."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key

    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == "GEMINI_API_KEY":
                    return v.strip().strip('"').strip("'")
    return ""


def calculate_plant_health(
    last_watered_str: str,
    watering_frequency_days: int,
    today: date | None = None,
) -> dict:
    """Calculeaza zilele ramase, data urmatoarei udari si statusul de sanatate."""
    current_date = today or date.today()
    last_watered = date.fromisoformat(last_watered_str)
    next_watering_date = last_watered + timedelta(days=watering_frequency_days)
    days_remaining = (next_watering_date - current_date).days

    if days_remaining > 1:
        status = "Optim"
        badge_color = "success"
        status_label = f"Mai sunt {days_remaining} zile"
    elif days_remaining == 1:
        status = "Optim"
        badge_color = "success"
        status_label = "Udare mâine"
    elif days_remaining == 0:
        status = "Însetat"
        badge_color = "warning"
        status_label = "De udat azi!"
    else:
        overdue = abs(days_remaining)
        day_word = "zi" if overdue == 1 else "zile"
        status = "Risc"
        badge_color = "danger"
        status_label = f"Întârziere {overdue} {day_word}"

    return {
        "next_watering_date": next_watering_date.isoformat(),
        "days_remaining": days_remaining,
        "health_status": status,
        "badge_color": badge_color,
        "status_label": status_label,
    }


def enrich_plant_with_health(plant_row: dict, today: date | None = None) -> dict:
    """Ataseaza informatiile de sanatate la dictionarul unei plante."""
    plant_dict = dict(plant_row)
    health = calculate_plant_health(
        last_watered_str=plant_dict["last_watered"],
        watering_frequency_days=plant_dict["watering_frequency_days"],
        today=today,
    )
    plant_dict.update(health)
    return plant_dict


def calculate_watering_xp(
    last_watered_str: str,
    watering_frequency_days: int,
    today: date | None = None,
) -> tuple[int, str]:
    """
    Returneaza (xp_change, reason_code) la udare:
    - already_watered: 0 XP (deja udata azi)
    - overwatered: -5 XP (mai sunt > 2 zile pana la udare)
    - on_time: +10 XP (0..2 zile ramase)
    - late: -5 XP (termen depasit)
    """
    current_date = today or date.today()
    last_watered = date.fromisoformat(last_watered_str)

    if last_watered == current_date:
        return 0, "already_watered"

    due_date = last_watered + timedelta(days=watering_frequency_days)
    days_remaining = (due_date - current_date).days

    if days_remaining > 2:
        return -5, "overwatered"
    if days_remaining >= 0:
        return 10, "on_time"
    return -5, "late"


def water_plant_in_db(plant_id: int, today: date | None = None) -> dict | None:
    """Actualizeaza ultima udare, inregistreaza in care_logs si modifica XP-ul."""
    current_date = today or date.today()
    today_iso = current_date.isoformat()

    with get_connection() as conn:
        plant = conn.execute(
            "SELECT * FROM plants WHERE id = ? AND is_alive = 1",
            (plant_id,),
        ).fetchone()

        if not plant:
            return None

        user = conn.execute(
            "SELECT xp FROM users WHERE id = ?", (plant["user_id"],)
        ).fetchone()

        xp_change, status_code = calculate_watering_xp(
            last_watered_str=plant["last_watered"],
            watering_frequency_days=plant["watering_frequency_days"],
            today=current_date,
        )

        # Daca a fost deja udata azi, oprim spam-ul de XP si jurnal
        if status_code == "already_watered":
            return {
                "plant_id": plant_id,
                "plant_name": plant["name"],
                "last_watered": plant["last_watered"],
                "xp_change": 0,
                "status_code": status_code,
                "total_xp": user["xp"],
            }

        conn.execute(
            "UPDATE plants SET last_watered = ? WHERE id = ?",
            (today_iso, plant_id),
        )

        action_label = "Udare (supra-udare)" if status_code == "overwatered" else "Udare"
        conn.execute(
            """
            INSERT INTO care_logs (plant_id, action, action_date, xp_change)
            VALUES (?, ?, ?, ?)
            """,
            (plant_id, action_label, today_iso, xp_change),
        )

        new_xp = max(0, user["xp"] + xp_change)
        conn.execute(
            "UPDATE users SET xp = ? WHERE id = ?",
            (new_xp, plant["user_id"]),
        )

        conn.commit()

        return {
            "plant_id": plant_id,
            "plant_name": plant["name"],
            "last_watered": today_iso,
            "xp_change": xp_change,
            "status_code": status_code,
            "total_xp": new_xp,
        }

def move_plant_to_cemetery(
    plant_id: int,
    death_reason: str = "Uscare / Udare ratată",
    today: date | None = None,
) -> dict | None:
    """Arhiveaza o planta activa in Cimitir (Soft Delete) si logheaza evenimentul."""
    current_date = today or date.today()
    today_iso = current_date.isoformat()
    clean_reason = death_reason.strip() or "Uscare / Udare ratată"

    with get_connection() as conn:
        plant = conn.execute(
            "SELECT * FROM plants WHERE id = ? AND is_alive = 1",
            (plant_id,),
        ).fetchone()

        if not plant:
            return None

        conn.execute(
            """
            UPDATE plants
            SET is_alive = 0, death_reason = ?, death_date = ?
            WHERE id = ?
            """,
            (clean_reason, today_iso, plant_id),
        )

        conn.execute(
            """
            INSERT INTO care_logs (plant_id, action, action_date, xp_change)
            VALUES (?, ?, ?, ?)
            """,
            (plant_id, f"Mutată în Cimitir ({clean_reason})", today_iso, 0),
        )

        conn.commit()

        return {
            "id": plant_id,
            "name": plant["name"],
            "species": plant["species"],
            "last_watered": plant["last_watered"],
            "death_reason": clean_reason,
            "death_date": today_iso,
        }


def get_cemetery_plants() -> list[dict]:
    """Returneaza toate plantele arhivate in Cimitir, ordonate descrescator dupa data."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, name, species, last_watered,
                   COALESCE(death_reason, 'Necunoscut') AS death_reason,
                   COALESCE(death_date, last_watered) AS death_date
            FROM plants
            WHERE is_alive = 0
            ORDER BY death_date DESC, id DESC
            """
        ).fetchall()

    return [dict(row) for row in rows]

# Baza extinsa de cunostinte pentru fallback local rapid (fara cheie API / offline)
LOCAL_BOTANICAL_KNOWLEDGE = {
    "lavanda": (10, "Ridicata", "Preferă solul bine drenat și mult soare direct; nu tolerază excesul de apă."),
    "busuioc": (2, "Ridicata", "Are nevoie de udare frecventă și lumină puternică pentru frunze aromate."),
    "menta": (3, "Medie", "Menține solul ușor umed și evită soarele arzător de amiază."),
    "rozmarin": (10, "Ridicata", "Plantă mediteraneană rezistentă la secetă; lasă pământul să se usuce între udări."),
    "bonsai": (3, "Ridicata", "Verifică zilnic umiditatea solului; necesită lumină abundentă și pulverizare ocazională."),
    "trandafir": (4, "Ridicata", "Udă regulat la rădăcină, evitând udarea frunzelor pentru a preveni bolile."),
    "muscata": (4, "Ridicata", "Necesită multă lumină pentru înflorire și udare moderată când solul se usucă la suprafață."),
    "violete": (5, "Medie", "Udă prin farfurioară la temperatura camerei; evită apa pe frunze."),
    "crin": (4, "Medie", "Crinul păcii preferă semiumbra și solul menținut ușor reavăn."),
    "palmier": (7, "Medie", "Lumină indirectă și udare moderată o dată pe săptămână."),
    "succulent": (14, "Ridicata", "Stochează apă în frunze; udă rar și abundent doar când substratul este complet uscat."),
    "suculenta": (14, "Ridicata", "Stochează apă în frunze; udă rar și abundent doar când substratul este complet uscat."),
    "cactus": (14, "Ridicata", "Necesită lumină directă și udare foarte rară, mai ales iarna."),
    "orhidee": (7, "Medie", "Udare prin scufundare o dată pe săptămână; lumină filtrată, fără soare direct."),
    "ficus": (7, "Medie", "Evită curenții de aer și schimbările bruște de loc; udă când primii 2-3 cm de sol sunt uscați."),
    "monstera": (7, "Medie", "Lumină indirectă puternică și udare săptămânală; apreciază pulverizarea frunzelor."),
    "feriga": (3, "Scazuta", "Iubește umiditatea ridicată și locurile umbrite, ferite de soare direct."),
    "aloe": (14, "Ridicata", "Rezistentă la secetă; necesită multă lumină și drenaj foarte bun."),
}


def _fallback_plant_care(species_name: str) -> dict:
    """Genereaza recomandari botanice pe baza regulilor locale si cuvintelor-cheie."""
    normalized = species_name.strip().lower()

    for key, (days, light, tip) in LOCAL_BOTANICAL_KNOWLEDGE.items():
        if key in normalized:
            return {
                "species": species_name.strip(),
                "watering_frequency_days": days,
                "light_requirement": light,
                "care_tip": tip,
                "source": "AI Botanical Fallback (Offline Ready)",
            }

    # Reguli euristice generale dupa cuvinte-cheie
    if any(word in normalized for word in ["palm", "dracaena", "yucca", "zamioculcas"]):
        days, light = 10, "Medie"
        tip = "Plantă decorativă rezistentă; lasă stratul superior al solului să se usuce între udări."
    elif any(word in normalized for word in ["ieder", "calathea", "maranta", "fittonia"]):
        days, light = 4, "Scazuta"
        tip = "Preferă lumina difuză și un nivel constant de umiditate."
    else:
        days, light = 7, "Medie"
        tip = "Recomandare standard pentru plante de apartament: lumină indirectă și udare săptămânală."

    return {
        "species": species_name.strip(),
        "watering_frequency_days": days,
        "light_requirement": light,
        "care_tip": tip,
        "source": "AI Botanical Fallback (Offline Ready)",
    }


def suggest_plant_care_with_ai(species_name: str) -> dict:
    """Interogheaza Gemini API pentru nevoile plantei, cu fallback automat."""
    api_key = _get_gemini_api_key()
    if not api_key:
        return _fallback_plant_care(species_name)

    prompt = (
        f"Ești un expert botanist. Pentru planta '{species_name}', returnează STRICT un obiect JSON valid "
        "fără markdown sau alt text, cu exact aceste chei: "
        '{"watering_frequency_days": <intreg intre 1 si 60>, '
        '"light_requirement": <una dintre valorile exacte: "Scazuta", "Medie", "Ridicata">, '
        '"care_tip": <un sfat practic scurt in romana de maxim 140 caractere>}.'
    )

    payload = json.dumps(
        {"contents": [{"parts": [{"text": prompt}]}]}
    ).encode("utf-8")

    candidate_models = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
    last_error = None

    for model_name in candidate_models:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent?key={api_key}"
        )
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_data = json.loads(resp.read().decode("utf-8"))
                text = raw_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                parsed = json.loads(text)

                days = max(1, min(365, int(parsed.get("watering_frequency_days", 7))))
                light = parsed.get("light_requirement", "Medie")
                if light not in {"Scazuta", "Medie", "Ridicata"}:
                    light = "Medie"
                tip = str(parsed.get("care_tip", "Îngrijire standard de apartament."))[:200]

                return {
                    "species": species_name.strip(),
                    "watering_frequency_days": days,
                    "light_requirement": light,
                    "care_tip": tip,
                    "source": f"Gemini AI ({model_name})",
                }
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code == 404:
                continue
            break
        except Exception as exc:
            last_error = exc
            break

    print(f"[AI Fallback activat] Motiv: {last_error}")
    return _fallback_plant_care(species_name)

def calculate_user_level(xp: int) -> dict:
    """Calculeaza rangul gradinarului si progresul catre urmatorul nivel."""
    levels = [
        (0, "🌱 Începător", 30),
        (30, "🌿 Grădinar Amator", 70),
        (70, "🌳 Botanist", 150),
        (150, "👑 Maestru al Junglei", None),
    ]

    current_title = levels[0][1]
    min_xp = 0
    next_xp = 30

    for lvl_min, title, lvl_next in levels:
        if xp >= lvl_min:
            current_title = title
            min_xp = lvl_min
            next_xp = lvl_next

    if next_xp is None:
        progress_percent = 100
        xp_to_next = 0
    else:
        span = next_xp - min_xp
        earned = xp - min_xp
        progress_percent = min(100, max(0, int((earned / span) * 100)))
        xp_to_next = next_xp - xp

    return {
        "xp": xp,
        "title": current_title,
        "next_xp": next_xp,
        "xp_to_next": xp_to_next,
        "progress_percent": progress_percent,
    }


def get_garden_stats(enriched_plants: list[dict]) -> dict:
    """Calculeaza indicatorii KPI ai gradinii din plantele active si baza de date."""
    active_count = len(enriched_plants)
    attention_needed = sum(
        1 for p in enriched_plants if p["health_status"] in {"Însetat", "Risc"}
    )

    with get_connection() as conn:
        total_waterings = conn.execute(
            "SELECT COUNT(*) AS cnt FROM care_logs WHERE action = 'Udare'"
        ).fetchone()["cnt"]
        cemetery_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM plants WHERE is_alive = 0"
        ).fetchone()["cnt"]

    total_ever = active_count + cemetery_count
    survival_rate = round((active_count / total_ever) * 100) if total_ever > 0 else 100

    return {
        "active_count": active_count,
        "attention_needed": attention_needed,
        "total_waterings": total_waterings,
        "survival_rate": survival_rate,
    }


def get_care_logs(limit: int = 50) -> list[dict]:
    """Returneaza istoricul cronologic al actiunilor din care_logs."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.id, c.action, c.action_date, c.xp_change,
                   p.name AS plant_name, p.species AS plant_species, p.is_alive
            FROM care_logs c
            JOIN plants p ON p.id = c.plant_id
            ORDER BY c.action_date DESC, c.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [dict(row) for row in rows]

def restore_plant_from_cemetery(
    plant_id: int,
    today: date | None = None,
) -> dict | None:
    """Restaureaza o planta din Cimitir inapoi in gradina activa."""
    current_date = today or date.today()
    today_iso = current_date.isoformat()

    with get_connection() as conn:
        plant = conn.execute(
            "SELECT * FROM plants WHERE id = ? AND is_alive = 0",
            (plant_id,),
        ).fetchone()

        if not plant:
            return None

        conn.execute(
            """
            UPDATE plants
            SET is_alive = 1, death_reason = NULL, death_date = NULL, last_watered = ?
            WHERE id = ?
            """,
            (today_iso, plant_id),
        )

        conn.execute(
            """
            INSERT INTO care_logs (plant_id, action, action_date, xp_change)
            VALUES (?, ?, ?, ?)
            """,
            (plant_id, "Restaurată din Cimitir", today_iso, 0),
        )

        conn.commit()
        return {"id": plant_id, "name": plant["name"], "species": plant["species"]}