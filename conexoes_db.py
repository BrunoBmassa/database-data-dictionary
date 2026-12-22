"""
Camada de acesso aos bancos de dados (MySQL/MariaDB e SQL Server).

Fica separada da interface para poder ser testada sozinha.
"""

import os
import re
import sys
import ctypes
import json

from cryptography.fernet import Fernet, InvalidToken

try:
    import pymysql
    PYMYSQL_OK = True
except ImportError:
    PYMYSQL_OK = False

try:
    import pyodbc
    PYODBC_OK = True
except ImportError:
    PYODBC_OK = False


from caminhos import (BANCOS_PATH, CHAVE_PATH, CONFIG_PATH, PASTA_DO_USUARIO,
                      migrar_arquivo_antigo)

# Credencial é por pessoa, guardada em %APPDATA% — nunca na pasta de rede.
# Ver o cabeçalho de caminhos.py para o porquê.
BASE_DIR = PASTA_DO_USUARIO

TIPO_MYSQL = "mysql"
TIPO_SQLSERVER = "sqlserver"

ROTULO_TIPO = {
    TIPO_MYSQL: "MySQL / MariaDB",
    TIPO_SQLSERVER: "Microsoft SQL Server",
}

# Perfis que já vêm sugeridos na primeira execução. São exemplos: troque
# pelos servidores reais no bancos.json (ou pela tela "Adicionar banco...").
# Senha nenhuma é embutida aqui.
PERFIS_PADRAO = {
    # Servidor, porta e nome do banco vêm preenchidos: não são segredo e
    # são iguais para todo mundo. Usuário e senha ficam em branco de
    # propósito — cada pessoa entra com o próprio login do MySQL, para o
    # servidor registrar quem consultou o quê.
    "cobranca": {
        "tipo": TIPO_MYSQL, "host": "mysql.exemplo.local", "porta": 3306,
        "usuario": "", "banco": "cobranca",
        "senha_cifrada": "", "auth_windows": False,
    },
    "juridico": {
        "tipo": TIPO_MYSQL, "host": "mysql.exemplo.local", "porta": 3306,
        "usuario": "", "banco": "juridico",
        "senha_cifrada": "", "auth_windows": False,
    },
    "telefonia": {
        "tipo": TIPO_SQLSERVER, "host": "sqlserver.exemplo.local", "porta": 1433,
        "usuario": "", "banco": "telefonia",
        "senha_cifrada": "", "auth_windows": True,
    },
}

# Quais campos descrevem a CONEXÃO (iguais para todo mundo, vão para o
# bancos.json compartilhado) e quais descrevem a CREDENCIAL (de cada
# pessoa, ficam no conexoes.json em %APPDATA%).
CAMPOS_CONEXAO = ("tipo", "host", "porta", "banco", "auth_windows")
CAMPOS_CREDENCIAL = ("usuario", "senha_cifrada", "salvar_senha")

# Mantido por compatibilidade: a lista de verdade agora é dinâmica, via
# GerenciadorConexoes.listar_bancos().
BANCOS_PADRAO = list(PERFIS_PADRAO.keys())


def _ler_json(caminho):
    if not os.path.exists(caminho):
        return {}
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def _gravar_json(caminho, dados):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, indent=2, ensure_ascii=False)

# Ordem de preferência dos drivers ODBC para SQL Server.
PREFERENCIA_DRIVERS_SQLSERVER = [
    "ODBC Driver 18 for SQL Server",
    "ODBC Driver 17 for SQL Server",
    "ODBC Driver 13.1 for SQL Server",
    "ODBC Driver 13 for SQL Server",
    "ODBC Driver 11 for SQL Server",
    "SQL Server Native Client 11.0",
    "SQL Server",
    "FreeTDS",
]


class ErroConexao(Exception):
    """Erro de conexão já traduzido para uma mensagem que o usuário entende."""


# ==================================================================== segurança
def obter_chave():
    # Instalações antigas gravavam a chave junto do script, na rede.
    migrar_arquivo_antigo("chave.key", CHAVE_PATH)
    if os.path.exists(CHAVE_PATH):
        with open(CHAVE_PATH, "rb") as f:
            return f.read()
    chave = Fernet.generate_key()
    with open(CHAVE_PATH, "wb") as f:
        f.write(chave)
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.kernel32.SetFileAttributesW(CHAVE_PATH, 0x02)  # HIDDEN
        except Exception:
            pass
    return chave


class GerenciadorConexoes:
    """Guarda os dados de conexão; a senha é gravada cifrada em disco."""

    def __init__(self, config_path=CONFIG_PATH, bancos_path=BANCOS_PATH):
        self.config_path = config_path
        self.bancos_path = bancos_path
        self.fernet = Fernet(obter_chave())
        if config_path == CONFIG_PATH:
            migrar_arquivo_antigo("conexoes.json", CONFIG_PATH)
        self.perfis = self._carregar()
        # Senhas de quem optou por não gravar: vivem só nesta execução.
        self.senhas_da_sessao = {}

    def _carregar(self):
        """
        Monta o perfil de cada banco juntando duas origens.

        A definição da conexão vem do bancos.json compartilhado; o
        usuário e a senha, do conexoes.json desta máquina. Assim, quem
        cadastra um banco novo cadastra para o time, e ninguém herda a
        credencial de ninguém.
        """
        definicoes = _ler_json(self.bancos_path)
        credenciais = _ler_json(self.config_path)

        # Instalações anteriores guardavam tudo junto no arquivo local.
        # O que estiver lá e ainda não estiver no compartilhado sobe.
        promovidos = 0
        for nome, antigo in credenciais.items():
            if nome not in definicoes and antigo.get("host"):
                definicoes[nome] = {c: antigo.get(c) for c in CAMPOS_CONEXAO}
                promovidos += 1

        # Primeira execução de todas: semeia com os bancos conhecidos.
        for nome, padrao in PERFIS_PADRAO.items():
            if nome not in definicoes:
                definicoes[nome] = {c: padrao[c] for c in CAMPOS_CONEXAO}
                promovidos += 1

        if promovidos:
            try:
                _gravar_json(self.bancos_path, definicoes)
            except Exception:
                # Sem a pasta de rede o app já nem teria aberto; se por
                # algum motivo falhar, segue com a lista em memória.
                pass

        perfis = {}
        for nome, definicao in definicoes.items():
            perfil = {c: definicao.get(c) for c in CAMPOS_CONEXAO}
            perfil.setdefault("banco", nome)
            local = credenciais.get(nome, {})
            perfil["usuario"] = local.get("usuario", "")
            perfil["senha_cifrada"] = local.get("senha_cifrada", "")
            perfil["salvar_senha"] = local.get("salvar_senha", True)
            perfis[nome] = perfil
        return perfis

    def listar_bancos(self):
        """Bancos cadastrados, em ordem alfabética."""
        return sorted(self.perfis.keys(), key=str.lower)

    def salvar_em_disco(self):
        """Grava a definição no compartilhado e a credencial no local."""
        _gravar_json(self.bancos_path, {
            nome: {c: p.get(c) for c in CAMPOS_CONEXAO}
            for nome, p in self.perfis.items()
        })
        _gravar_json(self.config_path, {
            nome: {c: p.get(c) for c in CAMPOS_CREDENCIAL}
            for nome, p in self.perfis.items()
        })

    def adicionar_banco(self, nome, tipo, host, porta, banco, auth_windows=False):
        """
        Cadastra um banco novo. Devolve (ok, mensagem).

        O nome é a identidade do banco em tudo: na lista, nos cadastros
        do SQLite e no nome dos arquivos de imagem. Por isso a validação
        é mais rígida do que parece necessário.
        """
        nome = str(nome).strip()
        if not nome:
            return False, "Dê um nome ao banco."
        if nome in self.perfis:
            return False, f"Já existe um banco chamado '{nome}'."

        # Os prints são gravados como banco__tabela__coluna.png com o nome
        # higienizado. Dois bancos que virem o mesmo nome de arquivo
        # sobrescreveriam as imagens um do outro.
        limpo = re.sub(r"[^A-Za-z0-9_\-\.]+", "_", nome).strip("_")
        if not limpo:
            return False, "O nome precisa ter letras ou números."
        for existente in self.perfis:
            if re.sub(r"[^A-Za-z0-9_\-\.]+", "_", existente).strip("_").lower() == limpo.lower():
                return False, (f"O nome '{nome}' é parecido demais com '{existente}'. "
                               "Os dois gerariam o mesmo nome de arquivo de imagem.")

        if not str(host).strip():
            return False, "Informe o servidor."

        self.perfis[nome] = {
            "tipo": tipo,
            "host": str(host).strip(),
            "porta": porta,
            "banco": str(banco).strip() or nome,
            "auth_windows": bool(auth_windows),
            "usuario": "",
            "senha_cifrada": "",
            "salvar_senha": True,
        }
        self.salvar_em_disco()
        return True, f"Banco '{nome}' cadastrado."

    def remover_banco(self, nome):
        """
        Tira o banco da lista. Devolve (ok, mensagem).

        Não mexe nos cadastros de tooltip: eles continuam no SQLite,
        indexados por banco, e reaparecem se o banco for cadastrado de
        novo com o mesmo nome.
        """
        if nome not in self.perfis:
            return False, f"'{nome}' não está cadastrado."
        if len(self.perfis) <= 1:
            return False, "Não dá para remover o último banco da lista."
        self.perfis.pop(nome)
        self.senhas_da_sessao.pop(nome, None)
        self.salvar_em_disco()
        return True, f"Banco '{nome}' removido da lista."

    def obter(self, nome):
        """
        Perfil completo, com a senha em claro no campo "senha".

        A senha pode vir de dois lugares: do arquivo (quem escolheu
        gravar) ou da memória desta execução (quem escolheu não gravar e
        digitou agora). A de memória tem prioridade — é a mais recente.
        """
        perfil = dict(self.perfis.get(nome, {}))
        if nome in self.senhas_da_sessao:
            perfil["senha"] = self.senhas_da_sessao[nome]
        else:
            perfil["senha"] = self._descriptografar(perfil.get("senha_cifrada", ""))
        return perfil

    def definir(self, nome, tipo, host, porta, usuario, banco, senha_nova,
                auth_windows=False, salvar_senha=True):
        """
        Grava o perfil. `salvar_senha=False` mantém a senha só em memória.

        Sem gravar, a senha vale enquanto o app estiver aberto e some ao
        fechar — a pessoa digita de novo na próxima vez. É a escolha de
        quem usa uma máquina compartilhada e não quer deixar credencial
        de banco em disco.
        """
        atual = self.perfis.get(nome, {})

        if salvar_senha:
            self.senhas_da_sessao.pop(nome, None)
            cifrada = atual.get("senha_cifrada", "")
            if senha_nova:
                cifrada = self.fernet.encrypt(senha_nova.encode("utf-8")).decode("ascii")
        else:
            # Não gravar significa também apagar o que já estava gravado —
            # senão desmarcar a opção não teria efeito nenhum sobre uma
            # senha salva antes.
            cifrada = ""
            if senha_nova:
                self.senhas_da_sessao[nome] = senha_nova
            elif atual.get("senha_cifrada"):
                # Campo em branco com senha salva: aproveita a antiga
                # nesta sessão antes de descartá-la do disco.
                self.senhas_da_sessao[nome] = self._descriptografar(atual["senha_cifrada"])

        self.perfis[nome] = {
            "tipo": tipo,
            "host": str(host).strip(),
            "porta": porta,
            "usuario": str(usuario).strip(),
            "banco": str(banco).strip() or nome,
            "senha_cifrada": cifrada,
            "auth_windows": bool(auth_windows),
            "salvar_senha": bool(salvar_senha),
        }
        self.salvar_em_disco()

    def esquecer_senha(self, nome):
        """Apaga a senha gravada em disco e a da sessão."""
        self.senhas_da_sessao.pop(nome, None)
        if nome in self.perfis:
            self.perfis[nome]["senha_cifrada"] = ""
            self.salvar_em_disco()

    def quer_salvar_senha(self, nome):
        """Preferência da pessoa; padrão é salvar, como sempre foi."""
        return bool(self.perfis.get(nome, {}).get("salvar_senha", True))

    def tem_senha_na_sessao(self, nome):
        return nome in self.senhas_da_sessao

    def _descriptografar(self, token):
        if not token:
            return ""
        try:
            return self.fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return ""

    def esta_configurado(self, nome):
        perfil = self.perfis.get(nome, {})
        if not perfil.get("host"):
            return False
        # Com autenticação do Windows não é preciso usuário/senha.
        if perfil.get("tipo") == TIPO_SQLSERVER and perfil.get("auth_windows"):
            return True
        return bool(perfil.get("usuario"))

    def tem_senha_salva(self, nome):
        return bool(self.perfis.get(nome, {}).get("senha_cifrada"))


# ==================================================================== SQL Server
def escolher_driver_sqlserver(disponiveis=None):
    """Escolhe o melhor driver ODBC de SQL Server instalado na máquina."""
    if disponiveis is None:
        if not PYODBC_OK:
            return None
        try:
            disponiveis = list(pyodbc.drivers())
        except Exception:
            disponiveis = []
    for preferido in PREFERENCIA_DRIVERS_SQLSERVER:
        if preferido in disponiveis:
            return preferido
    # Último recurso: qualquer driver que mencione SQL Server.
    for driver in disponiveis:
        if "sql server" in driver.lower():
            return driver
    return None


def montar_servidor_sqlserver(host, porta):
    """
    Monta o campo SERVER no formato que o SQL Server espera.

    - "10.0.0.20" + 1433            -> "10.0.0.20,1433"
    - "10.0.0.20,1433" + o que for  -> mantém como está (já tem porta)
    - "SERVIDOR\\INSTANCIA"          -> mantém como está (instância nomeada)
    """
    host = str(host).strip()
    if not host:
        return ""
    if "," in host or "\\" in host:
        return host
    porta_texto = str(porta or "").strip()
    if porta_texto and porta_texto != "0":
        return f"{host},{porta_texto}"
    return host


def escapar_valor_odbc(valor):
    """
    Protege um valor dentro da connection string ODBC.

    Senhas com ';' ou '}' quebrariam a string (ou, pior, fariam o driver
    ler só um pedaço da senha). A forma segura é envolver o valor em
    chaves e dobrar as chaves de fechamento que existirem dentro dele.
    """
    return "{" + str(valor or "").replace("}", "}}") + "}"


def montar_connection_string(perfil, driver=None):
    """Monta a string de conexão ODBC do SQL Server."""
    driver = driver or escolher_driver_sqlserver()
    if not driver:
        raise ErroConexao(
            "Não encontrei nenhum driver ODBC de SQL Server instalado nesta máquina.\n\n"
            "Instale o \"ODBC Driver 18 for SQL Server\" (ou 17) da Microsoft e tente de novo.\n"
            "Observação: o MSOLEDBSQL que aparece no HeidiSQL é um provedor OLE DB, "
            "que é diferente do driver ODBC que este app usa."
        )

    servidor = montar_servidor_sqlserver(perfil.get("host"), perfil.get("porta"))
    partes = [
        f"DRIVER={{{driver}}}",
        f"SERVER={servidor}",
        f"DATABASE={perfil.get('banco', '')}",
    ]
    if perfil.get("auth_windows"):
        partes.append("Trusted_Connection=yes")
    else:
        partes.append(f"UID={escapar_valor_odbc(perfil.get('usuario', ''))}")
        partes.append(f"PWD={escapar_valor_odbc(perfil.get('senha', ''))}")
    # Necessário em servidores com certificado autoassinado (padrão do Driver 18).
    partes.append("TrustServerCertificate=yes")
    return ";".join(partes) + ";"


SQL_ESTRUTURA_SQLSERVER = """
SELECT
    c.TABLE_NAME,
    c.COLUMN_NAME,
    c.DATA_TYPE,
    CASE WHEN pk.COLUMN_NAME IS NOT NULL THEN 'PRI' ELSE '' END AS COLUMN_KEY
FROM INFORMATION_SCHEMA.COLUMNS AS c
LEFT JOIN (
    SELECT ku.TABLE_SCHEMA, ku.TABLE_NAME, ku.COLUMN_NAME
    FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc
    INNER JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS ku
        ON tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME
       AND tc.CONSTRAINT_SCHEMA = ku.CONSTRAINT_SCHEMA
    WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
) AS pk
    ON pk.TABLE_SCHEMA = c.TABLE_SCHEMA
   AND pk.TABLE_NAME = c.TABLE_NAME
   AND pk.COLUMN_NAME = c.COLUMN_NAME
ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION
"""

SQL_ESTRUTURA_MYSQL = """
SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, COLUMN_KEY
FROM information_schema.columns
WHERE table_schema = %s
ORDER BY TABLE_NAME, ORDINAL_POSITION
"""


def _traduzir_erro_mysql(e, perfil):
    codigo = e.args[0] if e.args else None
    if codigo == 1045:
        return "Usuário ou senha incorretos."
    if codigo == 1049:
        return f"O banco de dados '{perfil.get('banco')}' não existe nesse servidor."
    if codigo == 2003:
        return (f"Não consegui alcançar o servidor em '{perfil.get('host')}:{perfil.get('porta')}'. "
                "Verifique host/porta e se você está na rede (ou VPN) certa.")
    return f"Erro ao conectar ({codigo}): {e}"


def _traduzir_erro_sqlserver(e, perfil):
    sqlstate = e.args[0] if e.args else ""
    texto = str(e)
    servidor = montar_servidor_sqlserver(perfil.get("host"), perfil.get("porta"))

    if sqlstate == "IM002" or "Data source name not found" in texto:
        return ("Driver ODBC de SQL Server não encontrado nesta máquina.\n\n"
                "Instale o \"ODBC Driver 18 for SQL Server\" (ou 17) da Microsoft.")
    if sqlstate == "28000" or "Login failed" in texto:
        if perfil.get("auth_windows"):
            return ("O SQL Server recusou o login do seu usuário do Windows.\n\n"
                    "Confirme com a equipe de infraestrutura se o seu usuário de domínio "
                    "tem permissão de leitura nesse banco.")
        return "Usuário ou senha do SQL Server incorretos."
    if sqlstate in ("08001", "08S01", "HYT00") or "server was not found" in texto.lower():
        return (f"Não consegui alcançar o servidor '{servidor}'.\n\n"
                "Verifique o IP/porta, se a máquina está na rede interna (ou VPN) "
                "e se o SQL Server aceita conexões TCP/IP.")
    if "Cannot open database" in texto or sqlstate == "42000":
        return (f"Não consegui abrir o banco '{perfil.get('banco')}'.\n\n"
                "Confira o nome do banco e se o seu usuário tem permissão de acesso a ele.")
    if "SSL" in texto or "certificate" in texto.lower():
        return ("Falha na negociação de segurança (certificado) com o SQL Server.\n\n"
                f"Detalhe técnico: {texto}")
    return f"Erro ao conectar no SQL Server ({sqlstate}): {texto}"


def buscar_estrutura(perfil):
    """
    Lê a estrutura (tabela, coluna, tipo, chave) do banco informado.
    Devolve lista de tuplas (tabela, coluna, tipo, column_key).
    """
    tipo = perfil.get("tipo", TIPO_MYSQL)
    if tipo == TIPO_SQLSERVER:
        linhas = _buscar_estrutura_sqlserver(perfil)
    else:
        linhas = _buscar_estrutura_mysql(perfil)

    if not linhas:
        raise ErroConexao(
            f"Conectei no servidor, mas não encontrei nenhuma tabela no banco "
            f"'{perfil.get('banco')}'.\n\nConfira o nome do banco em 'Configurar conexões...' "
            "e se o seu usuário tem permissão para ver as tabelas."
        )
    return linhas


def _buscar_estrutura_mysql(perfil):
    if not PYMYSQL_OK:
        raise ErroConexao("A biblioteca 'pymysql' não está instalada.\nRode: pip install pymysql")
    try:
        conexao = pymysql.connect(
            host=perfil["host"],
            port=int(perfil.get("porta") or 3306),
            user=perfil.get("usuario", ""),
            password=perfil.get("senha", ""),
            database=perfil["banco"],
            connect_timeout=8,
        )
    except pymysql.err.OperationalError as e:
        raise ErroConexao(_traduzir_erro_mysql(e, perfil)) from e
    except Exception as e:
        raise ErroConexao(f"Erro inesperado ao conectar: {e}") from e

    try:
        with conexao.cursor() as cur:
            cur.execute(SQL_ESTRUTURA_MYSQL, (perfil["banco"],))
            return list(cur.fetchall())
    finally:
        conexao.close()


def _buscar_estrutura_sqlserver(perfil):
    if not PYODBC_OK:
        raise ErroConexao("A biblioteca 'pyodbc' não está instalada.\nRode: pip install pyodbc")
    connection_string = montar_connection_string(perfil)
    try:
        conexao = pyodbc.connect(connection_string, timeout=8)
    except pyodbc.Error as e:
        raise ErroConexao(_traduzir_erro_sqlserver(e, perfil)) from e
    except Exception as e:
        raise ErroConexao(f"Erro inesperado ao conectar: {e}") from e

    try:
        cur = conexao.cursor()
        cur.execute(SQL_ESTRUTURA_SQLSERVER)
        return [tuple(linha) for linha in cur.fetchall()]
    finally:
        conexao.close()


def testar_conexao(perfil):
    """Valida se dá para conectar. Devolve (ok, mensagem)."""
    tipo = perfil.get("tipo", TIPO_MYSQL)
    try:
        if tipo == TIPO_SQLSERVER:
            if not PYODBC_OK:
                return False, "A biblioteca 'pyodbc' não está instalada.\nRode: pip install pyodbc"
            connection_string = montar_connection_string(perfil)
            conexao = pyodbc.connect(connection_string, timeout=6)
            conexao.close()
        else:
            if not PYMYSQL_OK:
                return False, "A biblioteca 'pymysql' não está instalada.\nRode: pip install pymysql"
            conexao = pymysql.connect(
                host=perfil["host"],
                port=int(perfil.get("porta") or 3306),
                user=perfil.get("usuario", ""),
                password=perfil.get("senha", ""),
                database=perfil["banco"],
                connect_timeout=6,
            )
            conexao.close()
        return True, "Conexão realizada com sucesso!"
    except ErroConexao as e:
        return False, str(e)
    except Exception as e:
        if PYODBC_OK and isinstance(e, pyodbc.Error):
            return False, _traduzir_erro_sqlserver(e, perfil)
        if PYMYSQL_OK and isinstance(e, pymysql.err.OperationalError):
            return False, _traduzir_erro_mysql(e, perfil)
        return False, f"Erro inesperado: {e}"