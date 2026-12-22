"""
Compressão das imagens cadastradas.

Print de tela é um caso particular: tem pouquíssimas cores (fundos
chapados, texto, bordas). Reduzir a paleta para 256 cores costuma ser
*visualmente idêntico* — em captura de tela pura o erro medido dá zero —
e derruba o arquivo em ~85%.

Duas coisas que testei e descartei:

- **Redimensionar**: piora. O LANCZOS suaviza as bordas e inventa cores
  intermediárias, o que estraga justamente o que faz o PNG comprimir bem.
  Num teste, reduzir para 1600px fez o arquivo pular de 21 KB para 134 KB.
- **JPEG**: piora e ainda degrada. Deu arquivo maior que o PNG original e
  suja o texto com artefato de anel.

Por isso: nada de redimensionar, nada de JPEG. Só paleta + PNG otimizado,
com um guarda-chuva para o caso de a imagem não ser um print de tela.
"""

import os

from PIL import Image, ImageChops, ImageStat


# Acima disso a redução de paleta deixa de ser invisível (imagem com
# gradiente/foto em vez de print). Medido como diferença média por canal,
# 0-255. Print de tela dá ~0; um gradiente deu ~4.
ERRO_MAXIMO_ACEITAVEL = 2.0


def _achatar_em_branco(img):
    """Tira a transparência, colocando a imagem sobre fundo branco."""
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fundo = Image.new("RGB", img.size, "#ffffff")
        fundo.paste(img, mask=img.split()[-1])
        return fundo
    return img.convert("RGB")


def _erro_medio(a, b):
    """Diferença média por canal entre duas imagens (0 = idênticas)."""
    diferenca = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    return max(ImageStat.Stat(diferenca).mean)


def comprimir_para_png(caminho_origem, caminho_destino):
    """
    Grava a imagem comprimida em PNG no destino.

    Devolve (bytes_antes, bytes_depois). Se qualquer coisa der errado,
    deixa o erro subir — quem chama decide se copia o original.
    """
    bytes_antes = os.path.getsize(caminho_origem)

    with Image.open(caminho_origem) as bruta:
        original = _achatar_em_branco(bruta)

    # Candidata 1: paleta de 256 cores (o grande ganho, quando dá).
    paletizada = original.quantize(colors=256, method=Image.MEDIANCUT)
    if _erro_medio(original, paletizada) <= ERRO_MAXIMO_ACEITAVEL:
        escolhida = paletizada
    else:
        # Não é print de tela — guarda em cores reais, só otimizado.
        escolhida = original

    escolhida.save(caminho_destino, format="PNG", optimize=True)
    bytes_depois = os.path.getsize(caminho_destino)

    # Se por algum motivo a "compressão" engordou o arquivo, o original
    # era melhor. Acontece com PNG já otimizado por outra ferramenta.
    if bytes_depois >= bytes_antes and caminho_origem.lower().endswith(".png"):
        import shutil
        shutil.copyfile(caminho_origem, caminho_destino)
        bytes_depois = bytes_antes

    return bytes_antes, bytes_depois


def formatar_tamanho(n_bytes):
    """1536 -> '1,5 KB'."""
    if n_bytes < 1024:
        return f"{n_bytes} B"
    if n_bytes < 1024 * 1024:
        return f"{n_bytes / 1024:.1f} KB".replace(".", ",")
    return f"{n_bytes / (1024 * 1024):.1f} MB".replace(".", ",")


def resumo_economia(bytes_antes, bytes_depois):
    """Frase pronta para mostrar ao usuário depois de salvar."""
    if bytes_depois >= bytes_antes:
        return f"Imagem salva ({formatar_tamanho(bytes_depois)})."
    economia = 100 * (bytes_antes - bytes_depois) / bytes_antes
    return (f"Imagem salva: {formatar_tamanho(bytes_antes)} → "
            f"{formatar_tamanho(bytes_depois)} ({economia:.0f}% menor).")