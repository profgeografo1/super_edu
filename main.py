from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from typing import List, Optional

import models
import schemas
import analytics
import ai_agent
from database import engine, get_db

# Cria o arquivo eduschedule.db e todas as tabelas automaticamente ao iniciar
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="EduSchedule AI",
    description="API para cadastro, análise com Pandas e pesquisa inteligente de disponibilidade docente"
)

# 0. ROTA RAIZ: Redireciona automaticamente para o painel visual (/docs)
@app.get("/", include_in_schema=False)
def redirecionar_para_docs():
    return RedirectResponse(url="/docs")


# --- ROTAS DA FASE 1: CADASTRO E CONSULTA ---

# 1. ROTA POST: Cadastrar Professor + Seus Horários (Com gravação garantida)
@app.post("/professores/", response_model=schemas.ProfessorResponse, status_code=201, tags=["Cadastro"])
def criar_professor(professor: schemas.ProfessorCreate, db: Session = Depends(get_db)):
    try:
        db_prof_existente = db.query(models.Professor).filter(models.Professor.email == professor.email).first()
        if db_prof_existente:
            raise HTTPException(status_code=400, detail="E-mail já cadastrado no sistema.")

        novo_professor = models.Professor(
            nome=professor.nome,
            disciplina=professor.disciplina,
            email=professor.email
        )
        db.add(novo_professor)
        db.flush()  # Gera o ID do professor imediatamente antes de salvar os horários

        for disp in professor.disponibilidades:
            nova_disp = models.Disponibilidade(
                professor_id=novo_professor.id,
                dia_semana=disp.dia_semana,
                hora_inicio=disp.hora_inicio,
                hora_fim=disp.hora_fim
            )
            db.add(nova_disp)
        
        db.commit()  # Efetiva a gravação no arquivo eduschedule.db
        db.refresh(novo_professor)
        return novo_professor

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Erro interno ao gravar no banco: {str(e)}")

# 2. ROTA GET: Listar todos os professores e seus horários
@app.get("/professores/", response_model=List[schemas.ProfessorResponse], tags=["Cadastro"])
def listar_professores(db: Session = Depends(get_db)):
    return db.query(models.Professor).all()

# 3. ROTA GET (PESQUISA BÁSICA): Buscar professores disponíveis por filtro
@app.get("/pesquisa/disponibilidade/", tags=["Pesquisa"])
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


# --- ROTAS DA FASE 2: ANÁLISE COM PANDAS ---

@app.get("/analytics/matriz-cobertura/", tags=["Análise Pandas"])
def obter_matriz_cobertura(db: Session = Depends(get_db)):
    return analytics.gerar_matriz_disponibilidade(db)

@app.get("/analytics/buscar-substituto/", tags=["Análise Pandas"])
def buscar_substituto(
    dia: str = Query(..., description="Ex: Segunda-feira"),
    hora_inicio: str = Query(..., description="Ex: 09:00"),
    hora_fim: str = Query(..., description="Ex: 11:00"),
    disciplina: Optional[str] = Query(None, description="Opcional: filtrar por disciplina"),
    db: Session = Depends(get_db)
):
    return analytics.buscar_substituto_por_janela(db, dia, hora_inicio, hora_fim, disciplina)

@app.get("/analytics/carga-horaria/", tags=["Análise Pandas"])
def obter_carga_horaria(db: Session = Depends(get_db)):
    return analytics.relatorio_carga_horaria(db)


# --- ROTA DA FASE 3: PESQUISA INTELIGENTE COM IA (COM REDUNDÂNCIA) ---

@app.get("/ia/perguntar/", tags=["Inteligência Artificial"])
def perguntar_ao_assistente(
    pergunta: str = Query(..., description="Ex: Quem de Matemática está livre na Segunda às 10:00?"),
    preferencia: str = Query("auto", description="Ordem de tentativa: 'auto' (Gemini -> Ollama -> Local) ou 'ollama' (Ollama -> Gemini -> Local)"),
    modelo_ollama: str = Query("llama3.2", description="Nome do modelo open source no Ollama (ex: llama3.2, qwen2.5, mistral)"),
    gemini_api_key: Optional[str] = Query(None, description="Chave gratuita do Google AI Studio (opcional)"),
    db: Session = Depends(get_db)
):
    return ai_agent.responder_pergunta_ia(
        pergunta=pergunta,
        db=db,
        api_key=gemini_api_key,
        modelo_ollama=modelo_ollama,
        preferencia=preferencia
    )