import sqlite3

import banco_local
from banco_local import Database, sanitize

ESTRUTURA = [
    ("cadastros_tb", "id_cadastro", "int", "PRI"),
    ("cadastros_tb", "cpf_cnpj", "varchar", ""),
    ("cadastros_tb", "nome", "varchar", ""),
    ("cpf_historico_tb", "id", "int", "PRI"),
    ("cpf_historico_tb", "dt_alteracao", "datetime", ""),
    ("contratos_tb", "nr_contrato", "varchar", "UNI"),
]


def novo_db(tmp_path):
    db = Database(str(tmp_path / "mapa.db"))
    db.substituir_estrutura("cobranca", ESTRUTURA)
    return db


def test_estrutura_e_contagens(tmp_path):
    db = novo_db(tmp_path)
    assert db.listar_tabelas("cobranca") == ["cadastros_tb", "contratos_tb", "cpf_historico_tb"]
    assert db.contar_colunas("cobranca") == 6
    assert db.contar_colunas("outro") == 0
    colunas = db.listar_colunas("cobranca", "contratos_tb")
    assert colunas == [("nr_contrato", "varchar", "", 0)]       # só PRI vira chave


def test_substituir_estrutura_apaga_a_anterior(tmp_path):
    db = novo_db(tmp_path)
    db.substituir_estrutura("cobranca", ESTRUTURA[:2])
    assert db.contar_colunas("cobranca") == 2


def test_cadastro_de_dica(tmp_path):
    db = novo_db(tmp_path)
    db.salvar_tooltip("cobranca", "cadastros_tb", "nome", "img.png", "Aba Dados gerais")
    assert db.get_tooltip("cobranca", "cadastros_tb", "nome")[:2] == ("img.png", "Aba Dados gerais")
    assert dict((c, d) for c, _, _, d in db.listar_colunas("cobranca", "cadastros_tb"))["nome"] == 1

    db.salvar_tooltip("cobranca", "cadastros_tb", "nome", None, "texto novo")
    assert db.get_tooltip("cobranca", "cadastros_tb", "nome")[:2] == (None, "texto novo")
    assert db.contar_tooltips("cobranca") == 1

    db.remover_tooltip("cobranca", "cadastros_tb", "nome")
    assert db.get_tooltip("cobranca", "cadastros_tb", "nome") is None


def test_busca_varre_tambem_o_que_nao_foi_documentado(tmp_path):
    db = novo_db(tmp_path)
    linhas, truncado = db.buscar("cobranca", "cpf")
    assert not truncado
    # a coluna que começa com o termo vem antes da tabela que contém o termo
    assert linhas[0][:2] == ("cadastros_tb", "cpf_cnpj")
    assert {l[0] for l in linhas} == {"cadastros_tb", "cpf_historico_tb"}


def test_busca_pelo_texto_da_observacao_e_filtros(tmp_path):
    db = novo_db(tmp_path)
    db.salvar_tooltip("cobranca", "cadastros_tb", "nome", "img.png", "fica na aba Dados gerais")
    db.salvar_tooltip("cobranca", "contratos_tb", "nr_contrato", "", "grade de contratos")
    assert [l[1] for l in db.buscar("cobranca", "aba dados")[0]] == ["nome"]
    assert len(db.buscar("cobranca", "", "documentadas")[0]) == 2
    assert [l[1] for l in db.buscar("cobranca", "", "com_imagem")[0]] == ["nome"]


def test_busca_truncada(tmp_path):
    db = novo_db(tmp_path)
    linhas, truncado = db.buscar("cobranca", "_", limite=3)
    assert len(linhas) == 3 and truncado


def test_migra_cadastros_da_versao_sem_banco(tmp_path):
    caminho = str(tmp_path / "antigo.db")
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE tooltips (tabela TEXT, coluna TEXT, imagem_arquivo TEXT, "
                "descricao TEXT, data_cadastro TEXT, PRIMARY KEY (tabela, coluna))")
    con.execute("CREATE TABLE estrutura (tabela TEXT, coluna TEXT, tipo TEXT, pk TEXT)")
    con.execute("INSERT INTO tooltips VALUES ('processos', 'pasta', 'a.png', 'obs', '01/01/2026 10:00')")
    con.commit(); con.close()

    db = Database(caminho)
    assert db.aviso_migracao and banco_local.BANCO_DA_VERSAO_ANTIGA in db.aviso_migracao
    assert db.get_tooltip(banco_local.BANCO_DA_VERSAO_ANTIGA, "processos", "pasta")[0] == "a.png"
    db.conn.close()
    assert Database(caminho).aviso_migracao is None       # segunda abertura não migra de novo


def test_sanitize():
    assert sanitize("Banco -2 Nuvem") == "Banco_-2_Nuvem"
    assert sanitize("../../x") == ".._.._x"
    assert sanitize("***") == "sem_nome"
