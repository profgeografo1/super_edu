import os
import re
import pandas as pd
from sqlalchemy.orm import Session
import analytics

try:
    from google import genai
    GEMINI_SDK_OK = True
except ImportError:
    GEMINI_SDK_OK = False

try:
    import ollama
    OLLAMA_SDK_OK = True
except ImportError:
    OLLAMA_SDK_OK = False


def _gerar_prompt_sistema(tabela_markdown: str, pergunta: str) -> str:
    return f"""
Você é o assistente inteligente de gestão escolar do sistema EduSchedule AI.
Abaixo está a tabela atualizada extraída do banco de dados de disponibilidade dos professores:

{tabela_markdown}

Pergunta do coordenador pedagógico: "{pergunta}"

Instruções:
1. Responda em português de forma clara, objetiva e prestativa.
2. Considere apenas professores com status "Livre" quando a pergunta for sobre cobertura, aula vaga ou substituição.
3. Verifique cuidadosamente se o intervalo de horário pedido cabe dentro de hora_inicio e hora_fim do professor.
4. Se nenhum professor atender exatamente aos critérios, informe claramente e sugira a alternativa mais próxima disponível na tabela.
"""


def _consultar_gemini(prompt: str, api_key: str) -> str:
    if not GEMINI_SDK_OK:
        raise RuntimeError("Biblioteca google-genai não instalada.")
    if not api_key:
        raise ValueError("Chave GEMINI_API_KEY não fornecida.")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    if not response.text:
        raise RuntimeError("Resposta vazia retornada pelo Gemini.")
    return response.text


def _consultar_ollama(prompt: str, modelo_local: str = "llama3.2", host_ollama: str = None) -> str:
    if not OLLAMA_SDK_OK:
        raise RuntimeError("Biblioteca ollama não instalada.")

    url_servidor = host_ollama or os.getenv("OLLAMA_HOST", "http://localhost:11434")
    client = ollama.Client(host=url_servidor)
    
    response = client.chat(
        model=modelo_local,
        messages=[{"role": "user", "content": prompt}],
    )
    return response["message"]["content"]


def _consultar_motor_semantico_local(df: pd.DataFrame, df_contexto: pd.DataFrame, pergunta: str) -> dict:
    pergunta_lower = pergunta.lower()
    df_filtrado = df_contexto.copy()

    if any(p in pergunta_lower for p in ["livre", "disponível", "disponivel", "substituir", "substituto", "vaga", "cobrir"]):
        df_filtrado = df_filtrado[df_filtrado["status"] == "Livre"]

    dias_mapa = {
        "segunda": "segunda", "terça": "terça", "terca": "terça",
        "quarta": "quarta", "quinta": "quinta", "sexta": "sexta",
        "sábado": "sábado", "sabado": "sábado"
    }
    dia_encontrado = None
    for chave_dia, valor_dia in dias_mapa.items():
        if chave_dia in pergunta_lower:
            dia_encontrado = valor_dia
            df_filtrado = df_filtrado[df_filtrado["dia_semana"].str.lower().str.contains(valor_dia)]
            break

    disc_encontrada = None
    for disc in df_contexto["disciplina"].unique():
        if disc.lower() in pergunta_lower:
            disc_encontrada = disc
            df_filtrado = df_filtrado[df_filtrado["disciplina"].str.lower() == disc.lower()]
            break

    match_hora = re.search(r'(\d{1,2})[:h](\d{2})?', pergunta_lower)
    hora_encontrada = None
    if match_hora:
        h = int(match_hora.group(1))
        m = int(match_hora.group(2)) if match_hora.group(2) else 0
        minutos_alvo = h * 60 + m
        hora_encontrada = f"{h:02d}:{m:02d}"

        ids_validos = df[
            (df["inicio_min"] <= minutos_alvo) & (df["fim_min"] >= minutos_alvo)
        ]["disponibilidade_id"]
        df_filtrado = df_filtrado[df_filtrado["disponibilidade_id"].isin(ids_validos)]

    resultados = df_filtrado.to_dict(orient="records")

    if not resultados:
        resumo = "Não encontrei nenhum professor livre que atenda simultaneamente aos critérios da sua pergunta."
    else:
        nomes = [f"{r['professor']} ({r['disciplina']} - {r['dia_semana']} das {r['hora_inicio']} às {r['hora_fim']})" for r in resultados]
        resumo = f"Encontrei {len(resultados)} opção(ões) compatível(is): " + "; ".join(nomes) + "."

    return {
        "resposta": resumo,
        "filtros_detectados": {"dia": dia_encontrado, "disciplina": disc_encontrada, "horario": hora_encontrada},
        "dados_estruturados": resultados
    }


def responder_pergunta_ia(
    pergunta: str,
    db: Session,
    api_key: str = None,
    modelo_ollama: str = "llama3.2",
    preferencia: str = "auto"
) -> dict:
    df = analytics.carregar_dataframe_completo(db)
    if df.empty:
        return {
            "motor_utilizado": "Nenhum",
            "pergunta": pergunta,
            "resposta": "Ainda não existem professores cadastrados no banco de dados."
        }

    colunas_uteis = ["professor_id", "professor", "disciplina", "dia_semana", "hora_inicio", "hora_fim", "duracao_horas", "status"]
    df_contexto = df[colunas_uteis]
    tabela_texto = df_contexto.to_markdown(index=False)
    prompt = _gerar_prompt_sistema(tabela_texto, pergunta)

    chave_gemini = api_key or os.getenv("GEMINI_API_KEY")
    log_tentativas = []

    if preferencia == "ollama":
        ordem_motores = ["ollama", "gemini"]
    else:
        ordem_motores = ["gemini", "ollama"]

    for motor in ordem_motores:
        if motor == "gemini":
            try:
                resposta_texto = _consultar_gemini(prompt, chave_gemini)
                return {
                    "motor_utilizado": "Nível 1: Google Gemini 2.5 Flash (Nuvem)",
                    "pergunta": pergunta,
                    "resposta": resposta_texto,
                    "historico_failover": log_tentativas
                }
            except Exception as e:
                log_tentativas.append(f"Gemini indisponível ({str(e)}) -> acionando próximo motor.")

        elif motor == "ollama":
            try:
                resposta_texto = _consultar_ollama(prompt, modelo_local=modelo_ollama)
                return {
                    "motor_utilizado": f"Nível 2: Ollama Open Source ({modelo_ollama})",
                    "pergunta": pergunta,
                    "resposta": resposta_texto,
                    "historico_failover": log_tentativas
                }
            except Exception as e:
                log_tentativas.append(f"Ollama indisponível ({str(e)}) -> acionando contingência local.")

    resultado_local = _consultar_motor_semantico_local(df, df_contexto, pergunta)
    return {
        "motor_utilizado": "Nível 3: Motor Semântico Local (Pandas NLP - Contingência Offline)",
        "pergunta": pergunta,
        "resposta": resultado_local["resposta"],
        "filtros_detectados": resultado_local["filtros_detectados"],
        "dados_estruturados": resultado_local["dados_estruturados"],
        "historico_failover": log_tentativas
    }
