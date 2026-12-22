"""
Onde cada arquivo do app mora.

Existem dois lugares, e a distinção é de segurança, não de organização:

PASTA_COMPARTILHADA — a pasta de rede onde o app está.
    Vai o que é do time: `mapa_dados.db` (os cadastros), `imagens/`,
    `.locks/` (quem está usando agora) e a `logo.png`. É para todo mundo
    ver o trabalho de todo mundo — esse é o objetivo do app.

PASTA_DO_USUARIO — %APPDATA%\\MapaDeDados na máquina de cada pessoa.
    Vai a credencial de banco: `conexoes.json` e `chave.key`. Cada um
    entra com o SEU login do MySQL.

Por que a credencial não pode ficar na pasta de rede
----------------------------------------------------
A senha é cifrada, mas a chave que decifra é um arquivo comum. Se os dois
ficam lado a lado numa pasta que o time inteiro abre, a cifra não protege
de ninguém que tenha acesso à pasta: é tranca com a chave pendurada na
maçaneta. Na prática, quem abrisse o app herdaria a conexão de quem
configurou primeiro e entraria no banco como aquela pessoa — some a
rastreabilidade no servidor, e a troca de senha de um derruba todos.

Sobre o .exe
------------
Empacotado com PyInstaller, `__file__` aponta para a pasta temporária
onde o executável se descompacta (`_MEIxxxxx`), que o Windows apaga ao
fechar. Usar isso como base gravaria o banco de cadastros num diretório
descartável — tudo perdido ao sair. Quando está congelado, portanto, a
base é a pasta onde o `.exe` está de fato.
"""

import os
import sys


NOME_PASTA_USUARIO = "MapaDeDados"

# Arquivo opcional, ao lado do executável, com o caminho da pasta de dados.
# Serve para instalar o app numa pasta e guardar os dados em outra — por
# exemplo, o programa em cada máquina e os cadastros na rede.
ARQUIVO_APONTADOR = "pasta_dados.txt"


def pasta_do_programa():
    """Onde o programa está — a pasta do .exe, ou a do script."""
    if getattr(sys, "frozen", False):
        # PyInstaller: o que interessa é onde o .exe está, não a pasta
        # temporária de descompactação.
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def pasta_compartilhada():
    """
    Pasta dos dados do time (cadastros, imagens, locks).

    Por padrão é a mesma do programa. Se existir um `pasta_dados.txt` ao
    lado dele, o caminho escrito lá manda — é o que permite distribuir o
    executável instalado localmente em cada máquina, apontando todos para
    a mesma pasta de rede.
    """
    programa = pasta_do_programa()
    apontador = os.path.join(programa, ARQUIVO_APONTADOR)
    if os.path.exists(apontador):
        try:
            with open(apontador, "r", encoding="utf-8-sig") as f:
                for linha in f:
                    caminho = linha.strip()
                    # Ignora linhas vazias e comentários com #
                    if caminho and not caminho.startswith("#"):
                        return os.path.normpath(os.path.expandvars(caminho))
        except Exception:
            pass
    return programa


def pasta_do_usuario():
    """Pasta particular desta pessoa, criada se não existir."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    caminho = os.path.join(base, NOME_PASTA_USUARIO)
    try:
        os.makedirs(caminho, exist_ok=True)
    except Exception:
        # Sem AppData gravável, cair para a pasta do app é melhor que
        # quebrar — o app avisa quando isso acontece.
        return pasta_compartilhada()
    return caminho


PASTA_COMPARTILHADA = pasta_compartilhada()
PASTA_DO_USUARIO = pasta_do_usuario()


def encontrar_pasta_imagens(raiz):
    """
    Usa a pasta de imagens que já existe, seja qual for a caixa do nome.

    O Windows não distingue "Imagens" de "imagens", mas o Python devolve o
    nome como está escrito. Procurar antes de assumir evita apontar para um
    caminho com grafia diferente da real — e evita criar uma segunda pasta
    caso o app um dia rode num sistema que distingue maiúsculas.
    """
    try:
        for nome in os.listdir(raiz):
            if nome.lower() == "imagens" and os.path.isdir(os.path.join(raiz, nome)):
                return os.path.join(raiz, nome)
    except Exception:
        pass
    return os.path.join(raiz, "Imagens")


# --- do time (pasta de rede)
DB_PATH = os.path.join(PASTA_COMPARTILHADA, "mapa_dados.db")
# Quais bancos existem e onde ficam. Fica na pasta compartilhada de
# propósito: servidor, porta e tipo não são segredo e são iguais para
# todo mundo, então quem cadastra um banco novo cadastra para o time
# inteiro. A credencial continua em %APPDATA%, por pessoa.
BANCOS_PATH = os.path.join(PASTA_COMPARTILHADA, "bancos.json")
IMAGES_DIR = encontrar_pasta_imagens(PASTA_COMPARTILHADA)

# --- de cada pessoa (máquina local)
CONFIG_PATH = os.path.join(PASTA_DO_USUARIO, "conexoes.json")
CHAVE_PATH = os.path.join(PASTA_DO_USUARIO, "chave.key")
ESTADO_PATH = os.path.join(PASTA_DO_USUARIO, "estado.json")


LOG_PATH = os.path.join(PASTA_DO_USUARIO, "mapa_dados.log")


def registrar(mensagem):
    """
    Anota uma falha não fatal no log, sem nunca lançar exceção.

    Empacotado com `--windowed` não existe console: o `print` some no
    vácuo (o CPython descarta a escrita quando sys.stdout é None). Como
    essas mensagens existem justamente para o app não falhar calado, elas
    precisam ir para um arquivo.
    """
    try:
        from datetime import datetime
        carimbo = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{carimbo}] {mensagem}\n")
    except Exception:
        pass  # log é conveniência; jamais pode derrubar o app
    # No modo script o console continua útil durante o desenvolvimento.
    try:
        if sys.stderr is not None:
            print(mensagem, file=sys.stderr)
    except Exception:
        pass


def verificar_pasta_compartilhada():
    """
    Confere se dá para gravar na pasta do app antes de o app tentar.

    Numa pasta de rede isso falha por motivos banais e frequentes: VPN
    caída, servidor em manutenção, notebook fora do escritório, permissão
    só de leitura. Sem esta checagem o usuário recebe um traceback de
    SQLite ("unable to open database file") antes mesmo de a janela
    aparecer — mensagem que não ajuda ninguém a resolver.

    Devolve (ok, mensagem_de_erro).
    """
    pasta = PASTA_COMPARTILHADA

    if not os.path.isdir(pasta):
        return False, (
            f"Não consegui acessar a pasta do aplicativo:\n\n{pasta}\n\n"
            "Verifique se você está na rede da empresa (ou na VPN) e se "
            "tem permissão para abrir essa pasta.")

    teste = os.path.join(pasta, ".teste_escrita.tmp")
    try:
        with open(teste, "w") as f:
            f.write("ok")
        os.remove(teste)
    except Exception as e:
        return False, (
            f"A pasta do aplicativo está acessível, mas não consigo gravar nela:\n\n"
            f"{pasta}\n\nDetalhe técnico: {e}\n\n"
            "Peça à equipe de infraestrutura permissão de gravação nessa pasta — "
            "o app precisa escrever os cadastros e os prints.")

    try:
        os.makedirs(IMAGES_DIR, exist_ok=True)
    except Exception as e:
        return False, f"Não consegui criar a pasta de imagens:\n\n{IMAGES_DIR}\n\n{e}"

    return True, ""


def migrar_arquivo_antigo(nome, destino):
    """
    Traz para a pasta do usuário um arquivo que ficou na pasta do app.

    Versões anteriores gravavam conexoes.json/chave.key ao lado do
    script. Sem isso, quem já tinha configurado precisaria digitar tudo
    de novo — e o arquivo antigo continuaria exposto na rede.
    """
    antigo = os.path.join(PASTA_COMPARTILHADA, nome)
    if not os.path.exists(antigo) or os.path.exists(destino):
        return False
    try:
        import shutil
        shutil.move(antigo, destino)
        return True
    except Exception:
        try:
            import shutil
            shutil.copyfile(antigo, destino)
            return True
        except Exception:
            return False