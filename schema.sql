-- =====================================================================
-- SUPERMERCADO - Banco de dados PostgreSQL
-- Tópicos: VIEWS (obrigatório) + TRIGGERS (escolhido)
-- Pode ser executado várias vezes: ele apaga e recria tudo.
-- =====================================================================

DROP VIEW  IF EXISTS vw_vendas_por_categoria, vw_resumo_vendas,
                     vw_itens_venda_detalhados, vw_estoque_baixo,
                     vw_produtos_detalhados CASCADE;
DROP TABLE IF EXISTS itens_venda, vendas, clientes, produtos,
                     fornecedores, categorias CASCADE;

-- ---------------------------------------------------------------------
-- 1) TABELAS
-- ---------------------------------------------------------------------
CREATE TABLE categorias (
    id   SERIAL PRIMARY KEY,
    nome VARCHAR(60) NOT NULL UNIQUE
);

CREATE TABLE fornecedores (
    id       SERIAL PRIMARY KEY,
    nome     VARCHAR(100) NOT NULL,
    cnpj     VARCHAR(18) UNIQUE,
    telefone VARCHAR(20)
);

CREATE TABLE produtos (
    id            SERIAL PRIMARY KEY,
    nome          VARCHAR(100) NOT NULL,
    preco         NUMERIC(10,2) NOT NULL CHECK (preco >= 0),
    estoque       INTEGER NOT NULL DEFAULT 0 CHECK (estoque >= 0),
    categoria_id  INTEGER NOT NULL REFERENCES categorias(id),
    fornecedor_id INTEGER NOT NULL REFERENCES fornecedores(id)
);

CREATE TABLE clientes (
    id    SERIAL PRIMARY KEY,
    nome  VARCHAR(100) NOT NULL,
    cpf   VARCHAR(14) UNIQUE,
    email VARCHAR(120)
);

CREATE TABLE vendas (
    id         SERIAL PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    data_venda TIMESTAMP NOT NULL DEFAULT now(),
    total      NUMERIC(12,2) NOT NULL DEFAULT 0   -- calculado pelo TRIGGER
);

CREATE TABLE itens_venda (
    id             SERIAL PRIMARY KEY,
    venda_id       INTEGER NOT NULL REFERENCES vendas(id) ON DELETE CASCADE,
    produto_id     INTEGER NOT NULL REFERENCES produtos(id),
    quantidade     INTEGER NOT NULL CHECK (quantidade > 0),
    preco_unitario NUMERIC(10,2) NOT NULL          -- preenchido pelo TRIGGER
);

-- ---------------------------------------------------------------------
-- 2) TRIGGERS
-- ---------------------------------------------------------------------

-- 2.1) ANTES de inserir um item de venda:
--      - confere se há estoque suficiente (senão, cancela com erro)
--      - copia o preço atual do produto (se nenhum preço foi informado)
--      - baixa o estoque
CREATE OR REPLACE FUNCTION fn_item_antes_inserir()
RETURNS TRIGGER AS $$
DECLARE
    v_estoque INTEGER;
    v_preco   NUMERIC(10,2);
    v_nome    VARCHAR(100);
BEGIN
    SELECT estoque, preco, nome
      INTO v_estoque, v_preco, v_nome
      FROM produtos
     WHERE id = NEW.produto_id
       FOR UPDATE;                       -- trava a linha durante a venda

    IF v_estoque < NEW.quantidade THEN
        RAISE EXCEPTION 'Estoque insuficiente para "%": disponível %, pedido %',
                        v_nome, v_estoque, NEW.quantidade;
    END IF;

    IF NEW.preco_unitario IS NULL THEN
        NEW.preco_unitario := v_preco;
    END IF;

    UPDATE produtos
       SET estoque = estoque - NEW.quantidade
     WHERE id = NEW.produto_id;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_item_antes_inserir
BEFORE INSERT ON itens_venda
FOR EACH ROW EXECUTE FUNCTION fn_item_antes_inserir();

-- 2.2) DEPOIS de inserir ou apagar um item:
--      - se apagou, devolve a quantidade ao estoque
--      - recalcula o total da venda
CREATE OR REPLACE FUNCTION fn_item_depois_alterar()
RETURNS TRIGGER AS $$
DECLARE
    v_venda INTEGER;
BEGIN
    IF TG_OP = 'DELETE' THEN
        UPDATE produtos
           SET estoque = estoque + OLD.quantidade
         WHERE id = OLD.produto_id;
        v_venda := OLD.venda_id;
    ELSE
        v_venda := NEW.venda_id;
    END IF;

    UPDATE vendas
       SET total = COALESCE((SELECT SUM(quantidade * preco_unitario)
                               FROM itens_venda
                              WHERE venda_id = v_venda), 0)
     WHERE id = v_venda;

    RETURN NULL;   -- em trigger AFTER o retorno é ignorado
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_item_depois_alterar
AFTER INSERT OR DELETE ON itens_venda
FOR EACH ROW EXECUTE FUNCTION fn_item_depois_alterar();

-- ---------------------------------------------------------------------
-- 3) VIEWS
-- ---------------------------------------------------------------------

-- 3.1) Produtos já "juntados" com categoria e fornecedor
CREATE VIEW vw_produtos_detalhados AS
SELECT p.id                               AS produto_id,
       p.nome                             AS produto,
       c.nome                             AS categoria,
       f.nome                             AS fornecedor,
       p.preco,
       p.estoque,
       (p.preco * p.estoque)::NUMERIC(12,2) AS valor_em_estoque,
       CASE WHEN p.estoque = 0  THEN 'Sem estoque'
            WHEN p.estoque <= 20 THEN 'Baixo'
            ELSE 'Normal' END             AS situacao_estoque
  FROM produtos p
  JOIN categorias   c ON c.id = p.categoria_id
  JOIN fornecedores f ON f.id = p.fornecedor_id;

-- 3.2) View construída em cima de outra view: só o que precisa repor
CREATE VIEW vw_estoque_baixo AS
SELECT *
  FROM vw_produtos_detalhados
 WHERE situacao_estoque <> 'Normal';

-- 3.3) Cada item vendido com cliente, produto e categoria
CREATE VIEW vw_itens_venda_detalhados AS
SELECT iv.id                                   AS item_id,
       v.id                                    AS venda_id,
       v.data_venda,
       cl.nome                                 AS cliente,
       p.nome                                  AS produto,
       c.nome                                  AS categoria,
       iv.quantidade,
       iv.preco_unitario,
       (iv.quantidade * iv.preco_unitario)::NUMERIC(12,2) AS subtotal
  FROM itens_venda iv
  JOIN vendas     v  ON v.id  = iv.venda_id
  JOIN clientes   cl ON cl.id = v.cliente_id
  JOIN produtos   p  ON p.id  = iv.produto_id
  JOIN categorias c  ON c.id  = p.categoria_id;

-- 3.4) Resumo de cada venda (usa função de agregação)
CREATE VIEW vw_resumo_vendas AS
SELECT v.id                         AS venda_id,
       v.data_venda,
       cl.nome                      AS cliente,
       COUNT(iv.id)                 AS qtd_itens,
       COALESCE(SUM(iv.quantidade), 0) AS unidades,
       v.total
  FROM vendas v
  JOIN clientes cl      ON cl.id = v.cliente_id
  LEFT JOIN itens_venda iv ON iv.venda_id = v.id
 GROUP BY v.id, v.data_venda, cl.nome, v.total;

-- 3.5) Faturamento por categoria
CREATE VIEW vw_vendas_por_categoria AS
SELECT categoria,
       SUM(quantidade) AS unidades_vendidas,
       SUM(subtotal)   AS faturamento
  FROM vw_itens_venda_detalhados
 GROUP BY categoria
 ORDER BY faturamento DESC;

-- ---------------------------------------------------------------------
-- 4) DADOS DE EXEMPLO (os triggers já cuidam de preço, estoque e total)
-- ---------------------------------------------------------------------
INSERT INTO categorias (nome) VALUES
 ('Mercearia'), ('Bebidas'), ('Hortifruti'), ('Limpeza'), ('Padaria'), ('Laticínios');

INSERT INTO fornecedores (nome, cnpj, telefone) VALUES
 ('Distribuidora Nordeste', '11.111.111/0001-11', '(83) 3222-1000'),
 ('Bebidas Paraíba',        '22.222.222/0001-22', '(83) 3222-2000'),
 ('Horta Fresca',           '33.333.333/0001-33', '(83) 3222-3000'),
 ('Limpa Tudo Ltda',        '44.444.444/0001-44', '(83) 3222-4000');

INSERT INTO produtos (nome, preco, estoque, categoria_id, fornecedor_id) VALUES
 ('Arroz 5kg',          27.90, 120, 1, 1),
 ('Feijão 1kg',          8.50, 150, 1, 1),
 ('Macarrão 500g',       4.99, 200, 1, 1),
 ('Refrigerante 2L',     9.90,  80, 2, 2),
 ('Suco de Uva 1L',      7.50,  15, 2, 2),
 ('Banana (kg)',         5.49,  60, 3, 3),
 ('Tomate (kg)',         7.99,  18, 3, 3),
 ('Detergente 500ml',    2.79, 300, 4, 4),
 ('Sabão em Pó 1kg',    14.90,  90, 4, 4),
 ('Pão Francês (kg)',   16.90,  40, 5, 1),
 ('Leite Integral 1L',   5.20, 250, 6, 1),
 ('Queijo Coalho 500g', 22.00,  12, 6, 1);

INSERT INTO clientes (nome, cpf, email) VALUES
 ('Maria Souza',  '111.111.111-11', 'maria@email.com'),
 ('João Pereira', '222.222.222-22', 'joao@email.com'),
 ('Ana Lima',     '333.333.333-33', 'ana@email.com');

INSERT INTO vendas (cliente_id, data_venda) VALUES
 (1, now() - interval '6 days'),
 (2, now() - interval '3 days'),
 (3, now() - interval '1 day'),
 (1, now());

-- preco_unitario e total são preenchidos pelos triggers
INSERT INTO itens_venda (venda_id, produto_id, quantidade, preco_unitario) VALUES
 (1, 1, 2, NULL), (1, 2, 3, NULL), (1, 11, 6, NULL),
 (2, 4, 4, NULL), (2, 8, 5, NULL),
 (3, 6, 3, NULL), (3, 10, 2, NULL), (3, 12, 1, NULL),
 (4, 9, 2, NULL), (4, 3, 10, NULL), (4, 5, 2, NULL);
