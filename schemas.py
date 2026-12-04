from pydantic import BaseModel, Field
from typing import List

class DisponibilidadeBase(BaseModel):
    dia_semana: str = Field(..., example="Segunda-feira")
    hora_inicio: str = Field(..., example="08:00")
    hora_fim: str = Field(..., example="12:00")

class DisponibilidadeCreate(DisponibilidadeBase):
    pass

class DisponibilidadeResponse(DisponibilidadeBase):
    id: int
    alocado: bool

    class Config:
        from_attributes = True

class ProfessorCreate(BaseModel):
    nome: str = Field(..., example="Carlos Silva")
    disciplina: str = Field(..., example="Matemática")
    email: str = Field(..., example="carlos.silva@escola.com")
    disponibilidades: List[DisponibilidadeCreate]

class ProfessorResponse(BaseModel):
    id: int
    nome: str
    disciplina: str
    email: str
    disponibilidades: List[DisponibilidadeResponse]

    class Config:
        from_attributes = True