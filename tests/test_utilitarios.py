from PIL import Image, ImageDraw

from compressao_imagem import comprimir_para_png, formatar_tamanho, resumo_economia
from cronometro import Cronometro


def test_print_de_tela_vira_paleta(tmp_path):
    origem, destino = tmp_path / "print.bmp", tmp_path / "print.png"
    img = Image.new("RGB", (800, 400), "white")
    d = ImageDraw.Draw(img)
    for i in range(20):
        d.rectangle([10, 10 + i * 19, 790, 25 + i * 19], outline="#B8C2CC", fill="#FAFBFC")
        d.text((14, 12 + i * 19), f"Campo {i}: valor de exemplo", fill="black")
    img.save(origem)
    antes, depois = comprimir_para_png(str(origem), str(destino))
    assert depois < antes
    assert Image.open(destino).mode == "P"


def test_foto_continua_em_cores_reais(tmp_path):
    origem, destino = tmp_path / "grad.png", tmp_path / "saida.png"
    img = Image.new("RGB", (256, 256))
    img.putdata([(x, y, (x * y) % 256) for y in range(256) for x in range(256)])
    img.save(origem)
    comprimir_para_png(str(origem), str(destino))
    assert Image.open(destino).mode == "RGB"


def test_textos_de_tamanho():
    assert formatar_tamanho(512) == "512 B"
    assert formatar_tamanho(1536) == "1,5 KB"
    assert formatar_tamanho(3 * 1024 * 1024) == "3,0 MB"
    assert "75% menor" in resumo_economia(4000, 1000)
    assert resumo_economia(1000, 1000).startswith("Imagem salva (")


def test_cronometro():
    c = Cronometro()
    c.marcar("janela"); c.marcar("interface")
    r = c.resumo()
    assert r.startswith("[abertura]") and "janela=" in r and "interface=" in r


def test_exemplo_monta_pasta_completa(tmp_path):
    import gerar_exemplo
    from banco_local import Database
    pasta = gerar_exemplo.gerar(str(tmp_path / "exemplo"), gravar_apontador=False)
    db = Database(str(tmp_path / "exemplo" / "mapa_dados.db"))
    assert db.contar_tooltips("cobranca") == 3
    assert db.contar_colunas("telefonia") > 0
    assert len(list((tmp_path / "exemplo" / "imagens").glob("*.png"))) == len(gerar_exemplo.DOCUMENTADAS)
    assert (tmp_path / "exemplo" / "bancos.json").exists() and pasta.endswith("exemplo")
