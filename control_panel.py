import os
import sys
import time
import threading
import subprocess
import urllib.request
import urllib.error
from collections import deque
from datetime import datetime
import streamlit as st

# Configurações de portas
CONTROL_PORT = 9000
STREAMLIT_PORT = 8501
FASTAPI_PORT = 8000

STREAMLIT_URL = f"http://127.0.0.1:{STREAMLIT_PORT}"
FASTAPI_URL = f"http://127.0.0.1:{FASTAPI_PORT}"

VENV_PYTHON = os.path.join(".venv", "bin", "python")
PYTHON_EXEC = VENV_PYTHON if os.path.exists(VENV_PYTHON) else sys.executable

st.set_page_config(
    page_title="EduSchedule AI - Console de Controle & Logs",
    page_icon="🖥️",
    layout="wide"
)


class GerenciadorSistema:
    """Gerencia subprocessos (Streamlit + FastAPI) e captura logs em tempo real sem travar buffers."""

    def __init__(self, max_logs: int = 300):
        self.proc_ui = None
        self.proc_api = None
        self.logs = deque(maxlen=max_logs)
        self.lock = threading.Lock()

    def registrar_log(self, origem: str, mensagem: str):
        agora = datetime.now().strftime("%H:%M:%S")
        linha = f"[{agora}] [{origem}] {mensagem.rstrip()}"
        with self.lock:
            self.logs.append(linha)

    def _ler_stream_processo(self, processo: subprocess.Popen, origem: str):
        """Thread dedicada para drenar stdout/stderr e evitar bloqueio de buffer."""
        try:
            for linha in iter(processo.stdout.readline, ""):
                if linha:
                    self.registrar_log(origem, linha)
            processo.stdout.close()
        except Exception as e:
            self.registrar_log("SISTEMA", f"Leitor de log ({origem}) encerrado: {e}")

    def iniciar_tudo(self):
        if not os.path.exists("app_ui.py"):
            self.registrar_log("ERRO", "Arquivo 'app_ui.py' não encontrado na raiz do projeto!")
            return

        # 1. Inicia FastAPI (porta 8000)
        if os.path.exists("main.py") and (self.proc_api is None or self.proc_api.poll() is not None):
            self.registrar_log("LAUNCHER", f"Iniciando API FastAPI na porta {FASTAPI_PORT}...")
            self.proc_api = subprocess.Popen(
                [PYTHON_EXEC, "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", str(FASTAPI_PORT)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )
            threading.Thread(
                target=self._ler_stream_processo,
                args=(self.proc_api, "API-8000"),
                daemon=True
            ).start()

        # 2. Inicia Streamlit App Principal (porta 8501)
        if self.proc_ui is None or self.proc_ui.poll() is not None:
            self.registrar_log("LAUNCHER", f"Iniciando EduSchedule AI (Streamlit) na porta {STREAMLIT_PORT}...")
            self.proc_ui = subprocess.Popen(
                [
                    PYTHON_EXEC, "-m", "streamlit", "run", "app_ui.py",
                    "--server.port", str(STREAMLIT_PORT),
                    "--server.headless", "true",
                    "--browser.gatherUsageStats", "false"
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )
            threading.Thread(
                target=self._ler_stream_processo,
                args=(self.proc_ui, "APP-8501"),
                daemon=True
            ).start()

    def parar_tudo(self):
        self.registrar_log("LAUNCHER", "Encerrando servidores ativos...")
        for nome, proc in [("APP-8501", self.proc_ui), ("API-8000", self.proc_api)]:
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                self.registrar_log("LAUNCHER", f"Serviço {nome} finalizado.")
        self.proc_ui = None
        self.proc_api = None

    def verificar_git(self, aplicar_pull: bool = False):
        if not os.path.isdir(".git"):
            self.registrar_log("GIT", "Pasta .git não encontrada.")
            return
        try:
            self.registrar_log("GIT", "Consultando repositório remoto (git fetch)...")
            subprocess.run(["git", "fetch", "--quiet"], check=True, timeout=10)
            local = subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
            remoto = subprocess.check_output(["git", "rev-parse", "@{u}"]).decode().strip()

            if local != remoto:
                self.registrar_log("GIT", "⚠️ Nova atualização disponível no GitHub!")
                if aplicar_pull:
                    saida = subprocess.check_output(["git", "pull"], stderr=subprocess.STDOUT).decode()
                    self.registrar_log("GIT", f"Atualização aplicada:\n{saida}")
            else:
                self.registrar_log("GIT", "✅ Sistema já está na versão mais recente.")
        except Exception as e:
            self.registrar_log("GIT-ERRO", f"Falha ao verificar atualizações: {e}")

    def testar_gets(self):
        rotas = [
            ("UI Principal (8501)", STREAMLIT_URL),
            ("API Professores (GET)", f"{FASTAPI_URL}/professores/"),
            ("API Analytics (GET)", f"{FASTAPI_URL}/analytics/carga-horaria/"),
            ("API IA Teste (GET)", f"{FASTAPI_URL}/ia/perguntar/?pergunta=status")
        ]
        self.registrar_log("HEALTH-GET", "Iniciando auditoria de rotas via GET...")
        for nome, url in rotas:
            try:
                req = urllib.request.Request(url, method="GET")
                with urllib.request.urlopen(req, timeout=8) as resp:
                    self.registrar_log("HEALTH-GET", f"✅ {nome} -> HTTP {resp.getcode()}")
            except urllib.error.HTTPError as e:
                self.registrar_log("HEALTH-ERRO", f"❌ {nome} -> HTTP {e.code} ({e.reason})")
            except Exception as e:
                self.registrar_log("HEALTH-OFF", f"⚪ {nome} -> Offline ou inacessível ({e})")

    def obter_logs_texto(self) -> str:
        with self.lock:
            if not self.logs:
                return "Aguardando inicialização ou eventos do sistema..."
            return "\n".join(self.logs)


@st.cache_resource
def get_gerenciador() -> GerenciadorSistema:
    """Mantém a instância única dos processos ativa entre recarregamentos da página."""
    return GerenciadorSistema()


gerenciador = get_gerenciador()

# --- CABEÇALHO ---
st.title("🖥️ EduSchedule AI — Painel de Ativação & Logs")
st.caption(f"Interpretador ativo: `{PYTHON_EXEC}`")

# --- LAYOUT DUPLO: CONTROLE À ESQUERDA | TERMINAL DE LOGS À DIREITA ---
col_controle, col_terminal = st.columns([1.1, 1.9], gap="large")

with col_controle:
    st.subheader("⚙️ Controle dos Servidores")

    ui_ativa = gerenciador.proc_ui is not None and gerenciador.proc_ui.poll() is None
    api_ativa = gerenciador.proc_api is not None and gerenciador.proc_api.poll() is None

    c_stat1, c_stat2 = st.columns(2)
    c_stat1.metric("App Principal (:8501)", "🟢 ONLINE" if ui_ativa else "🔴 PARADO")
    c_stat2.metric("API REST (:8000)", "🟢 ONLINE" if api_ativa else "🔴 PARADO")

    st.divider()

    # Botões de ativação
    btn1, btn2 = st.columns(2)
    if btn1.button("▶️ Iniciar Sistema", type="primary", use_container_width=True, disabled=ui_ativa):
        gerenciador.iniciar_tudo()
        time.sleep(1.5)
        st.rerun()

    if btn2.button("⏹️ Parar Sistema", use_container_width=True, disabled=not (ui_ativa or api_ativa)):
        gerenciador.parar_tudo()
        st.rerun()

    if st.button("🔄 Reiniciar Servidores", use_container_width=True):
        gerenciador.parar_tudo()
        time.sleep(1)
        gerenciador.iniciar_tudo()
        time.sleep(1.5)
        st.rerun()

    if ui_ativa:
        st.success(f"Sistema pronto! Acesse na porta **{STREAMLIT_PORT}** (aba 'Ports' do Codespaces ou `http://localhost:{STREAMLIT_PORT}`).")

    st.divider()
    st.subheader("🔍 Diagnóstico & Atualizações")

    d1, d2 = st.columns(2)
    if d1.button("🩺 Testar Rotas (GET)", use_container_width=True):
        gerenciador.testar_gets()
        st.rerun()

    if d2.button("📥 Checar Git", use_container_width=True):
        gerenciador.verificar_git(aplicar_pull=False)
        st.rerun()

    if st.button("⬆️ Baixar Atualização (Git Pull)", use_container_width=True):
        gerenciador.verificar_git(aplicar_pull=True)
        st.rerun()

with col_terminal:
    head_log, btn_log1, btn_log2 = st.columns([3, 1.2, 1])
    head_log.subheader("📟 Terminal & Logs ao Vivo")
    auto_refresh = btn_log1.toggle("Ao vivo", value=True)
    if btn_log2.button("Limpar", use_container_width=True):
        gerenciador.logs.clear()
        st.rerun()

    # Caixa estilo terminal escuro com rolagem
    st.code(gerenciador.obter_logs_texto(), language="log")

# Atualização automática do terminal de logs a cada 3 segundos quando ativada
if auto_refresh:
    time.sleep(3)
    st.rerun()
