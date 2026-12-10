"""
Supermercado - CRUD + Pesquisa Interativa (PostgreSQL)
Tópicos de BD: Views + Triggers
Rodar com:  streamlit run app.py
"""
import io
import os
from contextlib import closing

import pandas as pd
import psycopg2
import streamlit as st
from psycopg2 import sql

DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/supermercado",
)

st.set_page_config(page_title="Supermercado", page_icon="🛒", layout="wide")


# ----------------------------------------------------------------------
# Acesso ao banco
# ----------------------------------------------------------------------
def executar(query, params=None):
    """Executa uma consulta. Se for SELECT, devolve um DataFrame."""
    with closing(psycopg2.connect(DB_URL)) as conn:
        with conn:  # faz COMMIT no fim (ou ROLLBACK se der erro)
            with conn.cursor() as cur:
                cur.execute(query, params)
                if cur.description:
                    colunas = [d[0] for d in cur.description]
                    return pd.DataFrame(cur.fetchall(), columns=colunas)
    return None


def tentar(funcao, mensagem_ok):
    """Roda uma ação e mostra erro do banco (inclusive os dos triggers)."""
    try:
        funcao()
        st.success(mensagem_ok)
        return True
    except psycopg2.Error as e:
        st.error(f"O banco recusou a operação: {(e.diag.message_primary or str(e))}")
        return False


# ----------------------------------------------------------------------
# Configuração das tabelas do CRUD
# tipos: texto | decimal | inteiro | ("fk", tabela_referenciada)
# ----------------------------------------------------------------------
CRUD = {
    "categorias": {"nome": "texto"},
    "fornecedores": {"nome": "texto", "cnpj": "texto", "telefone": "texto"},
    "clientes": {"nome": "texto", "cpf": "texto", "email": "texto"},
    "produtos": {
        "nome": "texto",
        "preco": "decimal",
        "estoque": "inteiro",
        "categoria_id": ("fk", "categorias"),
        "fornecedor_id": ("fk", "fornecedores"),
    },
}


def opcoes_fk(tabela):
    df = executar(
        sql.SQL("SELECT id, nome FROM {} ORDER BY nome").format(sql.Identifier(tabela))
    )
    return dict(zip(df["id"], df["nome"]))


def campo_formulario(nome, tipo, valor, chave):
    rotulo = nome.replace("_id", "").capitalize()
    if tipo == "texto":
        return st.text_input(rotulo, value=valor or "", key=chave)
    if tipo == "decimal":
        return round(
            st.number_input(rotulo, min_value=0.0, step=0.5, format="%.2f",
                            value=float(valor or 0), key=chave), 2)
    if tipo == "inteiro":
        return st.number_input(rotulo, min_value=0, step=1,
                               value=int(valor or 0), key=chave)
    # chave estrangeira -> caixa de seleção com os nomes
    opcoes = opcoes_fk(tipo[1])
    ids = list(opcoes.keys())
    if not ids:
        st.warning(f"Cadastre primeiro em '{tipo[1]}'.")
        return None
    indice = ids.index(int(valor)) if valor is not None and int(valor) in ids else 0
    return st.selectbox(rotulo, ids, index=indice,
                        format_func=lambda i: opcoes[i], key=chave)


def limpar(valores):
    """Texto vazio vira NULL no banco."""
    return {k: (None if isinstance(v, str) and v.strip() == "" else v)
            for k, v in valores.items()}


def pagina_crud(tabela):
    campos = CRUD[tabela]
    st.subheader(f"📋 {tabela.capitalize()}")
    aba_ler, aba_criar, aba_editar, aba_excluir = st.tabs(
        ["Listar", "Cadastrar", "Editar", "Excluir"])

    # ---- READ
    with aba_ler:
        st.dataframe(executar(
            sql.SQL("SELECT * FROM {} ORDER BY id").format(sql.Identifier(tabela))),
            width="stretch", hide_index=True)

    # ---- CREATE
    with aba_criar:
        with st.form(f"criar_{tabela}", clear_on_submit=True):
            valores = {c: campo_formulario(c, t, None, f"novo_{tabela}_{c}")
                       for c, t in campos.items()}
            enviar = st.form_submit_button("Cadastrar")
        if enviar:
            valores = limpar(valores)
            if not valores.get("nome"):
                st.error("O nome é obrigatório.")
            else:
                consulta = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    sql.Identifier(tabela),
                    sql.SQL(", ").join(map(sql.Identifier, valores)),
                    sql.SQL(", ").join([sql.Placeholder()] * len(valores)))
                tentar(lambda: executar(consulta, list(valores.values())),
                       "Cadastrado com sucesso!")

    registros = executar(
        sql.SQL("SELECT * FROM {} ORDER BY id").format(sql.Identifier(tabela)))
    rotulos = {int(r["id"]): f'{int(r["id"])} - {r["nome"]}'
               for _, r in registros.iterrows()}

    # ---- UPDATE
    with aba_editar:
        if not rotulos:
            st.info("Nada para editar.")
        else:
            id_sel = st.selectbox("Escolha o registro", list(rotulos),
                                  format_func=lambda i: rotulos[i],
                                  key=f"edit_sel_{tabela}")
            atual = registros[registros["id"] == id_sel].iloc[0]
            with st.form(f"editar_{tabela}"):
                valores = {c: campo_formulario(
                    c, t, None if pd.isna(atual[c]) else atual[c],
                    f"edit_{tabela}_{c}_{id_sel}") for c, t in campos.items()}
                salvar = st.form_submit_button("Salvar alterações")
            if salvar:
                valores = limpar(valores)
                consulta = sql.SQL("UPDATE {} SET {} WHERE id = %s").format(
                    sql.Identifier(tabela),
                    sql.SQL(", ").join(
                        sql.SQL("{} = %s").format(sql.Identifier(c)) for c in valores))
                tentar(lambda: executar(consulta, list(valores.values()) + [id_sel]),
                       "Atualizado com sucesso!")

    # ---- DELETE
    with aba_excluir:
        if not rotulos:
            st.info("Nada para excluir.")
        else:
            id_del = st.selectbox("Escolha o registro", list(rotulos),
                                  format_func=lambda i: rotulos[i],
                                  key=f"del_sel_{tabela}")
            if st.button("Excluir", type="primary", key=f"del_btn_{tabela}"):
                consulta = sql.SQL("DELETE FROM {} WHERE id = %s").format(
                    sql.Identifier(tabela))
                tentar(lambda: executar(consulta, (id_del,)), "Excluído!")


# ----------------------------------------------------------------------
# Vendas (aqui os TRIGGERS trabalham: preço, estoque e total)
# ----------------------------------------------------------------------
def pagina_nova_venda():
    st.subheader("🧾 Nova venda")
    st.caption("Ao salvar, os triggers conferem o estoque, copiam o preço, "
               "baixam o estoque e calculam o total sozinhos.")
    clientes = opcoes_fk("clientes")
    produtos = executar("SELECT id, nome, preco, estoque FROM produtos ORDER BY nome")
    if not clientes or produtos.empty:
        st.warning("Cadastre clientes e produtos antes de vender.")
        return

    carrinho = st.session_state.setdefault("carrinho", {})
    cliente_id = st.selectbox("Cliente", list(clientes),
                              format_func=lambda i: clientes[i])

    c1, c2, c3 = st.columns([3, 1, 1])
    info = {int(r.id): r for r in produtos.itertuples()}
    produto_id = c1.selectbox(
        "Produto", list(info),
        format_func=lambda i: f"{info[i].nome} (R$ {info[i].preco} | estoque {info[i].estoque})")
    qtd = c2.number_input("Qtd.", min_value=1, step=1, value=1)
    c3.write("")
    c3.write("")
    if c3.button("➕ Adicionar"):
        carrinho[produto_id] = carrinho.get(produto_id, 0) + int(qtd)

    if carrinho:
        df = pd.DataFrame(
            [{"produto": info[p].nome, "qtd": q, "preço": float(info[p].preco),
              "subtotal": q * float(info[p].preco)} for p, q in carrinho.items()])
        st.dataframe(df, width="stretch", hide_index=True)
        st.write(f"**Total estimado: R$ {df['subtotal'].sum():.2f}**")

        b1, b2 = st.columns(2)
        if b2.button("🗑️ Esvaziar carrinho"):
            carrinho.clear()
            st.rerun()
        if b1.button("✅ Finalizar venda", type="primary"):
            try:
                # tudo numa transação: se um item falhar, nada é gravado
                with closing(psycopg2.connect(DB_URL)) as conn:
                    with conn, conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO vendas (cliente_id) VALUES (%s) RETURNING id",
                            (cliente_id,))
                        venda_id = cur.fetchone()[0]
                        for p, q in carrinho.items():
                            cur.execute(
                                "INSERT INTO itens_venda (venda_id, produto_id, quantidade) "
                                "VALUES (%s, %s, %s)", (venda_id, p, q))
                carrinho.clear()
                st.success(f"Venda #{venda_id} registrada!")
            except psycopg2.Error as e:
                st.error(f"Venda cancelada: {e.diag.message_primary or e}")


def pagina_vendas():
    st.subheader("📚 Vendas realizadas")
    resumo = executar("SELECT * FROM vw_resumo_vendas ORDER BY venda_id DESC")
    st.dataframe(resumo, width="stretch", hide_index=True)
    if resumo.empty:
        return
    venda = st.selectbox("Ver itens da venda", resumo["venda_id"].tolist())
    st.dataframe(executar(
        "SELECT produto, categoria, quantidade, preco_unitario, subtotal "
        "FROM vw_itens_venda_detalhados WHERE venda_id = %s", (int(venda),)),
        width="stretch", hide_index=True)
    if st.button("Excluir esta venda (o estoque volta sozinho)"):
        tentar(lambda: executar("DELETE FROM vendas WHERE id = %s", (int(venda),)),
               "Venda excluída e estoque devolvido pelo trigger.")


# ----------------------------------------------------------------------
# Painel (Views)
# ----------------------------------------------------------------------
def pagina_painel():
    st.subheader("📊 Painel (alimentado por Views)")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Faturamento por categoria** · `vw_vendas_por_categoria`")
        df = executar("SELECT * FROM vw_vendas_por_categoria")
        if not df.empty:
            df["faturamento"] = df["faturamento"].astype(float)
            st.bar_chart(df.set_index("categoria")["faturamento"])
    with col2:
        st.markdown("**Produtos para repor** · `vw_estoque_baixo`")
        st.dataframe(
            executar("SELECT produto, categoria, estoque, situacao_estoque "
                     "FROM vw_estoque_baixo ORDER BY estoque"),
            width="stretch", hide_index=True)
    st.markdown("**Produtos com categoria e fornecedor** · `vw_produtos_detalhados`")
    st.dataframe(executar("SELECT * FROM vw_produtos_detalhados ORDER BY produto_id"),
                 width="stretch", hide_index=True)


# ----------------------------------------------------------------------
# Pesquisa interativa / relatório personalizado
# ----------------------------------------------------------------------
OPERADORES = {
    "igual a": "= %s",
    "diferente de": "<> %s",
    "maior que": "> %s",
    "maior ou igual": ">= %s",
    "menor que": "< %s",
    "menor ou igual": "<= %s",
    "contém": "ILIKE %s",
    "é vazio (nulo)": "IS NULL",
}


def pagina_pesquisa():
    st.subheader("🔎 Pesquisa interativa / relatório personalizado")
    st.caption("Escolha uma tabela ou view, marque os campos que quer ver, "
               "filtre e exporte. As views já trazem dados de várias tabelas juntos.")

    # Os nomes vêm do próprio banco (information_schema): o usuário só
    # consegue escolher o que existe, nunca digitar SQL.
    relacoes = executar(
        "SELECT table_name, table_type FROM information_schema.tables "
        "WHERE table_schema = 'public' ORDER BY table_type DESC, table_name")
    rotulo = {r.table_name: f"{r.table_name}  ({'view' if r.table_type == 'VIEW' else 'tabela'})"
              for r in relacoes.itertuples()}
    origem = st.selectbox("1) Fonte de dados", list(rotulo),
                          format_func=lambda n: rotulo[n])

    cols_info = executar(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position",
        (origem,))
    todas = cols_info["column_name"].tolist()
    escolhidas = st.multiselect("2) Campos do relatório", todas, default=todas,
                                key=f"campos_{origem}")

    st.markdown("3) Filtros (opcional)")
    n_filtros = st.number_input("Quantidade de filtros", 0, 3, 0)
    filtros = []
    for i in range(int(n_filtros)):
        a, b, c = st.columns([2, 2, 3])
        campo = a.selectbox("Campo", todas, key=f"f_campo_{origem}_{i}")
        op = b.selectbox("Condição", list(OPERADORES), key=f"f_op_{origem}_{i}")
        valor = c.text_input("Valor", key=f"f_val_{origem}_{i}",
                             disabled=(op == "é vazio (nulo)"))
        filtros.append((campo, op, valor))

    o1, o2, o3 = st.columns(3)
    ordem = o1.selectbox("4) Ordenar por", ["(nenhum)"] + todas, key=f"ord_{origem}")
    sentido = o2.radio("Sentido", ["Crescente", "Decrescente"], horizontal=True)
    limite = o3.number_input("Máx. de linhas", 1, 100000, 1000)

    if st.button("Gerar relatório", type="primary"):
        if not escolhidas:
            st.error("Marque pelo menos um campo.")
            return
        consulta = sql.SQL("SELECT {} FROM {}").format(
            sql.SQL(", ").join(map(sql.Identifier, escolhidas)),
            sql.Identifier(origem))
        params, condicoes = [], []
        for campo, op, valor in filtros:
            if op == "é vazio (nulo)":
                condicoes.append(sql.SQL("{} IS NULL").format(sql.Identifier(campo)))
            elif valor != "":
                if op == "contém":  # compara como texto, em qualquer tipo de campo
                    condicoes.append(sql.SQL("{}::text ILIKE %s").format(sql.Identifier(campo)))
                    params.append(f"%{valor}%")
                else:
                    condicoes.append(sql.SQL("{} " + OPERADORES[op]).format(sql.Identifier(campo)))
                    params.append(valor)
        if condicoes:
            consulta += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condicoes)
        if ordem != "(nenhum)":
            consulta += sql.SQL(" ORDER BY {} {}").format(
                sql.Identifier(ordem),
                sql.SQL("ASC" if sentido == "Crescente" else "DESC"))
        consulta += sql.SQL(" LIMIT %s")
        params.append(int(limite))
        try:
            st.session_state["relatorio"] = (origem, executar(consulta, params))
        except psycopg2.Error as e:
            st.error(f"Não consegui montar o relatório: {e.diag.message_primary or e}")

    if "relatorio" in st.session_state:
        nome, df = st.session_state["relatorio"]
        st.markdown(f"**Resultado:** {len(df)} linha(s) de `{nome}`")
        st.dataframe(df, width="stretch", hide_index=True)
        if not df.empty:
            e1, e2, _ = st.columns([1, 1, 4])
            # utf-8-sig + ";" -> abre certinho no Excel em português
            e1.download_button(
                "⬇️ Exportar CSV",
                df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                file_name=f"relatorio_{nome}.csv", mime="text/csv")
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Relatório")
            e2.download_button(
                "⬇️ Exportar Excel", buffer.getvalue(),
                file_name=f"relatorio_{nome}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ----------------------------------------------------------------------
# Menu
# ----------------------------------------------------------------------
st.title("🛒 Supermercado")
menu = st.sidebar.radio("Menu", [
    "Painel (Views)", "Pesquisa interativa", "Nova venda", "Vendas",
    "Produtos", "Categorias", "Fornecedores", "Clientes"])

try:
    if menu == "Painel (Views)":
        pagina_painel()
    elif menu == "Pesquisa interativa":
        pagina_pesquisa()
    elif menu == "Nova venda":
        pagina_nova_venda()
    elif menu == "Vendas":
        pagina_vendas()
    else:
        pagina_crud(menu.lower())
except psycopg2.OperationalError as e:
    st.error("Não consegui conectar ao banco. Confira a variável DATABASE_URL.")
    st.code(str(e))
