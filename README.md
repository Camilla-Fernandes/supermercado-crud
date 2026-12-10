# 🛒 Supermercado — CRUD + Pesquisa Interativa (PostgreSQL)

**Tópicos de BD:** Views (obrigatório) + Triggers.

## Como rodar

1. Crie o banco e rode o script:
   ```bash
   createdb supermercado
   psql -d supermercado -f schema.sql
   ```
   (No Supabase: cole o conteúdo de `schema.sql` no *SQL Editor* e execute.)
2. Instale as dependências:
   ```bash
   pip install -r requirements.txt
   ```
3. Informe a conexão e rode:
   ```bash
   export DATABASE_URL="postgresql://usuario:senha@localhost:5432/supermercado"
   streamlit run app.py
   ```
   No Windows (PowerShell): `$env:DATABASE_URL="postgresql://..."`.
   Supabase: use a *connection string* do projeto, terminando com `?sslmode=require`.

## O que o app tem

| Menu | O que faz |
|---|---|
| Painel (Views) | Gráfico e tabelas vindos das views |
| Pesquisa interativa | Escolhe tabela/view, campos, filtros e ordem → relatório → **exportar CSV/Excel** |
| Nova venda / Vendas | Carrinho, finalização, histórico e exclusão de venda |
| Produtos, Categorias, Fornecedores, Clientes | CRUD completo (listar, cadastrar, editar, excluir) |

## Views (`schema.sql`, seção 3)

Uma **view** é uma consulta salva com nome; ela se comporta como uma tabela virtual.

- `vw_produtos_detalhados` — produto + categoria + fornecedor + situação do estoque
- `vw_estoque_baixo` — view criada em cima de outra view
- `vw_itens_venda_detalhados` — item + venda + cliente + produto + categoria
- `vw_resumo_vendas` — total de itens e valor por venda (COUNT/SUM)
- `vw_vendas_por_categoria` — faturamento por categoria (GROUP BY)

## Triggers (`schema.sql`, seção 2)

Um **trigger** é uma função que o banco executa sozinho quando acontece um INSERT/UPDATE/DELETE.

- `trg_item_antes_inserir` (BEFORE INSERT em `itens_venda`): barra a venda se faltar estoque, copia o preço do produto e baixa o estoque.
- `trg_item_depois_alterar` (AFTER INSERT/DELETE em `itens_venda`): recalcula `vendas.total` e, se o item for apagado, devolve o estoque.

## Testes rápidos para a apresentação

```sql
-- estoque insuficiente: o trigger cancela com erro
INSERT INTO itens_venda (venda_id, produto_id, quantidade) VALUES (4, 12, 999);

-- excluir a venda devolve o estoque
SELECT nome, estoque FROM produtos WHERE id = 1;
DELETE FROM vendas WHERE id = 1;
SELECT nome, estoque FROM produtos WHERE id = 1;
```

## Segurança

Na pesquisa interativa o usuário nunca digita SQL: os nomes de tabelas e campos vêm do `information_schema` e são montados com `psycopg2.sql.Identifier`, e os valores dos filtros vão como parâmetros. Isso evita *SQL injection*.
