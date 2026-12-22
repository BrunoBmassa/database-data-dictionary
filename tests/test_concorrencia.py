import json
import os
from datetime import datetime, timedelta

from deteccao_concorrencia import Aviso2Usuarios, GerenciadorSessao


def lock_de(pasta, usuario, computador, idade_seg, pid=999999):
    caminho = os.path.join(pasta, ".locks", f"{usuario}_{computador}_{pid}.lock")
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump({"usuario": usuario, "computador": computador, "pid": pid,
                   "timestamp": (datetime.now() - timedelta(seconds=idade_seg)).isoformat()}, f)
    return caminho


def test_sessao_cria_e_remove_o_proprio_lock(tmp_path):
    s = GerenciadorSessao(str(tmp_path))
    s.iniciar_sessao()
    assert os.path.exists(s.arquivo_lock)
    assert s.detectar_usuarios_ativos() == []                # a própria sessão não conta
    s.encerrar_sessao()
    assert not os.path.exists(s.arquivo_lock)


def test_detecta_quem_esta_vivo_em_outra_maquina(tmp_path):
    s = GerenciadorSessao(str(tmp_path))
    lock_de(str(tmp_path), "outra.pessoa", "MAQUINA-REMOTA", idade_seg=20)
    lock_de(str(tmp_path), "sumiu", "MAQUINA-REMOTA-2", idade_seg=200)
    ativos = s.detectar_usuarios_ativos()
    assert [a["usuario"] for a in ativos] == ["outra.pessoa"]
    assert "outra.pessoa em MAQUINA-REMOTA" in Aviso2Usuarios(ativos).gerar_mensagem_ui()


def test_faxina_de_locks_orfaos(tmp_path):
    os.makedirs(tmp_path / ".locks")
    velho = lock_de(str(tmp_path), "antigo", "MAQUINA-REMOTA", idade_seg=11 * 60)
    recente = lock_de(str(tmp_path), "recente", "MAQUINA-REMOTA", idade_seg=30)
    GerenciadorSessao(str(tmp_path))                         # a faxina roda ao abrir
    assert not os.path.exists(velho) and os.path.exists(recente)


def test_processo_local_morto_some_na_hora(tmp_path):
    s = GerenciadorSessao(str(tmp_path))
    morto = lock_de(str(tmp_path), "eu", s.computador, idade_seg=5, pid=2_000_000_000)
    assert s.detectar_usuarios_ativos() == []
    assert not os.path.exists(morto)


def test_mensagem_vazia_sem_usuarios():
    assert Aviso2Usuarios([]).gerar_mensagem_ui() == ""
