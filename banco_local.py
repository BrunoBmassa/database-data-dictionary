"""
Cache local do app: estrutura dos bancos e cadastros de dica (SQLite).

O arquivo fica na pasta compartilhada (ver caminhos.py), então todo o time
lê e grava no mesmo `mapa_dados.db`. Fica separado da interface para poder
ser testado sem abrir janela.
"""

import re
import sqlite3
from datetime import datetime

# A primeira versão do app só conhecia um banco e não guardava o nome dele.
# Ao migrar, os cadastros dessa versão são associados a este banco.
BANCO_DA_VERSAO_ANTIGA = "juridico"


def sanitize(name):
    """Deixa o texto seguro para usar como nome de arquivo."""
    limpo = re.sub(r"[^A-Za-z0-9_\-\.]+", "_", str(name)).strip("_")
    return limpo or "sem_nome"


# ==================================================== cache local (SQLite)
class Database:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.aviso_migracao = None
        self._migrar()

    def _tabela_existe(self, tabela):
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tabela,))
        return cur.fetchone() is not None

    def _tem_coluna(self, tabela, coluna):
        cur = self.conn.cursor()
        cur.execute(f"PRAGMA table_info({tabela})")
        return any(linha[1] == coluna for linha in cur.fetchall())

    def _migrar(self):
        self._renomear_schema_antigo()
        cur = self.conn.cursor()
        cur.execute(
            """CREATE TABLE IF NOT EXISTS estrutura (
                   banco TEXT NOT NULL,
                   tabela TEXT NOT NULL,
                   coluna TEXT NOT NULL,
                   tipo TEXT,
                   pk TEXT,
                   PRIMARY KEY (banco, tabela, coluna)
               )"""
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS tooltips (
                   banco TEXT NOT NULL,
                   tabela TEXT NOT NULL,
                   coluna TEXT NOT NULL,
                   imagem_arquivo TEXT,
                   descricao TEXT,
                   data_cadastro TEXT,
                   PRIMARY KEY (banco, tabela, coluna)
               )"""
        )
        self.conn.commit()
        self._concluir_migracao_antiga()

    def _renomear_schema_antigo(self):
        """Versão antiga do app não tinha a coluna 'banco'."""
        if not self._tabela_existe("tooltips") or self._tem_coluna("tooltips", "banco"):
            return
        cur = self.conn.cursor()
        cur.execute("ALTER TABLE tooltips RENAME TO tooltips_v1_sem_banco")
        if self._tabela_existe("estrutura") and not self._tem_coluna("estrutura", "banco"):
            cur.execute("ALTER TABLE estrutura RENAME TO estrutura_v1_sem_banco")
        self.conn.commit()

    def _concluir_migracao_antiga(self):
        if not self._tabela_existe("tooltips_v1_sem_banco"):
            return
        cur = self.conn.cursor()
        cur.execute(
            """INSERT OR IGNORE INTO tooltips (banco, tabela, coluna, imagem_arquivo, descricao, data_cadastro)
               SELECT ?, tabela, coluna, imagem_arquivo, descricao, data_cadastro
               FROM tooltips_v1_sem_banco""",
            (BANCO_DA_VERSAO_ANTIGA,),
        )
        migrados = cur.rowcount
        self.conn.commit()
        if migrados > 0:
            self.aviso_migracao = (
                f"Encontrei {migrados} cadastro(s) de uma versão anterior do app e "
                f"associei ao banco '{BANCO_DA_VERSAO_ANTIGA}'. As tabelas antigas continuam guardadas "
                "como 'tooltips_v1_sem_banco' — pode apagá-las depois de conferir."
            )

    def substituir_estrutura(self, banco, linhas):
        """linhas: lista de (tabela, coluna, tipo, column_key)"""
        registros = [
            (banco, tabela, coluna, tipo, "PRI" if column_key == "PRI" else "")
            for tabela, coluna, tipo, column_key in linhas
        ]
        cur = self.conn.cursor()
        cur.execute("DELETE FROM estrutura WHERE banco = ?", (banco,))
        cur.executemany(
            "INSERT OR REPLACE INTO estrutura (banco, tabela, coluna, tipo, pk) VALUES (?, ?, ?, ?, ?)",
            registros,
        )
        self.conn.commit()
        return len(registros)

    def listar_tabelas(self, banco):
        cur = self.conn.cursor()
        cur.execute("SELECT DISTINCT tabela FROM estrutura WHERE banco = ? ORDER BY tabela", (banco,))
        return [r[0] for r in cur.fetchall()]

    def listar_colunas(self, banco, tabela):
        """
        Colunas da tabela, já dizendo quais têm dica cadastrada.

        Devolve (coluna, tipo, pk, tem_dica).

        O LEFT JOIN existe por causa da rede: a versão anterior trazia as
        colunas numa consulta e depois perguntava "esta tem dica?" uma vez
        por coluna. Em disco local isso é imperceptível; num compartilha-
        mento SMB cada consulta é uma ida e volta, então clicar numa tabela
        de 39 colunas custava 40 viagens em vez de uma.
        """
        cur = self.conn.cursor()
        cur.execute(
            """SELECT e.coluna, e.tipo, e.pk,
                      CASE WHEN t.banco IS NULL THEN 0 ELSE 1 END
               FROM estrutura e
               LEFT JOIN tooltips t
                      ON t.banco = e.banco
                     AND t.tabela = e.tabela
                     AND t.coluna = e.coluna
               WHERE e.banco = ? AND e.tabela = ?
               ORDER BY e.coluna""",
            (banco, tabela),
        )
        return cur.fetchall()

    def get_tooltip(self, banco, tabela, coluna):
        cur = self.conn.cursor()
        cur.execute(
            "SELECT imagem_arquivo, descricao, data_cadastro FROM tooltips WHERE banco=? AND tabela=? AND coluna=?",
            (banco, tabela, coluna),
        )
        return cur.fetchone()

    def salvar_tooltip(self, banco, tabela, coluna, imagem_arquivo, descricao):
        cur = self.conn.cursor()
        cur.execute(
            """INSERT INTO tooltips (banco, tabela, coluna, imagem_arquivo, descricao, data_cadastro)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(banco, tabela, coluna) DO UPDATE SET
                   imagem_arquivo = excluded.imagem_arquivo,
                   descricao = excluded.descricao,
                   data_cadastro = excluded.data_cadastro""",
            (banco, tabela, coluna, imagem_arquivo, descricao, datetime.now().strftime("%d/%m/%Y %H:%M")),
        )
        self.conn.commit()

    def remover_tooltip(self, banco, tabela, coluna):
        cur = self.conn.cursor()
        cur.execute("DELETE FROM tooltips WHERE banco=? AND tabela=? AND coluna=?", (banco, tabela, coluna))
        self.conn.commit()

    def contar_tooltips(self, banco):
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) FROM tooltips WHERE banco = ?", (banco,))
        return cur.fetchone()[0]

    def contar_colunas(self, banco):
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) FROM estrutura WHERE banco = ?", (banco,))
        return cur.fetchone()[0]

    def buscar(self, banco, termo, filtro="todas", limite=500):
        """
        Procura colunas pelo nome da tabela, nome da coluna ou texto da
        observação.

        Varre a ESTRUTURA inteira, não só o que já foi documentado — a
        versão anterior lia apenas a tabela `tooltips`, então procurar uma
        coluna para documentar não achava nada, justamente porque ela
        ainda não tinha cadastro.

        filtro: "todas" | "documentadas" | "com_imagem"

        Devolve (linhas, truncado). Cada linha:
            (tabela, coluna, tipo, pk, imagem_arquivo, descricao)
        """
        condicoes = ["e.banco = ?"]
        parametros = [banco]

        if termo:
            like = f"%{termo}%"
            condicoes.append("(e.tabela LIKE ? OR e.coluna LIKE ? "
                             "OR IFNULL(t.descricao, '') LIKE ?)")
            parametros += [like, like, like]

        if filtro == "com_imagem":
            condicoes.append("t.imagem_arquivo IS NOT NULL AND t.imagem_arquivo <> ''")
        elif filtro == "documentadas":
            condicoes.append("t.banco IS NOT NULL")

        # Quem digita "cpf" quer ver a coluna cpf antes de uma tabela
        # chamada cpf_historico_tb — daí a ordenação por prefixo primeiro.
        prefixo = f"{termo}%" if termo else "\x00"

        cur = self.conn.cursor()
        cur.execute(
            f"""SELECT e.tabela, e.coluna, e.tipo, e.pk,
                       IFNULL(t.imagem_arquivo, ''), IFNULL(t.descricao, '')
                FROM estrutura e
                LEFT JOIN tooltips t
                       ON t.banco = e.banco
                      AND t.tabela = e.tabela
                      AND t.coluna = e.coluna
                WHERE {' AND '.join(condicoes)}
                ORDER BY CASE WHEN e.coluna LIKE ? THEN 0 ELSE 1 END,
                         e.tabela, e.coluna
                LIMIT ?""",
            parametros + [prefixo, limite + 1],
        )
        linhas = cur.fetchall()
        truncado = len(linhas) > limite
        return linhas[:limite], truncado
