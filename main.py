from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional

import models
import schemas
from database import engine, get_db

# Cria as tabelas no banco de dados automaticamente ao iniciar
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="EduSchedule AI - Fase 1",
    description="API para cadastro e consulta de disponibilidade docente"
)

# 1. ROTA POST: Cadastrar Professor + Seus Horários
@app.post("/professores/", response_model=schemas.ProfessorResponse, status_code=201)
def criar_professor(professor: schemas.ProfessorCreate, db: Session = Depends(get_db)):
    # Verifica se o e-mail já existe
    db_prof_existente = db.query(models.Professor).filter(models.Professor.email == professor.email).first()
    if db_prof_existente:
        raise HTTPException(status_code=400, detail="E-mail já cadastrado no sistema.")

    # Cria o registro do professor
    novo_professor = models.Professor(
        nome=professor.nome,
        disciplina=professor.disciplina,
        email=professor.email
    )
    db.add(novo_professor)
    db.commit()
    db.refresh(novo_professor)

    # Cadastra os dias e horários vinculados a este professor
    for disp in professor.disponibilidades:
        nova_disp = models.Disponibilidade(
            professor_id=novo_professor.id,
            dia_semana=disp.dia_semana,
            hora_inicio=disp.hora_inicio,
            hora_fim=disp.hora_fim
        )
        db.add(nova_disp)
    
    db.commit()
    db.refresh(novo_professor)
    return novo_professor

# 2. ROTA GET: Listar todos os professores e seus horários
@app.get("/professores/", response_model=List[schemas.ProfessorResponse])
def listar_professores(db: Session = Depends(get_db)):
    return db.query(models.Professor).all()

# 3. ROTA GET (PESQUISA): Buscar professores disponíveis por filtro
@app.get("/pesquisa/disponibilidade/")
def pesquisar_disponibilidade(
    dia: Optional[str] = Query(None, description="Ex: Segunda-feira"),
    disciplina: Optional[str] = Query(None, description="Ex: Matemática"),
    apenas_livres: bool = Query(True, description="Filtrar apenas horários não alocados"),
    db: Session = Depends(get_db)
):
    query = db.query(models.Disponibilidade).join(models.Professor)

    if dia:
        query = query.filter(models.Disponibilidade.dia_semana.ilike(f"%{dia}%"))
    if disciplina:
        query = query.filter(models.Professor.disciplina.ilike(f"%{disciplina}%"))
    if apenas_livres:
        query = query.filter(models.Disponibilidade.alocado == False)

    resultados = query.all()

    # Formata a resposta de forma limpa
    return [
        {
            "professor_id": r.professor.id,
            "nome": r.professor.nome,
            "disciplina": r.professor.disciplina,
            "dia_semana": r.dia_semana,
            "horario": f"{r.hora_inicio} às {r.hora_fim}",
            "status": "Livre" if not r.alocado else "Alocado"
        }
        for r in resultados
    ]
