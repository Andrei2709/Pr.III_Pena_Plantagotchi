from datetime import date, timedelta
from app.database import get_connection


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
) -> int:
    """Calculeaza variatia de XP la udare: +10 XP la timp, -5 XP la intarziere."""
    current_date = today or date.today()
    last_watered = date.fromisoformat(last_watered_str)
    due_date = last_watered + timedelta(days=watering_frequency_days)

    if current_date <= due_date:
        return 10
    return -5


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

        xp_change = calculate_watering_xp(
            last_watered_str=plant["last_watered"],
            watering_frequency_days=plant["watering_frequency_days"],
            today=current_date,
        )

        # Actualizam data ultimei udari
        conn.execute(
            "UPDATE plants SET last_watered = ? WHERE id = ?",
            (today_iso, plant_id),
        )

        # Salvam actiunea in istoricul care_logs
        conn.execute(
            """
            INSERT INTO care_logs (plant_id, action, action_date, xp_change)
            VALUES (?, ?, ?, ?)
            """,
            (plant_id, "Udare", today_iso, xp_change),
        )

        # Actualizam XP-ul utilizatorului (minim 0 XP)
        user = conn.execute(
            "SELECT xp FROM users WHERE id = ?", (plant["user_id"],)
        ).fetchone()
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
