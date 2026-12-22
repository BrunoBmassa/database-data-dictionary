"""
Logo da equipe na interface.

Procura por um arquivo de logo na pasta do app e devolve uma imagem
pronta para o Tkinter. Se não achar nenhum, desenha um placeholder.

Nomes aceitos (nesta ordem):
    logo.png, imagens/logo.png, logo.jpg, imagens/logo.jpg
"""

import os
import sys

import tkinter as tk

try:
    from PIL import Image, ImageTk, ImageDraw
    PIL_OK = True
except ImportError:
    PIL_OK = False


NOMES_LOGO = [
    "logo.png",
    os.path.join("imagens", "logo.png"),
    "logo.jpg",
    os.path.join("imagens", "logo.jpg"),
]

COR_PLACEHOLDER = "#1F4E79"


def encontrar_arquivo_logo(base_dir):
    """
    Devolve o caminho do primeiro arquivo de logo encontrado, ou None.

    Procura em duas raízes, nesta ordem:

    1. `base_dir` — a pasta de dados. É a que ganha, para o time poder
       trocar a marca sem recompilar nada.
    2. O interior do pacote (`sys._MEIPASS`, que no onedir do PyInstaller
       é a subpasta `_internal`). É a reserva embutida no build.

    A segunda raiz existia no `--add-data` do empacotamento mas não aqui:
    o executável levava a logo dentro de `_internal` e este código nunca
    olhava lá, então o app caía no placeholder mesmo tendo o arquivo.
    """
    raizes = [base_dir]
    embutido = getattr(sys, "_MEIPASS", None)
    if embutido and embutido != base_dir:
        raizes.append(embutido)

    for raiz in raizes:
        for nome in NOMES_LOGO:
            caminho = os.path.join(raiz, nome)
            if os.path.exists(caminho):
                return caminho
    return None


def _placeholder():
    """Desenha um placeholder simples com o nome do app."""
    img = Image.new("RGB", (200, 64), color=COR_PLACEHOLDER)
    draw = ImageDraw.Draw(img)
    draw.text((100, 22), "MAPA DE DADOS", fill="#ffffff", anchor="mm")
    draw.text((100, 44), "dicas de campo", fill="#9CC3E6", anchor="mm")
    return img


def _achatar_em_branco(img):
    """
    Remove a transparência colocando a imagem sobre fundo branco.

    Sem isso, um PNG com fundo transparente vira um retângulo preto no
    Tkinter (que não compõe alfa sozinho).
    """
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fundo = Image.new("RGB", img.size, "#ffffff")
        fundo.paste(img, mask=img.split()[-1])
        return fundo
    return img.convert("RGB")


def carregar_logo(base_dir, max_width=240, max_height=56):
    """
    Carrega a logo (ou o placeholder) já redimensionada.

    Devolve o PhotoImage do Tkinter. Levanta RuntimeError se o Pillow
    não estiver instalado.
    """
    if not PIL_OK:
        raise RuntimeError("Pillow não instalado — rode: pip install pillow")

    arquivo = encontrar_arquivo_logo(base_dir)
    img = None
    if arquivo:
        try:
            img = _achatar_em_branco(Image.open(arquivo))
        except Exception:
            img = None
    if img is None:
        img = _placeholder()

    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(img)


def adicionar_logo_toolbar(frame, base_dir, max_width=240, max_height=56):
    """
    Coloca a logo no canto direito de um frame.

    Para mudar o tamanho, altere max_width/max_height aqui ou na chamada.
    A proporção é sempre preservada — a imagem encolhe até caber nos dois
    limites, então o menor dos dois é quem manda.

    Devolve o PhotoImage — quem chama PRECISA guardar essa referência,
    senão o coletor de lixo do Python apaga a imagem da tela.
    """
    img_tk = carregar_logo(base_dir, max_width, max_height)
    # tk.Label (não ttk) porque aceita 'image' + fundo branco explícito.
    rotulo = tk.Label(frame, image=img_tk, background="#ffffff", borderwidth=0)
    rotulo.image = img_tk
    rotulo.pack(side="right", padx=(18, 2))
    return img_tk