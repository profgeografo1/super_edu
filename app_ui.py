import streamlit as st
import pandas as pd
from datetime import time

import models
import analytics
import ai_agent
from database import engine, SessionLocal

models.Base.metadata.create_all(bind=engine)

st.set_page_config(
    page_title="EduSchedule AI - Gestão Docente",
    page_icon="🎓",
    layout="wide"
)

def get_session():
    return SessionLocal()

with st.sidebar:
    st.title("🎓 EduSchedule AI")
    st.caption("Gestão Inteligente de Horários e Substituições")
    st.divider()

    st.subheader("⚙️ Configuração dos Motores de IA")
    preferencia_ia = st.selectbox(
        "Prioridade de Execução (Failover)",
        options=["auto", "ollama"],
        format_func=lambda x: "Automático (Gemini → Ollama → Local)" if x == "auto" else "Local Primeiro (Ollama → Gemini → Local)"
    )

    gemini_key = st.text_input(
        "Chave API Google Gemini (Opcional)",
        type="password",
        help="Deixe em branco para usar o Ollama ou o motor semântico offline."
    )

    modelo_ollama = st.text_input(
        "Modelo Open Source (Ollama)",
        value="llama3.2",
        help="Ex: llama3.2, qwen2.5, mistral"
    )

    st.divider()
    st.info("💡 **Redundância Ativa:** Se um motor de IA estiver offline ou sem chave, o próximo nível assume automaticamente.")

st.header("Sistema de Gestão de Disponibilidade e Pesquisa Escolar")

aba_ia, aba_cadastro, aba_analytics, aba_lista = st.tabs([
    "🤖 Assistente IA (Pesquisa)",
    "➕ Cadastrar Professor",
    "📊 Painel Analítico & Substitutos",
    "📋 Quadro Geral de Professores"
])

with aba_ia:
    st.subheader("Consulta Inteligente em Linguagem Natural")
    st.write("Pergunte sobre substituições, horários livres, carga horária ou cobertura por disciplina.")

    col_sug1, col_sug2, col_sug3 = st.columns(3)
    pergunta_sugerida = ""
    if col_sug1.button("🔍 Quem está livre na Segunda às 09:30?"):
        pergunta_sugerida = "Quem está livre na Segunda às 09:30?"
    if col_sug2.button("📐 Substituto de Matemática na Quarta"):
        pergunta_sugerida = "Preciso substituir um professor de Matemática na Quarta-feira, quem está disponível?"
    if col_sug3.button("⏱️ Resumo geral de disponibilidade"):
        pergunta_sugerida = "Quais professores têm horários livres cadastrados?"

    pergunta_usuario = st.text_input(
        "Digite sua pergunta para a coordenação:",
        value=pergunta_sugerida,
        placeholder="Ex: Quem de Geografia está livre na Sexta entre 08:00 e 10:00?"
    )

    if st.button("Consultar Assistente", type="primary"):
        if not pergunta_usuario.strip():
            st.warning("Por favor, digite uma pergunta antes de consultar.")
        else:
            db = get_session()
            try:
                with st.spinner("Consultando base de dados e motores de IA..."):
                    resultado = ai_agent.responder_pergunta_ia(
                        pergunta=pergunta_usuario,
                        db=db,
                        api_key=gemini_key if gemini_key.strip() else None,
                        modelo_ollama=modelo_ollama.strip() or "llama3.2",
                        preferencia=preferencia_ia
                    )

                st.success(f"**Motor utilizado:** {resultado.get('motor_utilizado')}")
                st.markdown(f"### Resposta:\n{resultado.get('resposta')}")

                if resultado.get("dados_estruturados"):
                    st.write("**Registros correspondentes encontrados:**")
                    st.dataframe(pd.DataFrame(resultado["dados_estruturados"]), use_container_width=True)

                if resultado.get("historico_failover"):
                    with st.expander("Ver log técnico de redundância (Failover)"):
                        for log in resultado["historico_failover"]:
                            st.write(f"- {log}")
            finally:
                db.close()

with aba_cadastro:
    st.subheader("Novo Cadastro Docente")

    with st.form("form_cadastro_professor", clear_on_submit=True):
        col1, col2, col3 = st.columns(3)
        nome = col1.text_input("Nome Completo *", placeholder="Ex: Prof. Carlos Silva")
        disciplina = col2.text_input("Disciplina Principal *", placeholder="Ex: Geografia")
        email = col3.text_input("E-mail Institucional *", placeholder="carlos.silva@escola.com")

        st.markdown("#### Disponibilidade Semanal")
        st.caption("Selecione os dias e defina a janela de horário livre para pesquisa/substituição:")

        dias_semana = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado"]
        dias_selecionados = st.multiselect("Dias disponíveis *", options=dias_semana, default=["Segunda-feira"])

        col_h1, col_h2 = st.columns(2)
        hora_inicio = col_h1.time_input("Horário de Início *", value=time(8, 0))
        hora_fim = col_h2.time_input("Horário de Término *", value=time(12, 0))

        enviado = st.form_submit_button("Salvar Professor no Banco de Dados", type="primary")

        if enviado:
            if not nome.strip() or not disciplina.strip() or not email.strip():
                st.error("Preencha todos os campos obrigatórios (Nome, Disciplina e E-mail).")
            elif not dias_selecionados:
                st.error("Selecione pelo menos um dia da semana.")
            elif hora_fim <= hora_inicio:
                st.error("O horário de término deve ser posterior ao horário de início.")
            else:
                db = get_session()
                try:
                    existente = db.query(models.Professor).filter(models.Professor.email == email.strip()).first()
                    if existente:
                        st.error(f"O e-mail '{email}' já está cadastrado no sistema.")
                    else:
                        novo_prof = models.Professor(
                            nome=nome.strip(),
                            disciplina=disciplina.strip(),
                            email=email.strip()
                        )
                        db.add(novo_prof)
                        db.flush()

                        for dia in dias_selecionados:
                            nova_disp = models.Disponibilidade(
                                professor_id=novo_prof.id,
                                dia_semana=dia,
                                hora_inicio=hora_inicio.strftime("%H:%M"),
                                hora_fim=hora_fim.strftime("%H:%M")
                            )
                            db.add(nova_disp)

                        db.commit()
                        st.success(f"Professor(a) **{nome}** cadastrado(a) com sucesso!")
                except Exception as e:
                    db.rollback()
                    st.error(f"Erro ao salvar no banco de dados: {str(e)}")
                finally:
                    db.close()

with aba_analytics:
    st.subheader("Busca Exata de Substituto por Janela de Horário")

    col_b1, col_b2, col_b3, col_b4 = st.columns(4)
    dia_busca = col_b1.selectbox("Dia da Semana", ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado"])
    inicio_busca = col_b2.time_input("Início da Aula", value=time(9, 0), key="busca_ini")
    fim_busca = col_b3.time_input("Fim da Aula", value=time(11, 0), key="busca_fim")
    disc_busca = col_b4.text_input("Disciplina (Opcional)", placeholder="Ex: Matemática")

    if st.button("Buscar Substitutos Compatíveis"):
        db = get_session()
        try:
            res_sub = analytics.buscar_substituto_por_janela(
                db=db,
                dia=dia_busca,
                hora_inicio=inicio_busca.strftime("%H:%M"),
                hora_fim=fim_busca.strftime("%H:%M"),
                disciplina=disc_busca.strip() if disc_busca.strip() else None
            )
            if isinstance(res_sub, dict) and "mensagem" in res_sub:
                st.info(res_sub["mensagem"])
            elif res_sub:
                st.dataframe(pd.DataFrame(res_sub), use_container_width=True)
            else:
                st.warning("Nenhum substituto encontrado para essa janela exata.")
        finally:
            db.close()

    st.divider()
    col_m1, col_m2 = st.columns(2)

    db = get_session()
    try:
        with col_m1:
            st.subheader("Matriz de Cobertura Semanal")
            matriz = analytics.gerar_matriz_disponibilidade(db)
            if isinstance(matriz, dict) and "mensagem" in matriz:
                st.info(matriz["mensagem"])
            else:
                st.dataframe(pd.DataFrame(matriz), use_container_width=True)

        with col_m2:
            st.subheader("Carga Horária Disponível por Docente")
            carga = analytics.relatorio_carga_horaria(db)
            if isinstance(carga, dict) and "mensagem" in carga:
                st.info(carga["mensagem"])
            else:
                st.dataframe(pd.DataFrame(carga), use_container_width=True)
    finally:
        db.close()

with aba_lista:
    st.subheader("Professores e Horários Cadastrados")
    if st.button("🔄 Atualizar Lista"):
        st.rerun()

    db = get_session()
    try:
        df_completo = analytics.carregar_dataframe_completo(db)
        if df_completo.empty:
            st.info("Nenhum professor cadastrado ainda. Utilize a aba 'Cadastrar Professor'.")
        else:
            colunas_exibir = ["professor_id", "professor", "disciplina", "dia_semana", "hora_inicio", "hora_fim", "duracao_horas", "status"]
            st.dataframe(df_completo[colunas_exibir], use_container_width=True)
    finally:
        db.close()
