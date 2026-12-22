"""
Medição do tempo de abertura, gravada no log.

Existe porque "o app demora para abrir" tem causas muito diferentes e
indistinguíveis pela janela: o antivírus varrendo as DLLs do pacote, uma
consulta ao banco travando no timeout, a pasta de rede lenta. Cada uma
pede uma providência diferente, então o primeiro passo é saber qual é.

A medida importante é a divisão entre dois blocos:

    antes do Python  — descompactação do PyInstaller, carga das DLLs e
                       varredura do antivírus. Fora do alcance do código.
    dentro do app    — o que o nosso código faz.

Sem essa separação, otimizar vira adivinhação: dá para passar o dia
enxugando a interface quando os 28 segundos estavam no antivírus.
"""

import time

try:
    import psutil
    PSUTIL_OK = True
except ImportError:
    PSUTIL_OK = False


def segundos_antes_do_python():
    """
    Quanto tempo passou entre o processo nascer e o Python rodar.

    No executável isso é o bootloader do PyInstaller mais o antivírus.
    Devolve None quando não dá para medir.
    """
    if not PSUTIL_OK:
        return None
    try:
        return max(time.time() - psutil.Process().create_time(), 0.0)
    except Exception:
        return None


class Cronometro:
    """Marca etapas e devolve uma linha só, pronta para o log."""

    def __init__(self):
        self.inicio = time.perf_counter()
        self.ultimo = self.inicio
        self.etapas = []
        self.antes_do_python = segundos_antes_do_python()

    def marcar(self, nome):
        agora = time.perf_counter()
        self.etapas.append((nome, agora - self.ultimo))
        self.ultimo = agora

    def resumo(self):
        dentro = self.ultimo - self.inicio
        partes = "  ".join(f"{nome}={seg:.1f}s" for nome, seg in self.etapas)

        if self.antes_do_python is None:
            return f"[abertura] dentro do app={dentro:.1f}s  |  {partes}"

        # `antes_do_python` foi medido quando o cronômetro nasceu, ou seja,
        # já é só o trecho anterior ao nosso código. O total é a soma dos
        # dois — tratá-lo como o total foi o erro da primeira versão, que
        # imprimia um TOTAL menor que uma das suas partes.
        fora = self.antes_do_python
        total = fora + dentro
        return (f"[abertura] TOTAL={total:.1f}s  "
                f"(antes do Python={fora:.1f}s, dentro do app={dentro:.1f}s)"
                f"  |  {partes}")