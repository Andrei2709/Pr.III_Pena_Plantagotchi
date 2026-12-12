from datetime import date
from typing import Optional
from pydantic import BaseModel, Field


class PlantCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, examples=["Spike"])
    species: str = Field(..., min_length=1, max_length=100, examples=["Cactus"])
    watering_frequency_days: int = Field(..., gt=0, le=365, examples=[14])
    light_requirement: str = Field(default="Medie", examples=["Ridicata"])
    last_watered: Optional[str] = Field(
        default=None,
        description="Data ultimei udari in format YYYY-MM-DD (implicit azi)",
        examples=[date.today().isoformat()],
    )


class PlantResponse(BaseModel):
    id: int
    user_id: int
    name: str
    species: str
    watering_frequency_days: int
    light_requirement: str
    last_watered: str
    is_alive: bool
    next_watering_date: str
    days_remaining: int
    health_status: str
    badge_color: str
    status_label: str


class PlantBuryRequest(BaseModel):
    death_reason: str = Field(
        default="Uscare / Udare ratată",
        min_length=1,
        max_length=200,
        examples=["Uscare din lipsa apei"],
    )


class CemeteryPlantResponse(BaseModel):
    id: int
    name: str
    species: str
    last_watered: str
    death_reason: str
    death_date: str

class AIPlantCareRequest(BaseModel):
    species: str = Field(..., min_length=2, max_length=100, examples=["Lavandă"])


class AIPlantCareResponse(BaseModel):
    species: str
    watering_frequency_days: int
    light_requirement: str
    care_tip: str
    source: str
