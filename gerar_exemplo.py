"""
Monta uma pasta de dados de exemplo para abrir o app sem servidor nenhum.

    python gerar_exemplo.py
    python mapa_dados_app.py

Cria `exemplo/` com:
    mapa_dados.db   estrutura de três bancos fictícios (cobranca, juridico,
                    telefonia) e algumas colunas já documentadas
    imagens/        prints fictícios de tela, com o campo destacado
    bancos.json     os três bancos, apontando para servidores de exemplo

e grava ao lado do app um `pasta_dados.txt` apontando para essa pasta. O app
lê a estrutura do cache, então abre e navega normalmente mesmo sem conexão.
Para voltar ao normal, apague o `pasta_dados.txt`.
"""

import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

from banco_local import Database, sanitize

AQUI = os.path.dirname(os.path.abspath(__file__))

# banco -> tabela -> [(coluna, tipo, chave)]
ESTRUTURA = {
    "cobranca": {
        "cadastros_tb": [("id_cadastro", "int", "PRI"), ("nmcont", "varchar", ""), ("nome", "varchar", ""),
                         ("cpf_cnpj", "varchar", ""), ("dt_inclusao", "datetime", ""), ("cod_carteira", "int", ""),
                         ("situacao", "char", ""), ("vl_divida", "decimal", "")],
        "contratos_tb": [("id_contrato", "int", "PRI"), ("id_cadastro", "int", ""), ("nr_contrato", "varchar", ""),
                         ("produto", "varchar", ""), ("dt_vencimento", "date", ""), ("dias_atraso", "int", ""),
                         ("vl_original", "decimal", ""), ("vl_atualizado", "decimal", "")],
        "acordos_tb": [("id_acordo", "int", "PRI"), ("id_contrato", "int", ""), ("dt_acordo", "date", ""),
                       ("qtd_parcelas", "int", ""), ("vl_entrada", "decimal", ""), ("status", "char", ""),
                       ("operador", "varchar", "")],
        "parcelas_tb": [("id_parcela", "int", "PRI"), ("id_acordo", "int", ""), ("nr_parcela", "int", ""),
                        ("dt_vencimento", "date", ""), ("vl_parcela", "decimal", ""), ("dt_pagamento", "date", "")],
        "telefones_tb": [("id_telefone", "int", "PRI"), ("id_cadastro", "int", ""), ("ddd", "char", ""),
                         ("numero", "varchar", ""), ("tipo", "char", ""), ("prioridade", "varchar", ""),
                         ("origem", "varchar", "")],
        "ocorrencias_tb": [("id_ocorrencia", "int", "PRI"), ("id_cadastro", "int", ""), ("cod_ocorrencia", "int", ""),
                           ("descr", "text", ""), ("dt_ocorrencia", "datetime", ""), ("usuario", "varchar", "")],
    },
    "juridico": {
        "processos": [("id_processo", "int", "PRI"), ("numero_cnj", "varchar", ""), ("pasta", "varchar", ""),
                      ("acao", "varchar", ""), ("vara", "varchar", ""), ("comarca", "varchar", ""),
                      ("uf", "char", ""), ("valor_causa", "decimal", ""), ("dt_distribuicao", "date", ""),
                      ("arquivado", "tinyint", "")],
        "partes": [("id_parte", "int", "PRI"), ("id_processo", "int", ""), ("nome", "varchar", ""),
                   ("documento", "varchar", ""), ("polo", "char", "")],
        "tramitacoes": [("id_tramitacao", "int", "PRI"), ("id_processo", "int", ""), ("evento", "varchar", ""),
                        ("dt_lancamento", "datetime", ""), ("dt_agendada", "datetime", ""),
                        ("cumprido_em", "datetime", ""), ("responsavel", "varchar", "")],
        "eventos": [("cod_evento", "varchar", "PRI"), ("descricao", "varchar", ""), ("prazo_dias", "int", ""),
                    ("pontos", "decimal", "")],
    },
    "telefonia": {
        "Chamadas": [("CallId", "bigint", "PRI"), ("AgentId", "int", ""), ("StartTime", "datetime", ""),
                     ("EndTime", "datetime", ""), ("Phone", "varchar", ""), ("Disposition", "varchar", "")],
        "Agentes": [("AgentId", "int", "PRI"), ("Login", "varchar", ""), ("Nome", "varchar", ""),
                    ("Equipe", "varchar", "")],
        "Pausas": [("PauseId", "int", "PRI"), ("AgentId", "int", ""), ("Motivo", "varchar", ""),
                   ("Inicio", "datetime", ""), ("Fim", "datetime", "")],
    },
}

# (banco, tabela, coluna, observação, tela do print, campo destacado, campos da tela)
DOCUMENTADAS = [
    ("cobranca", "cadastros_tb", "nmcont",
     "Cadastro do cliente > aba Dados gerais > campo 'Contrato principal'.",
     "Cadastro do cliente", "Contrato principal",
     [("Contrato principal", "000123456789"), ("Nome", "CLIENTE EXEMPLO 00001"),
      ("CPF/CNPJ", "000.000.000-00"), ("Carteira", "VAREJO"), ("Situação", "ATIVO"), ("Inclusão", "02/01/2026")]),
    ("cobranca", "contratos_tb", "dias_atraso",
     "Contratos > grade 'Contratos do cliente' > coluna 'Atraso'. Calculado na carga diária, não editável.",
     "Contratos do cliente", "Atraso",
     [("Contrato", "000123456789"), ("Produto", "CRÉDITO PESSOAL"), ("Vencimento", "10/09/2026"),
      ("Atraso", "99 dias"), ("Valor original", "R$ 1.000,00"), ("Valor atualizado", "R$ 1.234,56")]),
    ("cobranca", "telefones_tb", "prioridade",
     "Telefones > coluna 'Prioridade' (HOT, ALTA, MÉDIA). Define a ordem no discador.",
     "Telefones", "Prioridade",
     [("DDD", "00"), ("Número", "90000-0000"), ("Tipo", "CELULAR"), ("Prioridade", "HOT"),
      ("Origem", "CADASTRO"), ("Validado", "SIM")]),
    ("juridico", "processos", "pasta",
     "Processo > cabeçalho > 'Pasta'. É o número interno, diferente do número CNJ.",
     "Processo", "Pasta",
     [("Pasta", "EX-000001"), ("Número CNJ", "0000000-00.2026.0.00.0000"), ("Ação", "MONITÓRIA"),
      ("Comarca", "COMARCA EXEMPLO"), ("UF", "XX"), ("Valor da causa", "R$ 10.000,00")]),
]

# Só observação, sem print
SO_OBSERVACAO = [
    ("juridico", "tramitacoes", "cumprido_em",
     "Preenchido quando o evento é marcado como cumprido. Vazio = ainda em aberto."),
    ("telefonia", "Chamadas", "Disposition",
     "Tabulação escolhida pelo operador ao encerrar a ligação."),
]


def _fonte(tamanho, negrito=False):
    nomes = ["DejaVuSans-Bold.ttf" if negrito else "DejaVuSans.ttf", "arialbd.ttf" if negrito else "arial.ttf"]
    for nome in nomes:
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tamanho)
    except TypeError:
        return ImageFont.load_default()


def desenhar_print(caminho, titulo, campos, destacado):
    """Desenha um 'print de tela' fictício com o campo documentado em destaque."""
    largura, altura = 900, 360
    img = Image.new("RGB", (largura, altura), "#FFFFFF")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, largura, 38], fill="#DDE3EA")
    d.text((14, 10), f"Sistema Exemplo  ·  {titulo}", fill="#1F2A36", font=_fonte(16, True))
    d.rectangle([0, 38, largura, 70], fill="#F3F5F8")
    abas = ["Dados gerais", "Contratos", "Telefones", "Histórico"]
    ativa = next((i for i, aba in enumerate(abas) if aba.lower()[:8] in titulo.lower()), 0)
    for i, aba in enumerate(abas):
        x = 14 + i * 130
        d.text((x, 46), aba, fill="#1F4E79" if i == ativa else "#5A6470", font=_fonte(13, i == ativa))

    fonte_rotulo, fonte_valor = _fonte(12), _fonte(14)
    for i, (rotulo, valor) in enumerate(campos):
        col, lin = i % 2, i // 2
        x, y = 24 + col * 440, 92 + lin * 86
        d.text((x, y), rotulo, fill="#5A6470", font=fonte_rotulo)
        d.rectangle([x, y + 18, x + 400, y + 50], outline="#B8C2CC", fill="#FAFBFC")
        d.text((x + 8, y + 26), valor, fill="#1F2A36", font=fonte_valor)
        if rotulo == destacado:
            d.rectangle([x - 6, y - 6, x + 406, y + 56], outline="#D0342C", width=3)
    img.save(caminho, format="PNG")


def gerar(pasta=None, gravar_apontador=True):
    pasta = os.path.abspath(pasta or os.path.join(AQUI, "exemplo"))
    imagens = os.path.join(pasta, "imagens")
    os.makedirs(imagens, exist_ok=True)

    caminho_db = os.path.join(pasta, "mapa_dados.db")
    if os.path.exists(caminho_db):
        os.remove(caminho_db)
    db = Database(caminho_db)
    for banco, tabelas in ESTRUTURA.items():
        linhas = [(t, c, tipo, chave) for t, cols in tabelas.items() for c, tipo, chave in cols]
        db.substituir_estrutura(banco, linhas)

    for banco, tabela, coluna, obs, titulo, destacado, campos in DOCUMENTADAS:
        arquivo = f"{sanitize(banco)}__{sanitize(tabela)}__{sanitize(coluna)}.png"
        desenhar_print(os.path.join(imagens, arquivo), titulo, campos, destacado)
        db.salvar_tooltip(banco, tabela, coluna, arquivo, obs)
    for banco, tabela, coluna, obs in SO_OBSERVACAO:
        db.salvar_tooltip(banco, tabela, coluna, None, obs)
    db.conn.close()

    bancos = {
        "cobranca": {"tipo": "mysql", "host": "mysql.exemplo.local", "porta": 3306,
                     "banco": "cobranca", "auth_windows": False},
        "juridico": {"tipo": "mysql", "host": "mysql.exemplo.local", "porta": 3306,
                     "banco": "juridico", "auth_windows": False},
        "telefonia": {"tipo": "sqlserver", "host": "sqlserver.exemplo.local", "porta": 1433,
                      "banco": "telefonia", "auth_windows": True},
    }
    with open(os.path.join(pasta, "bancos.json"), "w", encoding="utf-8") as f:
        json.dump(bancos, f, indent=2, ensure_ascii=False)

    if gravar_apontador:
        with open(os.path.join(AQUI, "pasta_dados.txt"), "w", encoding="utf-8") as f:
            f.write("# Gerado pelo gerar_exemplo.py. Apague para o app voltar a usar a própria pasta.\n")
            f.write(pasta + "\n")

    total = sum(len(c) for t in ESTRUTURA.values() for c in t.values())
    print(f"Exemplo pronto em {pasta}")
    print(f"  {len(ESTRUTURA)} bancos, {total} colunas, "
          f"{len(DOCUMENTADAS) + len(SO_OBSERVACAO)} documentadas ({len(DOCUMENTADAS)} com print)")
    return pasta


if __name__ == "__main__":
    gerar(sys.argv[1] if len(sys.argv) > 1 else None)
