import hmac

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from db import inicializar_banco, ler_secret


# --- 1. CONFIGURAÇÃO VISUAL ---
st.set_page_config(
    page_title="Efetividade das Vendas - Sath",
    page_icon=":material/insights:",
    layout="wide",
)

st.markdown(
    """
    <style>
        .block-container {padding-top: 3rem; padding-bottom: 0rem;}
        div[data-testid="stMetricValue"] {font-size: 1.6rem;}
    </style>
""",
    unsafe_allow_html=True,
)

# No modo escuro a cor principal é o amarelo da marca: o texto dos botões principais
# precisa ser escuro (o Streamlit sempre usa branco, que some no amarelo).
if st.context.theme.type == "dark":
    st.markdown(
        """
        <style>
            button[data-testid^="stBaseButton-primary"],
            button[data-testid^="stBaseButton-primary"] * {color: #1C1A27 !important;}
        </style>
        """,
        unsafe_allow_html=True,
    )


# --- 2. SEGURANÇA ---
def autenticar_usuario():
    senha_app = ler_secret("app.password", "APP_PASSWORD")

    if not senha_app:
        st.error("Configure uma senha de acesso em st.secrets antes de usar o sistema.")
        st.info("Use a seção [app] com a chave password. Veja DEPLOY_SUPABASE.md.")
        st.stop()

    if st.session_state.get("autenticado"):
        return

    st.title("Acesso ao Sath Analytics")
    with st.form("form_login"):
        senha_digitada = st.text_input("Senha de acesso", type="password")
        btn_entrar = st.form_submit_button("Entrar")

    if btn_entrar:
        if hmac.compare_digest(senha_digitada, senha_app):
            st.session_state["autenticado"] = True
            st.rerun()
        else:
            st.error("Senha inválida.")

    st.stop()


# --- 3. INICIALIZAÇÃO ---
autenticar_usuario()

try:
    inicializar_banco()
except SQLAlchemyError:
    st.error("Não foi possível conectar ou preparar o banco de dados.")
    st.info("Confira a DATABASE_URL do Supabase e se o projeto está ativo.")
    st.stop()


# --- 4. NAVEGAÇÃO ---
st.logo("https://cdn-icons-png.flaticon.com/512/2704/2704027.png")

navegacao = st.navigation(
    [
        st.Page("paginas/painel.py", title="Painel de efetividade", icon=":material/dashboard:", default=True),
        st.Page("paginas/evolucao.py", title="Relatórios de evolução", icon=":material/trending_up:"),
        st.Page("paginas/importar.py", title="Importar", icon=":material/upload_file:"),
        st.Page("paginas/gerenciar.py", title="Gerenciador de bases", icon=":material/database:"),
    ]
)

if "mensagem_sucesso" in st.session_state:
    st.success(st.session_state.pop("mensagem_sucesso"))

navegacao.run()
