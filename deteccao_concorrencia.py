"""
Detecção de acesso simultâneo ao banco SQLite compartilhado.

Cada instância do app mantém um arquivo em `.locks/` e reescreve o
carimbo de tempo dele a cada 30 segundos — um batimento. Quem quiser
saber se tem mais alguém usando lê os batimentos dos outros.

O que conta como "conectado agora"
----------------------------------
Só o batimento decide: uma sessão está viva se o carimbo dela tem menos
de 90 segundos (três batidas perdidas). Não usamos o PID como prova de
vida, e a razão importa:

- O PID só significa alguma coisa **na mesma máquina**. Perguntar ao
  Windows daqui se o processo 12345 existe não diz nada sobre o processo
  12345 do notebook de outra pessoa — e o número pode até existir aqui,
  por coincidência, em algum processo sem relação nenhuma.
- Mesmo na máquina local, o sistema recicla PID. Um lock abandonado cujo
  número foi reaproveitado por outro programa pareceria uma sessão viva.

Então o PID entra só como atalho, e só quando o lock é desta mesma
máquina: se o processo não existe mais, dá para apagar o lock na hora em
vez de esperar os 90 segundos. É o que acontece quando alguém mata o app
pelo botão de parar do PyCharm, ou pelo Gerenciador de Tarefas, sem
passar pelo fechamento normal que removeria o arquivo.
"""

import getpass
import json
import os
import socket
from datetime import datetime, timedelta
from pathlib import Path

try:
    import psutil
    PSUTIL_OK = True
except ImportError:
    PSUTIL_OK = False


# Intervalo com que cada sessão reescreve o próprio carimbo (a interface
# agenda com esse mesmo valor).
INTERVALO_BATIMENTO_SEG = 30

# Silêncio tolerado antes de considerar a sessão morta: três batidas.
# Curto demais dá alarme falso em rede lenta; longo demais deixa fantasma
# na tela.
LIMITE_SILENCIO_SEG = 90

# Faxina de arquivos esquecidos, para a pasta não acumular lixo eterno.
IDADE_PARA_APAGAR_MIN = 10


class GerenciadorSessao:
    """Publica o batimento desta sessão e lê o das outras."""

    def __init__(self, base_dir, app_version="3.0"):
        self.base_dir = base_dir
        self.locks_dir = os.path.join(base_dir, ".locks")
        self.app_version = app_version
        self.arquivo_lock = None
        self.pid = os.getpid()
        self.usuario = getpass.getuser()
        self.computador = socket.gethostname()

        os.makedirs(self.locks_dir, exist_ok=True)
        self.limpar_locks_orfaos()

    # ------------------------------------------------------------ escrita
    def iniciar_sessao(self):
        self.arquivo_lock = os.path.join(
            self.locks_dir, f"{self.usuario}_{self.computador}_{self.pid}.lock")
        self.atualizar_lock()

    def atualizar_lock(self):
        """Reescreve o carimbo — é isso que prova que a sessão está viva."""
        if not self.arquivo_lock:
            return
        dados = {
            "usuario": self.usuario,
            "computador": self.computador,
            "pid": self.pid,
            "timestamp": datetime.now().isoformat(),
            "versao_app": self.app_version,
        }
        try:
            with open(self.arquivo_lock, "w", encoding="utf-8") as f:
                json.dump(dados, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def encerrar_sessao(self):
        if self.arquivo_lock and os.path.exists(self.arquivo_lock):
            try:
                os.remove(self.arquivo_lock)
            except Exception:
                pass

    # ------------------------------------------------------------ leitura
    def _ler_locks(self):
        """Devolve [(arquivo, dados)] de tudo que dá para ler em .locks/."""
        encontrados = []
        try:
            for arquivo in Path(self.locks_dir).glob("*.lock"):
                try:
                    with open(arquivo, "r", encoding="utf-8") as f:
                        encontrados.append((arquivo, json.load(f)))
                except Exception:
                    # Arquivo pela metade (alguém escrevendo agora) ou
                    # corrompido: ignora nesta passada.
                    pass
        except Exception:
            pass
        return encontrados

    def _e_minha_maquina(self, dados):
        return dados.get("computador") == self.computador

    def _processo_local_morreu(self, dados):
        """
        True só quando dá para afirmar com segurança que o processo acabou.

        Exige ser da mesma máquina — em lock de outro computador o PID
        local não significa nada.
        """
        if not PSUTIL_OK or not self._e_minha_maquina(dados):
            return False
        pid = dados.get("pid")
        if not pid:
            return False
        try:
            return not psutil.pid_exists(int(pid))
        except Exception:
            return False

    def limpar_locks_orfaos(self):
        """
        Apaga locks que com certeza não representam ninguém.

        Dois casos: processo desta máquina que já morreu (o app foi morto
        sem fechar direito), e arquivo velho demais para ter dono.
        """
        limite_velhice = datetime.now() - timedelta(minutes=IDADE_PARA_APAGAR_MIN)
        removidos = 0

        for arquivo, dados in self._ler_locks():
            apagar = False

            if self._processo_local_morreu(dados):
                apagar = True
            else:
                carimbo = self._carimbo(dados)
                if carimbo is None or carimbo < limite_velhice:
                    apagar = True

            if apagar:
                try:
                    arquivo.unlink()
                    removidos += 1
                except Exception:
                    pass
        return removidos

    @staticmethod
    def _carimbo(dados):
        try:
            return datetime.fromisoformat(dados["timestamp"])
        except Exception:
            return None

    def detectar_usuarios_ativos(self, limite_silencio_seg=LIMITE_SILENCIO_SEG):
        """
        Quem mais está com o app aberto agora.

        Devolve lista de dicts com usuario, computador, tempo_decorrido e
        eh_voce (mesmo login em outra máquina/instância). Sessão morta não
        entra na lista — some, em vez de virar um aviso confuso de
        "fulano (inativo)".
        """
        agora = datetime.now()
        limite = agora - timedelta(seconds=limite_silencio_seg)
        ativos = []

        for arquivo, dados in self._ler_locks():
            # Esta mesma sessão nunca conta.
            if dados.get("pid") == self.pid and self._e_minha_maquina(dados):
                continue

            # Processo local já morto: lock é entulho. Some com ele agora,
            # para não voltar a aparecer no próximo abrir.
            if self._processo_local_morreu(dados):
                try:
                    arquivo.unlink()
                except Exception:
                    pass
                continue

            carimbo = self._carimbo(dados)
            if carimbo is None or carimbo < limite:
                continue  # sem batimento recente: considerada desligada

            ativos.append({
                "usuario": dados.get("usuario", "desconhecido"),
                "computador": dados.get("computador", "desconhecido"),
                "tempo_decorrido": self._formatar_duracao(agora - carimbo),
                "eh_voce": dados.get("usuario") == self.usuario,
                "arquivo": arquivo.name,
            })

        return ativos

    @staticmethod
    def _formatar_duracao(delta):
        segundos = max(int(delta.total_seconds()), 0)
        if segundos < 60:
            return f"{segundos} seg"
        if segundos < 3600:
            minutos, resto = divmod(segundos, 60)
            return f"{minutos} min {resto} seg" if resto else f"{minutos} min"
        horas, resto = divmod(segundos, 3600)
        minutos = resto // 60
        return f"{horas}h {minutos} min" if minutos else f"{horas}h"


class Aviso2Usuarios(Exception):
    """Transforma a lista de sessões ativas em texto para a interface."""

    def __init__(self, usuarios, mensagem_cheia=""):
        self.usuarios = usuarios
        self.mensagem_cheia = mensagem_cheia
        super().__init__(mensagem_cheia)

    def gerar_mensagem_ui(self):
        if not self.usuarios:
            return ""

        quantos = len(self.usuarios)
        titulo = ("Mais uma pessoa está com o app aberto agora:"
                  if quantos == 1
                  else f"Mais {quantos} pessoas estão com o app aberto agora:")

        linhas = []
        for u in self.usuarios:
            marca = "  (seu login, em outra janela)" if u.get("eh_voce") else ""
            linhas.append(f"   - {u['usuario']} em {u['computador']}"
                          f"  (ativo há {u['tempo_decorrido']}){marca}")

        rodape = (
            "\n\nCuidado ao cadastrar em tabelas em que outra pessoa esteja cadastrando: "
            "se vocês salvarem a mesma coluna juntos, um cadastro pode se perder.")

        return f"{titulo}\n\n" + "\n".join(linhas) + rodape