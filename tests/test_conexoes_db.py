import json

import pytest

import conexoes_db as c


def gerenciador(tmp_path):
    return c.GerenciadorConexoes(config_path=str(tmp_path / "conexoes.json"),
                                 bancos_path=str(tmp_path / "bancos.json"))


def test_primeira_execucao_semeia_os_bancos_padrao(tmp_path):
    g = gerenciador(tmp_path)
    assert g.listar_bancos() == sorted(c.PERFIS_PADRAO, key=str.lower)
    compartilhado = json.loads((tmp_path / "bancos.json").read_text(encoding="utf-8"))
    for perfil in compartilhado.values():
        assert set(perfil) == set(c.CAMPOS_CONEXAO)          # nada de usuário/senha no arquivo do time


def test_senha_gravada_so_cifrada(tmp_path):
    g = gerenciador(tmp_path)
    g.definir("cobranca", c.TIPO_MYSQL, "mysql.exemplo.local", 3306, "fulano", "cobranca", "s3nh@;}")
    disco = (tmp_path / "conexoes.json").read_text(encoding="utf-8")
    assert "s3nh@" not in disco and "fulano" in disco
    assert g.obter("cobranca")["senha"] == "s3nh@;}"
    assert gerenciador(tmp_path).obter("cobranca")["senha"] == "s3nh@;}"   # sobrevive a reabrir


def test_nao_salvar_senha_mantem_so_na_sessao(tmp_path):
    g = gerenciador(tmp_path)
    g.definir("cobranca", c.TIPO_MYSQL, "h", 3306, "fulano", "cobranca", "antiga")
    g.definir("cobranca", c.TIPO_MYSQL, "h", 3306, "fulano", "cobranca", "", salvar_senha=False)
    assert not g.tem_senha_salva("cobranca")
    assert g.obter("cobranca")["senha"] == "antiga"          # aproveitou a salva nesta sessão
    assert gerenciador(tmp_path).obter("cobranca")["senha"] == ""


def test_esquecer_senha(tmp_path):
    g = gerenciador(tmp_path)
    g.definir("juridico", c.TIPO_MYSQL, "h", 3306, "fulano", "juridico", "x")
    g.esquecer_senha("juridico")
    assert not g.tem_senha_salva("juridico") and g.obter("juridico")["senha"] == ""


def test_adicionar_e_remover_banco(tmp_path):
    g = gerenciador(tmp_path)
    assert g.adicionar_banco("Novo Banco", c.TIPO_MYSQL, "10.0.0.5", 3306, "")[0]
    assert g.obter("Novo Banco")["banco"] == "Novo Banco"
    assert not g.adicionar_banco("Novo Banco", c.TIPO_MYSQL, "h", 3306, "x")[0]       # repetido
    assert not g.adicionar_banco("novo_banco", c.TIPO_MYSQL, "h", 3306, "x")[0]       # mesmo nome de arquivo
    assert not g.adicionar_banco("sem host", c.TIPO_MYSQL, " ", 3306, "x")[0]
    assert not g.adicionar_banco("***", c.TIPO_MYSQL, "h", 3306, "x")[0]
    assert g.remover_banco("Novo Banco")[0]
    for nome in g.listar_bancos()[:-1]:
        g.remover_banco(nome)
    assert not g.remover_banco(g.listar_bancos()[0])[0]                                # último fica


def test_esta_configurado(tmp_path):
    g = gerenciador(tmp_path)
    assert g.esta_configurado("telefonia")                  # autenticação do Windows
    assert not g.esta_configurado("cobranca")               # falta o usuário
    g.definir("cobranca", c.TIPO_MYSQL, "h", 3306, "fulano", "cobranca", "")
    assert g.esta_configurado("cobranca")


def test_servidor_sqlserver():
    assert c.montar_servidor_sqlserver("10.0.0.20", 1433) == "10.0.0.20,1433"
    assert c.montar_servidor_sqlserver("10.0.0.20,50000", 1433) == "10.0.0.20,50000"
    assert c.montar_servidor_sqlserver("SERVIDOR\\INSTANCIA", 1433) == "SERVIDOR\\INSTANCIA"
    assert c.montar_servidor_sqlserver("host", 0) == "host"
    assert c.montar_servidor_sqlserver("", 1433) == ""


def test_connection_string():
    perfil = {"host": "h", "porta": 1433, "banco": "b", "usuario": "u", "senha": "a;b}c"}
    s = c.montar_connection_string(perfil, driver="ODBC Driver 18 for SQL Server")
    assert "UID={u}" in s and "PWD={a;b}}c}" in s and "TrustServerCertificate=yes" in s
    s = c.montar_connection_string(dict(perfil, auth_windows=True), driver="SQL Server")
    assert "Trusted_Connection=yes" in s and "PWD" not in s


def test_escolha_do_driver():
    assert c.escolher_driver_sqlserver(["SQL Server", "ODBC Driver 17 for SQL Server"]) == "ODBC Driver 17 for SQL Server"
    assert c.escolher_driver_sqlserver(["Meu Driver SQL Server X"]) == "Meu Driver SQL Server X"
    assert c.escolher_driver_sqlserver(["PostgreSQL"]) is None


def test_sem_driver_da_erro_explicado(monkeypatch):
    monkeypatch.setattr(c, "escolher_driver_sqlserver", lambda *a: None)
    with pytest.raises(c.ErroConexao, match="driver ODBC"):
        c.montar_connection_string({"host": "h"})
