import pandas as pd
from sqlalchemy.orm import Session
import models

def carregar_dataframe_completo(db: Session) -> pd.DataFrame:
    """Extrai dados relacionais do SQLite e consolida em um DataFrame do Pandas."""
    query = db.query(
        models.Professor.id.label("professor_id"),
        models.Professor.nome.label("professor"),
        models.Professor.disciplina,
        models.Professor.email,
        models.Disponibilidade.id.label("disponibilidade_id"),
        models.Disponibilidade.dia_semana,
        models.Disponibilidade.hora_inicio,
        models.Disponibilidade.hora_fim,
        models.Disponibilidade.alocado
    ).join(models.Disponibilidade, models.Professor.id == models.Disponibilidade.professor_id)

    df = pd.read_sql(query.statement, db.bind)
    
    if df.empty:
        return df

    # Converte horários de texto ("08:00") para minutos desde 00:00 para cálculos precisos
    def para_minutos(hora_str: str) -> int:
        h, m = map(int, hora_str.split(":"))
        return h * 60 + m

    df["inicio_min"] = df["hora_inicio"].apply(para_minutos)
    df["fim_min"] = df["hora_fim"].apply(para_minutos)
    df["duracao_horas"] = ((df["fim_min"] - df["inicio_min"]) / 60).round(2)
    df["status"] = df["alocado"].apply(lambda x: "Alocado" if x else "Livre")
    
    return df


def gerar_matriz_disponibilidade(db: Session) -> dict:
    """Cria uma tabela cruzada (Disciplina x Dia da Semana) contando professores livres."""
    df = carregar_dataframe_completo(db)
    if df.empty:
        return {"mensagem": "Nenhum dado cadastrado para análise."}

    df_livres = df[df["alocado"] == False]
    if df_livres.empty:
        return {"mensagem": "Não há horários livres no momento."}

    matriz = pd.pivot_table(
        df_livres,
        values="professor",
        index="disciplina",
        columns="dia_semana",
        aggfunc=lambda nomes: ", ".join(nomes.unique()),
        fill_value="Sem cobertura"
    )
    return matriz.to_dict(orient="index")


def buscar_substituto_por_janela(db: Session, dia: str, inicio: str, fim: str, disciplina: str = None) -> list:
    """Encontra professores livres que cobrem integralmente a janela de horário solicitada."""
    df = carregar_dataframe_completo(db)
    if df.empty:
        return []

    def para_minutos(hora_str: str) -> int:
        h, m = map(int, hora_str.split(":"))
        return h * 60 + m

    req_inicio = para_minutos(inicio)
    req_fim = para_minutos(fim)

    # Filtra: mesmo dia, status Livre, e o bloco do professor cobre o horário pedido
    filtro = (
        (df["dia_semana"].str.lower().str.contains(dia.lower())) &
        (df["alocado"] == False) &
        (df["inicio_min"] <= req_inicio) &
        (df["fim_min"] >= req_fim)
    )

    if disciplina:
        filtro = filtro & (df["disciplina"].str.lower().str.contains(disciplina.lower()))

    candidatos = df[filtro][["professor_id", "professor", "disciplina", "dia_semana", "hora_inicio", "hora_fim", "duracao_horas"]]
    return candidatos.to_dict(orient="records")


def relatorio_carga_horaria(db: Session) -> list:
    """Calcula o total de horas ofertadas (livres e alocadas) por professor."""
    df = carregar_dataframe_completo(db)
    if df.empty:
        return []

    resumo = df.groupby(["professor", "disciplina", "status"])["duracao_horas"].sum().unstack(fill_value=0).reset_index()
    
    # Garante que ambas as colunas existam mesmo se ninguém estiver alocado ainda
    if "Livre" not in resumo.columns:
        resumo["Livre"] = 0.0
    if "Alocado" not in resumo.columns:
        resumo["Alocado"] = 0.0

    resumo["Total_Horas"] = resumo["Livre"] + resumo["Alocado"]
    return resumo.to_dict(orient="records")