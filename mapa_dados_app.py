"""
Mapa de Dados - Dicas de Campo (Tooltips)
==========================================

Aplicativo de desktop (Tkinter) para cadastrar uma imagem/dica visual por
combinação de BANCO + TABELA + COLUNA, lendo a estrutura direto do banco
de dados — sem depender de planilha.

Bancos suportados:
  - MySQL / MariaDB
  - Microsoft SQL Server, inclusive com autenticação do Windows

Requisitos (instalar uma vez):
    pip install -r requirements.txt

Para rodar:
    python mapa_dados_app.py
"""

import json
import os
import shutil
import sys

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    from PIL import Image, ImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

from conexoes_db import (
    ROTULO_TIPO,
    TIPO_MYSQL,
    TIPO_SQLSERVER,
    ErroConexao,
    GerenciadorConexoes,
    buscar_estrutura,
    escolher_driver_sqlserver,
    testar_conexao,
)

from banco_local import Database, sanitize
from deteccao_concorrencia import GerenciadorSessao, Aviso2Usuarios
from logo_handler import adicionar_logo_toolbar
from compressao_imagem import comprimir_para_png, resumo_economia
from cronometro import Cronometro

from caminhos import (
    DB_PATH,
    ESTADO_PATH,
    IMAGES_DIR,
    PASTA_COMPARTILHADA,
    registrar,
    verificar_pasta_compartilhada,
)

# Cadastros, imagens, locks e logo são do time: ficam na pasta do app.
# Credencial e preferência são de cada pessoa: ver caminhos.py.
BASE_DIR = PASTA_COMPARTILHADA

# A pasta é criada em verificar_pasta_compartilhada(), já com mensagem de
# erro decente se a rede estiver fora do ar.


# ==================================================== janela de conexões
class JanelaConexoes(tk.Toplevel):
    def __init__(self, pai, conexoes, ao_salvar, ao_mudar_lista=None):
        super().__init__(pai)
        self.conexoes = conexoes
        self.ao_salvar = ao_salvar
        self.ao_mudar_lista = ao_mudar_lista
        self.title("Configurar conexões de banco de dados")
        self.geometry("600x520")
        self.transient(pai)
        self.grab_set()

        self.campos = {}
        self.logo_image = None  # Manter referência da logo

        # O notebook é recriado quando a lista de bancos muda, então
        # precisa viver num container próprio.
        self.area_abas = ttk.Frame(self)
        self.area_abas.pack(fill="both", expand=True, padx=10, pady=(10, 4))
        self.notebook = None
        self._montar_notebook()

        barra_bancos = ttk.Frame(self, padding=(10, 0, 10, 0))
        barra_bancos.pack(fill="x")
        ttk.Button(barra_bancos, text="Adicionar banco...",
                   command=self._adicionar_banco).pack(side="left")
        ttk.Button(barra_bancos, text="Remover banco",
                   command=self._remover_banco).pack(side="left", padx=6)

        rodape = ttk.Frame(self, padding=(10, 8, 10, 10))
        rodape.pack(fill="x")
        ttk.Button(rodape, text="Salvar", command=self._salvar_tudo).pack(side="left")
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="left", padx=6)

        driver = escolher_driver_sqlserver()
        texto_driver = f"Driver ODBC de SQL Server detectado: {driver}" if driver \
            else "Nenhum driver ODBC de SQL Server encontrado nesta máquina."
        ttk.Label(rodape, text=texto_driver, foreground="#666666",
                  font=("TkDefaultFont", 8)).pack(side="right")

    def _montar_notebook(self):
        """(Re)constrói uma aba por banco cadastrado."""
        if self.notebook is not None:
            self.notebook.destroy()
        self.campos = {}
        self.notebook = ttk.Notebook(self.area_abas)
        self.notebook.pack(fill="both", expand=True)
        for nome_banco in self.conexoes.listar_bancos():
            self.notebook.add(self._montar_aba(self.notebook, nome_banco),
                              text=nome_banco)

    def _banco_da_aba_atual(self):
        """Nome do banco cuja aba está aberta, ou None."""
        try:
            return self.notebook.tab(self.notebook.select(), "text")
        except Exception:
            return None

    def _adicionar_banco(self):
        JanelaNovoBanco(self, self.conexoes, ao_cadastrar=self._apos_mudar_lista)

    def _remover_banco(self):
        nome = self._banco_da_aba_atual()
        if not nome:
            return
        if not messagebox.askyesno(
                "Remover banco",
                f"Tirar '{nome}' da lista de bancos?\n\n"
                "Os prints e observações já cadastrados NÃO são apagados: eles "
                "continuam guardados e voltam a aparecer se o banco for "
                "cadastrado de novo com o mesmo nome.\n\n"
                "A remoção vale para todo o time.",
                parent=self):
            return
        ok, msg = self.conexoes.remover_banco(nome)
        if not ok:
            messagebox.showwarning("Não foi possível remover", msg, parent=self)
            return
        self._apos_mudar_lista()

    def _apos_mudar_lista(self):
        """Redesenha as abas e avisa a janela principal."""
        self._montar_notebook()
        if callable(self.ao_mudar_lista):
            self.ao_mudar_lista()

    def _montar_aba(self, notebook, nome_banco):
        aba = ttk.Frame(notebook, padding=12)
        aba.columnconfigure(1, weight=1)
        perfil = self.conexoes.obter(nome_banco)

        ttk.Label(aba, text="Tipo de banco:").grid(row=0, column=0, sticky="w", pady=4)
        v_tipo = tk.StringVar(value=ROTULO_TIPO.get(perfil.get("tipo", TIPO_MYSQL)))
        combo_tipo = ttk.Combobox(aba, textvariable=v_tipo, state="readonly",
                                  values=[ROTULO_TIPO[TIPO_MYSQL], ROTULO_TIPO[TIPO_SQLSERVER]])
        combo_tipo.grid(row=0, column=1, sticky="ew", pady=4, padx=(8, 0))

        def campo_texto(linha, rotulo, valor="", mostrar=None):
            ttk.Label(aba, text=rotulo).grid(row=linha, column=0, sticky="w", pady=4)
            var = tk.StringVar(value=str(valor))
            entry = ttk.Entry(aba, textvariable=var, show=mostrar)
            entry.grid(row=linha, column=1, sticky="ew", pady=4, padx=(8, 0))
            return var, entry

        v_host, _ = campo_texto(1, "Servidor / IP:", perfil.get("host", ""))
        v_porta, _ = campo_texto(2, "Porta:", perfil.get("porta", 3306))
        v_banco, _ = campo_texto(3, "Nome do banco:", perfil.get("banco", nome_banco))

        v_auth_win = tk.BooleanVar(value=bool(perfil.get("auth_windows")))
        check_auth = ttk.Checkbutton(aba, text="Usar a autenticação do Windows",
                                     variable=v_auth_win)
        check_auth.grid(row=4, column=1, sticky="w", padx=(8, 0), pady=(2, 4))

        v_usuario, entry_usuario = campo_texto(5, "Usuário:", perfil.get("usuario", ""))
        v_senha, entry_senha = campo_texto(6, "Senha:", "", mostrar="*")

        # Escolha de guardar ou não a senha em disco.
        v_salvar = tk.BooleanVar(value=self.conexoes.quer_salvar_senha(nome_banco))
        linha_salvar = ttk.Frame(aba)
        linha_salvar.grid(row=7, column=1, sticky="ew", padx=(8, 0), pady=(2, 0))
        check_salvar = ttk.Checkbutton(linha_salvar, text="Salvar a senha nesta máquina",
                                       variable=v_salvar)
        check_salvar.pack(side="left")
        btn_esquecer = ttk.Button(
            linha_salvar, text="Esquecer senha salva",
            command=lambda b=nome_banco: self._esquecer_senha(b))
        btn_esquecer.pack(side="left", padx=(12, 0))

        lbl_dica = ttk.Label(aba, text="", foreground="#888888",
                             font=("TkDefaultFont", 8), wraplength=430, justify="left")
        lbl_dica.grid(row=8, column=1, sticky="w", padx=(8, 0), pady=(2, 0))

        lbl_status = ttk.Label(aba, text="", wraplength=430, justify="left")
        lbl_status.grid(row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))

        registro = {
            "tipo": v_tipo, "host": v_host, "porta": v_porta, "banco": v_banco,
            "usuario": v_usuario, "senha": v_senha, "auth_windows": v_auth_win,
            "salvar_senha": v_salvar, "btn_esquecer": btn_esquecer,
            "status": lbl_status, "entry_usuario": entry_usuario,
            "entry_senha": entry_senha, "check_auth": check_auth, "lbl_dica": lbl_dica,
        }
        self.campos[nome_banco] = registro
        v_salvar.trace_add("write", lambda *_, b=nome_banco: self._atualizar_dica_senha(b))
        self._atualizar_dica_senha(nome_banco)

        def atualizar_habilitados(*_):
            eh_sqlserver = v_tipo.get() == ROTULO_TIPO[TIPO_SQLSERVER]
            check_auth.config(state="normal" if eh_sqlserver else "disabled")
            if not eh_sqlserver:
                v_auth_win.set(False)
            usa_windows = eh_sqlserver and v_auth_win.get()
            estado = "disabled" if usa_windows else "normal"
            entry_usuario.config(state=estado)
            entry_senha.config(state=estado)
            # Com autenticação do Windows não existe senha para guardar,
            # então a escolha de salvar perde o sentido.
            check_salvar.config(state=estado)
            btn_esquecer.config(
                state="disabled" if usa_windows
                else ("normal" if self.conexoes.tem_senha_salva(nome_banco) else "disabled"))
            if usa_windows:
                lbl_dica.config(text="Usuário e senha vêm do Windows — nada é guardado.")
            else:
                # O texto certo depende do estado da senha; quem sabe montá-lo
                # é o método. Repetir a lógica aqui foi o que gerou o erro.
                self._atualizar_dica_senha(nome_banco)

        v_tipo.trace_add("write", atualizar_habilitados)
        v_auth_win.trace_add("write", atualizar_habilitados)
        atualizar_habilitados()

        ttk.Button(aba, text="Testar conexão",
                   command=lambda: self._testar(nome_banco)).grid(row=8, column=0, sticky="w", pady=(10, 0))
        return aba

    def _perfil_da_tela(self, nome_banco):
        campos = self.campos[nome_banco]
        tipo = TIPO_SQLSERVER if campos["tipo"].get() == ROTULO_TIPO[TIPO_SQLSERVER] else TIPO_MYSQL
        porta_texto = campos["porta"].get().strip()
        try:
            porta = int(porta_texto)
        except ValueError:
            porta = 1433 if tipo == TIPO_SQLSERVER else 3306
        return {
            "tipo": tipo,
            "host": campos["host"].get().strip(),
            "porta": porta,
            "usuario": campos["usuario"].get().strip(),
            "banco": campos["banco"].get().strip() or nome_banco,
            "auth_windows": bool(campos["auth_windows"].get()),
            "senha_digitada": campos["senha"].get(),
            "salvar_senha": bool(campos["salvar_senha"].get()),
        }

    def _testar(self, nome_banco):
        dados = self._perfil_da_tela(nome_banco)
        perfil = dict(dados)
        perfil["senha"] = dados["senha_digitada"] or self.conexoes.obter(nome_banco).get("senha", "")
        ok, msg = testar_conexao(perfil)
        self.campos[nome_banco]["status"].config(
            text=("✔ " if ok else "✘ ") + msg,
            foreground="#2a7a2a" if ok else "#a24a3f",
        )

    def _salvar_tudo(self):
        for nome_banco in self.conexoes.listar_bancos():
            dados = self._perfil_da_tela(nome_banco)
            self.conexoes.definir(
                nome_banco,
                tipo=dados["tipo"],
                host=dados["host"],
                porta=dados["porta"],
                usuario=dados["usuario"],
                banco=dados["banco"],
                senha_nova=dados["senha_digitada"],
                auth_windows=dados["auth_windows"],
                salvar_senha=dados["salvar_senha"],
            )

        gravadas = [b for b in self.conexoes.listar_bancos() if self.conexoes.tem_senha_salva(b)]
        so_sessao = [b for b in self.conexoes.listar_bancos() if self.conexoes.tem_senha_na_sessao(b)]

        partes = ["Dados de conexão salvos."]
        if gravadas:
            partes.append("Senha guardada nesta máquina (cifrada, só para o seu "
                          f"usuário do Windows): {', '.join(gravadas)}.")
        if so_sessao:
            partes.append("Senha mantida apenas enquanto o app estiver aberto: "
                          f"{', '.join(so_sessao)}.")
        messagebox.showinfo("Conexões salvas", "\n\n".join(partes))
        self.destroy()
        self.ao_salvar()

    def _esquecer_senha(self, nome_banco):
        if not messagebox.askyesno(
                "Esquecer senha",
                f"Apagar a senha do banco '{nome_banco}' guardada nesta máquina?\n\n"
                "Você vai precisar digitá-la de novo na próxima abertura.",
                parent=self):
            return
        self.conexoes.esquecer_senha(nome_banco)
        self.campos[nome_banco]["senha"].set("")
        self._atualizar_dica_senha(nome_banco)
        self.campos[nome_banco]["status"].config(
            text="Senha apagada desta máquina.", foreground="#a06a00")

    def _atualizar_dica_senha(self, nome_banco):
        """Mantém o texto de ajuda coerente com o estado real da senha."""
        campos = self.campos[nome_banco]
        tem_salva = self.conexoes.tem_senha_salva(nome_banco)
        vai_salvar = bool(campos["salvar_senha"].get())

        campos["btn_esquecer"].config(state="normal" if tem_salva else "disabled")

        if not vai_salvar:
            texto = ("A senha valerá só enquanto o app estiver aberto e será pedida "
                     "de novo na próxima vez. Nada é gravado em disco.")
        elif tem_salva:
            texto = ("Já existe uma senha guardada nesta máquina — deixe o campo em "
                     "branco para mantê-la.")
        else:
            texto = ("A senha será guardada cifrada em %APPDATA%, nesta máquina e "
                     "para o seu usuário do Windows. Ninguém do time vê a sua.")
        campos["lbl_dica"].config(text=texto)


# ==================================================== cadastro de banco
class JanelaNovoBanco(tk.Toplevel):
    """
    Formulário de cadastro de um banco novo.

    Pede só a definição da conexão. Usuário e senha ficam de fora de
    propósito: são preenchidos depois, na aba do banco, por cada pessoa
    com o próprio login.
    """

    def __init__(self, pai, conexoes, ao_cadastrar):
        super().__init__(pai)
        self.conexoes = conexoes
        self.ao_cadastrar = ao_cadastrar
        self.title("Adicionar banco de dados")
        self.geometry("520x330")
        self.resizable(False, False)
        self.transient(pai)
        self.grab_set()

        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)

        def campo(linha, rotulo, valor=""):
            ttk.Label(corpo, text=rotulo).grid(row=linha, column=0, sticky="w", pady=5)
            var = tk.StringVar(value=valor)
            ttk.Entry(corpo, textvariable=var).grid(
                row=linha, column=1, sticky="ew", pady=5, padx=(8, 0))
            return var

        ttk.Label(corpo, text="Nome na lista:").grid(row=0, column=0, sticky="w", pady=5)
        self.v_nome = tk.StringVar()
        ttk.Entry(corpo, textvariable=self.v_nome).grid(
            row=0, column=1, sticky="ew", pady=5, padx=(8, 0))

        ttk.Label(corpo, text="Tipo de banco:").grid(row=1, column=0, sticky="w", pady=5)
        self.v_tipo = tk.StringVar(value=ROTULO_TIPO[TIPO_MYSQL])
        combo = ttk.Combobox(corpo, textvariable=self.v_tipo, state="readonly",
                             values=[ROTULO_TIPO[TIPO_MYSQL], ROTULO_TIPO[TIPO_SQLSERVER]])
        combo.grid(row=1, column=1, sticky="ew", pady=5, padx=(8, 0))

        self.v_host = campo(2, "Servidor / IP:")
        self.v_porta = campo(3, "Porta:", "3306")
        self.v_banco = campo(4, "Nome do banco no servidor:")

        self.v_auth = tk.BooleanVar(value=False)
        self.check_auth = ttk.Checkbutton(
            corpo, text="Usar a autenticação do Windows", variable=self.v_auth)
        self.check_auth.grid(row=5, column=1, sticky="w", padx=(8, 0), pady=(2, 4))

        self.lbl_aviso = ttk.Label(
            corpo,
            text="O cadastro vale para o time todo. Cada pessoa informa\n"
                 "depois o próprio usuário e senha, na aba do banco.",
            foreground="#666666", font=("TkDefaultFont", 8), justify="left")
        self.lbl_aviso.grid(row=6, column=1, sticky="w", padx=(8, 0), pady=(4, 0))

        self.lbl_status = ttk.Label(corpo, text="", wraplength=470, justify="left")
        self.lbl_status.grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))

        rodape = ttk.Frame(self, padding=(14, 0, 14, 12))
        rodape.pack(fill="x")
        ttk.Button(rodape, text="Cadastrar", command=self._cadastrar).pack(side="left")
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="left", padx=6)

        # A porta padrão e a autenticação do Windows acompanham o tipo:
        # 3306 no MySQL, 1433 no SQL Server, que é onde o erro de digitação
        # mais aparecia.
        def ao_trocar_tipo(*_):
            eh_sqlserver = self.v_tipo.get() == ROTULO_TIPO[TIPO_SQLSERVER]
            self.check_auth.config(state="normal" if eh_sqlserver else "disabled")
            if not eh_sqlserver:
                self.v_auth.set(False)
            porta = self.v_porta.get().strip()
            if porta in ("", "3306", "1433"):
                self.v_porta.set("1433" if eh_sqlserver else "3306")

        self.v_tipo.trace_add("write", ao_trocar_tipo)
        ao_trocar_tipo()

    def _cadastrar(self):
        tipo = (TIPO_SQLSERVER if self.v_tipo.get() == ROTULO_TIPO[TIPO_SQLSERVER]
                else TIPO_MYSQL)
        try:
            porta = int(self.v_porta.get().strip())
        except ValueError:
            self.lbl_status.config(text="✘ A porta precisa ser um número.",
                                   foreground="#a24a3f")
            return

        ok, msg = self.conexoes.adicionar_banco(
            nome=self.v_nome.get(),
            tipo=tipo,
            host=self.v_host.get(),
            porta=porta,
            banco=self.v_banco.get(),
            auth_windows=self.v_auth.get(),
        )
        if not ok:
            self.lbl_status.config(text="✘ " + msg, foreground="#a24a3f")
            return

        self.destroy()
        if callable(self.ao_cadastrar):
            self.ao_cadastrar()


# ==================================================== janela principal
class App(tk.Tk):
    def __init__(self, crono=None):
        super().__init__()
        self.crono = crono or Cronometro()
        self.title("Mapa de Dados - Dicas de Campo (Tooltips)")
        self.geometry("1150x700")
        self.minsize(980, 620)

        self.crono.marcar("janela")

        self.conexoes = GerenciadorConexoes()
        self.crono.marcar("credenciais")

        self.db = Database(DB_PATH)
        self.crono.marcar("banco_local")

        # Iniciar gerenciamento de sessão (detecção de acesso concorrente)
        self.sessao = GerenciadorSessao(BASE_DIR)
        self.sessao.iniciar_sessao()
        self.crono.marcar("locks")

        # Verificar se há outros usuários usando o app agora
        self._verificar_usuarios_ativos()

        # Timer para atualizar o lock a cada 30 segundos
        self._agendar_atualizacao_lock()

        # Handler para limpar lock ao fechar
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)

        self.banco_atual = self._carregar_ultimo_banco()
        self.tabela_selecionada = None
        self.coluna_selecionada = None
        self.colunas_atual = []
        self.imagem_temp_path = None
        self.imagem_atual_tk = None
        self.imagem_caminho_exibido = None   # o que está na prévia (para o clique)
        self._previa_renderizada_em = (0, 0)  # espaço usado no último desenho
        self._redesenho_agendado = None
        self.logo_image = None  # Manter referência da logo

        self._montar_ui()
        self.crono.marcar("interface")

        if self.db.aviso_migracao:
            messagebox.showinfo("Cadastros antigos migrados", self.db.aviso_migracao)
        self._trocar_banco(self.banco_atual, forcar_consulta=False)
        self.crono.marcar("estrutura")

        # Uma linha no log por abertura: é o que permite comparar máquinas
        # e descobrir se a lentidão é do antivírus ou do nosso código.
        registrar(self.crono.resumo())

    # ------------------------------------------------ estado
    def _carregar_ultimo_banco(self):
        if os.path.exists(ESTADO_PATH):
            try:
                with open(ESTADO_PATH, "r", encoding="utf-8") as f:
                    banco = json.load(f).get("ultimo_banco")
                    if banco in self.conexoes.listar_bancos():
                        return banco
            except Exception:
                pass
        bancos = self.conexoes.listar_bancos()
        return bancos[0] if bancos else ""

    def _salvar_ultimo_banco(self, banco):
        try:
            with open(ESTADO_PATH, "w", encoding="utf-8") as f:
                json.dump({"ultimo_banco": banco}, f)
        except Exception:
            pass

    # ------------------------------------------------ acesso concorrente
    def _verificar_usuarios_ativos(self):
        """Popup de abertura, só quando já tem gente conectada."""
        usuarios = self.sessao.detectar_usuarios_ativos()
        if usuarios:
            messagebox.showwarning("Aviso: acesso simultâneo",
                                   Aviso2Usuarios(usuarios).gerar_mensagem_ui())

    def _atualizar_indicador_usuarios(self):
        """Mantém o indicador do rodapé em dia com quem está conectado."""
        if not hasattr(self, "lbl_usuarios"):
            return
        try:
            self.usuarios_conectados = self.sessao.detectar_usuarios_ativos()
        except Exception:
            self.usuarios_conectados = []

        quantos = len(self.usuarios_conectados)
        if quantos == 0:
            self.lbl_usuarios.config(text="● Só você está usando", foreground="#2a7a2a")
        else:
            plural = "outra pessoa" if quantos == 1 else f"outras {quantos} pessoas"
            self.lbl_usuarios.config(
                text=f"● Atenção: {plural} usando agora (clique para ver quem)",
                foreground="#c0392b")

    def _mostrar_quem_esta_conectado(self, _evento=None):
        usuarios = getattr(self, "usuarios_conectados", [])
        if not usuarios:
            messagebox.showinfo(
                "Ninguém mais conectado",
                "No momento só você está com o app aberto.\n\n"
                "Pode cadastrar à vontade.")
            return
        messagebox.showwarning("Quem está usando agora",
                               Aviso2Usuarios(usuarios).gerar_mensagem_ui())

    def _agendar_atualizacao_lock(self):
        """A cada 30s: renova o próprio lock e relê quem mais está online."""
        try:
            self.sessao.atualizar_lock()
        except Exception:
            pass
        self._atualizar_indicador_usuarios()
        self.after(30000, self._agendar_atualizacao_lock)

    def _ao_fechar(self):
        """Limpar lock e fechar o app."""
        self.sessao.encerrar_sessao()
        self.destroy()

    # ------------------------------------------------ UI
    def _montar_ui(self):
        toolbar = ttk.Frame(self, padding=6)
        toolbar.pack(side="top", fill="x")

        # Logo da equipe (canto direito). Se falhar, o app segue sem ela —
        # mas o motivo vai para o console, para não falhar em silêncio.
        try:
            self.logo_image = adicionar_logo_toolbar(toolbar, BASE_DIR)
        except Exception as e:
            registrar(f"[logo] não foi possível carregar: {e}")

        ttk.Label(toolbar, text="Banco de dados:").pack(side="left", padx=(0, 4))
        self.combo_banco = ttk.Combobox(toolbar, values=self.conexoes.listar_bancos(),
                                        state="readonly", width=18)
        self.combo_banco.set(self.banco_atual)
        self.combo_banco.pack(side="left")
        self.combo_banco.bind("<<ComboboxSelected>>",
                              lambda _e: self._trocar_banco(self.combo_banco.get()))

        ttk.Button(toolbar, text="Atualizar estrutura",
                   command=self._atualizar_estrutura_atual).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Configurar conexões...",
                   command=self._abrir_config_conexoes).pack(side="left")
        ttk.Button(toolbar, text="Abrir pasta de imagens",
                   command=self._abrir_pasta_imagens).pack(side="left", padx=6)

        self.lbl_contador = ttk.Label(toolbar, text="")
        self.lbl_contador.pack(side="right")

        main = ttk.Frame(self, padding=8)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=1)
        main.columnconfigure(2, weight=2)
        main.rowconfigure(1, weight=1)

        ttk.Label(main, text="Tabela  (filtra só esta lista)").grid(row=0, column=0, sticky="w")
        self.busca_tabela = tk.StringVar()
        self.busca_tabela.trace_add("write", lambda *_: self._atualizar_lista_tabelas())
        ttk.Entry(main, textvariable=self.busca_tabela).grid(row=0, column=0, sticky="e", pady=(0, 4))

        frame_tabelas = ttk.Frame(main)
        frame_tabelas.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        frame_tabelas.rowconfigure(0, weight=1)
        frame_tabelas.columnconfigure(0, weight=1)
        self.lista_tabelas = tk.Listbox(frame_tabelas, exportselection=False)
        self.lista_tabelas.grid(row=0, column=0, sticky="nsew")
        sb1 = ttk.Scrollbar(frame_tabelas, command=self.lista_tabelas.yview)
        sb1.grid(row=0, column=1, sticky="ns")
        self.lista_tabelas.config(yscrollcommand=sb1.set)
        self.lista_tabelas.bind("<<ListboxSelect>>", self._on_selecionar_tabela)

        ttk.Label(main, text="Coluna   (✔ = já tem dica cadastrada)").grid(row=0, column=1, sticky="w")
        frame_colunas = ttk.Frame(main)
        frame_colunas.grid(row=1, column=1, sticky="nsew", padx=(0, 6))
        frame_colunas.rowconfigure(0, weight=1)
        frame_colunas.columnconfigure(0, weight=1)
        self.lista_colunas = tk.Listbox(frame_colunas, exportselection=False)
        self.lista_colunas.grid(row=0, column=0, sticky="nsew")
        sb2 = ttk.Scrollbar(frame_colunas, command=self.lista_colunas.yview)
        sb2.grid(row=0, column=1, sticky="ns")
        self.lista_colunas.config(yscrollcommand=sb2.set)
        self.lista_colunas.bind("<<ListboxSelect>>", self._on_selecionar_coluna)

        detalhe = ttk.LabelFrame(main, text="Dica de campo (tooltip)", padding=10)
        detalhe.grid(row=0, column=2, rowspan=2, sticky="nsew")
        detalhe.columnconfigure(0, weight=1)
        detalhe.rowconfigure(1, weight=1)

        self.lbl_selecao = ttk.Label(detalhe, text="Selecione uma tabela e uma coluna",
                                     font=("TkDefaultFont", 10, "bold"))
        self.lbl_selecao.grid(row=0, column=0, sticky="w", pady=(0, 8))

        self.canvas_imagem = tk.Label(detalhe, text="(sem imagem cadastrada)", relief="groove",
                                      width=45, height=15, anchor="center", background="#f4f4f4",
                                      cursor="hand2")
        self.canvas_imagem.grid(row=1, column=0, sticky="nsew", pady=(0, 8))
        # Clique abre no visualizador do Windows, em tamanho real.
        self.canvas_imagem.bind("<Button-1>", self._abrir_imagem_tamanho_real)
        # Redimensionar a janela reajusta a prévia ao novo espaço.
        self.canvas_imagem.bind("<Configure>", self._on_redimensionar_previa)

        self.lbl_info_imagem = ttk.Label(detalhe, text="", foreground="#666666",
                                         font=("TkDefaultFont", 8))
        self.lbl_info_imagem.grid(row=1, column=0, sticky="se", padx=6, pady=(0, 14))

        ttk.Label(detalhe, text="Onde fica no sistema / observação:").grid(row=2, column=0, sticky="w")
        self.txt_descricao = tk.Text(detalhe, height=4, wrap="word")
        self.txt_descricao.grid(row=3, column=0, sticky="ew", pady=(0, 8))

        botoes = ttk.Frame(detalhe)
        botoes.grid(row=4, column=0, sticky="ew")
        ttk.Button(botoes, text="Escolher imagem...", command=self._escolher_imagem).pack(side="left")
        ttk.Button(botoes, text="Salvar", command=self._salvar).pack(side="left", padx=6)
        ttk.Button(botoes, text="Remover cadastro", command=self._remover).pack(side="left")

        self.lbl_status = ttk.Label(detalhe, text="", foreground="#2a7a2a")
        self.lbl_status.grid(row=5, column=0, sticky="w", pady=(8, 0))

        # O título ganha a contagem de colunas em _atualizar_contador, para
        # deixar explícito que esta busca varre o banco inteiro — ao
        # contrário do filtro de cima, que só peneira a lista visível.
        self.busca_frame = ttk.LabelFrame(self, text="Procurar no banco inteiro", padding=8)
        busca_frame = self.busca_frame
        busca_frame.pack(side="bottom", fill="x", padx=8, pady=8)

        linha_busca = ttk.Frame(busca_frame)
        linha_busca.pack(fill="x")

        self.busca_geral = tk.StringVar()
        campo_busca = ttk.Entry(linha_busca, textvariable=self.busca_geral, width=32)
        campo_busca.pack(side="left")
        campo_busca.bind("<Return>", lambda _e: self._buscar_geral())
        ttk.Button(linha_busca, text="Buscar", command=self._buscar_geral).pack(side="left", padx=6)

        ttk.Label(linha_busca, text="Mostrar:").pack(side="left", padx=(10, 4))
        self.filtro_busca = tk.StringVar(value="Todas as colunas")
        combo_filtro = ttk.Combobox(
            linha_busca, textvariable=self.filtro_busca, state="readonly", width=24,
            values=["Todas as colunas", "Só as já documentadas", "Só as com imagem"])
        combo_filtro.pack(side="left")
        combo_filtro.bind("<<ComboboxSelected>>", lambda _e: self._buscar_geral())

        self.lbl_resultado_busca = ttk.Label(linha_busca, text="")
        self.lbl_resultado_busca.pack(side="left", padx=12)

        # Indicador de quem mais está com o app aberto. Fica no rodapé,
        # sempre visível, e é reavaliado a cada 30s junto com o lock.
        self.usuarios_conectados = []
        self.lbl_usuarios = ttk.Label(linha_busca, text="● verificando...",
                                      cursor="hand2", foreground="#888888")
        self.lbl_usuarios.pack(side="right", padx=6)

        # Lista de resultados. Antes a busca achava N e abria só o primeiro,
        # sem deixar ver os outros — daí a tabela em vez de um rótulo.
        frame_resultados = ttk.Frame(busca_frame)
        frame_resultados.pack(fill="x", pady=(6, 0))
        colunas = ("tabela", "coluna", "tipo", "dica", "observacao")
        self.tree_resultados = ttk.Treeview(
            frame_resultados, columns=colunas, show="headings", height=6,
            selectmode="browse")
        for chave, titulo, largura in (
            ("tabela", "Tabela", 210), ("coluna", "Coluna", 190),
            ("tipo", "Tipo", 110), ("dica", "Dica", 60),
            ("observacao", "Observação", 520),
        ):
            self.tree_resultados.heading(chave, text=titulo)
            self.tree_resultados.column(chave, width=largura,
                                        anchor="center" if chave == "dica" else "w")
        self.tree_resultados.pack(side="left", fill="x", expand=True)
        sb_res = ttk.Scrollbar(frame_resultados, command=self.tree_resultados.yview)
        sb_res.pack(side="left", fill="y")
        self.tree_resultados.config(yscrollcommand=sb_res.set)
        self.tree_resultados.bind("<<TreeviewSelect>>", self._ir_para_resultado)
        self.lbl_usuarios.bind("<Button-1>", self._mostrar_quem_esta_conectado)
        self._atualizar_indicador_usuarios()

    # ------------------------------------------------ banco
    def _trocar_banco(self, banco, forcar_consulta=None):
        if not banco:
            return
        self.banco_atual = banco
        self.combo_banco.set(banco)
        self._salvar_ultimo_banco(banco)
        self.busca_tabela.set("")
        self.busca_geral.set("")
        # Resultados são de outro banco: limpar, senão o clique levaria a
        # uma tabela que não existe no banco recém-selecionado.
        self._limpar_resultados()

        if forcar_consulta is False and self.db.contar_colunas(banco) > 0:
            self._recarregar_tabelas_em_memoria()
            self._atualizar_lista_tabelas()
            self._atualizar_contador()
            self._limpar_colunas_e_detalhe()
            return
        self._carregar_estrutura_do_banco(banco, mostrar_sucesso=False)

    def _carregar_estrutura_do_banco(self, banco, mostrar_sucesso=True):
        if not self.conexoes.esta_configurado(banco):
            if self.db.contar_colunas(banco) == 0:
                messagebox.showinfo(
                    "Conexão não configurada",
                    f"O banco '{banco}' ainda não tem os dados de acesso preenchidos.\n\n"
                    "Clique em 'Configurar conexões...' para informar servidor, usuário e senha.",
                )
            self._pos_carregamento()
            return

        perfil = self.conexoes.obter(banco)
        try:
            linhas = buscar_estrutura(perfil)
        except ErroConexao as e:
            if self.db.contar_colunas(banco) > 0:
                messagebox.showwarning(
                    "Sem conexão — usando dados salvos",
                    f"Não consegui atualizar a estrutura de '{banco}' agora:\n\n{e}\n\n"
                    "Mostrando a última estrutura salva localmente (pode estar desatualizada).",
                )
            else:
                messagebox.showerror("Erro ao conectar", f"Banco '{banco}':\n\n{e}")
            self._pos_carregamento()
            return

        total = self.db.substituir_estrutura(banco, linhas)
        self._pos_carregamento()
        if mostrar_sucesso:
            messagebox.showinfo("Estrutura atualizada",
                                f"Carreguei {total} colunas do banco '{banco}'.")

    def _pos_carregamento(self):
        # A estrutura acabou de mudar: descartar a lista em memória.
        self._recarregar_tabelas_em_memoria()
        self._atualizar_lista_tabelas()
        self._atualizar_contador()
        self._limpar_colunas_e_detalhe()

    def _atualizar_estrutura_atual(self):
        self._carregar_estrutura_do_banco(self.banco_atual, mostrar_sucesso=True)

    def _abrir_config_conexoes(self):
        JanelaConexoes(self, self.conexoes,
                       ao_salvar=lambda: self._trocar_banco(self.banco_atual, forcar_consulta=True),
                       ao_mudar_lista=self._atualizar_lista_bancos)

    def _atualizar_lista_bancos(self):
        """
        Repõe o seletor do topo depois de cadastrar ou remover um banco.

        Se o banco que estava aberto foi removido, cai no primeiro da
        lista em vez de ficar apontando para o que não existe mais.
        """
        bancos = self.conexoes.listar_bancos()
        self.combo_banco.config(values=bancos)
        if self.banco_atual not in bancos:
            if bancos:
                self._trocar_banco(bancos[0], forcar_consulta=False)
            return
        self.combo_banco.set(self.banco_atual)

    # ------------------------------------------------ ações
    def _abrir_pasta_imagens(self):
        try:
            if sys.platform.startswith("win"):
                os.startfile(IMAGES_DIR)
            elif sys.platform == "darwin":
                os.system(f'open "{IMAGES_DIR}"')
            else:
                os.system(f'xdg-open "{IMAGES_DIR}"')
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def _recarregar_tabelas_em_memoria(self):
        """
        Relê a lista de tabelas do banco local e guarda em memória.

        Chamada quando o conteúdo muda de verdade: troca de banco ou
        "Atualizar estrutura". Filtrar não precisa reconsultar.
        """
        self.tabelas_em_memoria = self.db.listar_tabelas(self.banco_atual)

    def _atualizar_lista_tabelas(self):
        # Este método roda a cada TECLA digitada no filtro. Consultar o
        # banco aqui significava varrer as milhares de linhas da estrutura nove
        # vezes para escrever "cadastros" — barato em disco local, caro
        # através do SMB. A lista de tabelas muda raramente; o filtro, o
        # tempo todo. Então ela fica em memória.
        if getattr(self, "tabelas_em_memoria", None) is None:
            self._recarregar_tabelas_em_memoria()

        termo = self.busca_tabela.get().strip().lower()
        self.lista_tabelas.delete(0, "end")
        for tabela in self.tabelas_em_memoria:
            if termo in tabela.lower():
                self.lista_tabelas.insert("end", tabela)

    def _limpar_colunas_e_detalhe(self):
        self.lista_colunas.delete(0, "end")
        self.tabela_selecionada = None
        self.coluna_selecionada = None
        self.colunas_atual = []
        self._limpar_detalhe()

    def _on_selecionar_tabela(self, _evt):
        sel = self.lista_tabelas.curselection()
        if not sel:
            return
        self.tabela_selecionada = self.lista_tabelas.get(sel[0])
        self.coluna_selecionada = None
        self.colunas_atual = self.db.listar_colunas(self.banco_atual, self.tabela_selecionada)

        self.lista_colunas.delete(0, "end")
        for coluna, tipo, pk, tem_dica in self.colunas_atual:
            marca = "✔ " if tem_dica else "   "
            self.lista_colunas.insert("end", f"{marca}{coluna} ({tipo}){'  [PK]' if pk else ''}")
        self._limpar_detalhe()

    def _on_selecionar_coluna(self, _evt):
        sel = self.lista_colunas.curselection()
        if not sel or not self.tabela_selecionada:
            return
        coluna, tipo, pk, _tem_dica = self.colunas_atual[sel[0]]
        self.coluna_selecionada = coluna
        self.imagem_temp_path = None
        self.lbl_selecao.config(text=f"{self.tabela_selecionada}.{coluna}   ({tipo}){'  [PK]' if pk else ''}")

        registro = self.db.get_tooltip(self.banco_atual, self.tabela_selecionada, coluna)
        self.txt_descricao.delete("1.0", "end")
        if registro:
            imagem_arquivo, descricao, data_cadastro = registro
            caminho = os.path.join(IMAGES_DIR, imagem_arquivo) if imagem_arquivo else None
            self._mostrar_imagem(caminho)
            if descricao:
                self.txt_descricao.insert("1.0", descricao)
            self.lbl_status.config(text=f"Cadastrado em {data_cadastro}", foreground="#2a7a2a")
        else:
            self._mostrar_imagem(None)
            self.lbl_status.config(text="Ainda sem imagem cadastrada", foreground="#888888")

    def _selecionar_coluna_por_nome(self, coluna):
        for i, (nome, _tipo, _pk, _dica) in enumerate(self.colunas_atual):
            if nome == coluna:
                self.lista_colunas.selection_clear(0, "end")
                self.lista_colunas.selection_set(i)
                self.lista_colunas.see(i)
                self._on_selecionar_coluna(None)
                return

    def _limpar_detalhe(self):
        self.lbl_selecao.config(text="Selecione uma coluna")
        self.txt_descricao.delete("1.0", "end")
        self._mostrar_imagem(None)
        self.lbl_status.config(text="")

    def _espaco_disponivel_previa(self):
        """
        Quanto espaço a área de prévia tem de fato, agora.

        Usar um valor fixo aqui era o bug: um print largo e baixo (a barra
        de topo de um sistema, por exemplo) cabia na largura muito antes de
        usar a altura, e sobrava uma tira minúscula ilegível no meio de um
        painel enorme.
        """
        largura = self.canvas_imagem.winfo_width() - 10
        altura = self.canvas_imagem.winfo_height() - 10
        # Antes do primeiro layout o Tk devolve 1; aí vale um padrão.
        if largura < 60 or altura < 60:
            return 620, 420
        return largura, altura

    def _mostrar_imagem(self, caminho):
        self.imagem_caminho_exibido = caminho if (caminho and os.path.exists(caminho)) else None

        if self.imagem_caminho_exibido and PIL_OK:
            try:
                with Image.open(caminho) as bruta:
                    largura_real, altura_real = bruta.size
                    img = bruta.copy()
                max_l, max_a = self._espaco_disponivel_previa()
                # Nunca ampliar além do tamanho real: esticar print de tela
                # só deixa o texto borrado, não mais legível.
                escala = min(max_l / largura_real, max_a / altura_real, 1.0)
                if escala < 1.0:
                    img = img.resize((max(int(largura_real * escala), 1),
                                      max(int(altura_real * escala), 1)), Image.LANCZOS)

                self.imagem_atual_tk = ImageTk.PhotoImage(img)
                self.canvas_imagem.config(image=self.imagem_atual_tk, text="")
                self._previa_renderizada_em = (max_l, max_a)

                zoom = f" — exibida a {escala * 100:.0f}%" if escala < 1.0 else ""
                self.lbl_info_imagem.config(
                    text=f"{largura_real}×{altura_real} px{zoom} · clique para abrir em tamanho real")
                return
            except Exception as e:
                registrar(f"[prévia] falhou: {e}")

        self.imagem_atual_tk = None
        texto = "(sem imagem cadastrada)"
        if caminho and not PIL_OK:
            texto = "(instale 'pillow' para pré-visualizar imagens)"
        self.canvas_imagem.config(image="", text=texto)
        self.lbl_info_imagem.config(text="")

    def _on_redimensionar_previa(self, _evento=None):
        """
        Reajusta a prévia quando a janela muda de tamanho.

        Com debounce e com um limiar: redesenhar a imagem muda o tamanho do
        Label, o que dispara outro <Configure> — sem isso, entra em laço.
        """
        if not getattr(self, "imagem_caminho_exibido", None):
            return
        anterior = getattr(self, "_previa_renderizada_em", (0, 0))
        atual = self._espaco_disponivel_previa()
        if abs(atual[0] - anterior[0]) < 12 and abs(atual[1] - anterior[1]) < 12:
            return
        if getattr(self, "_redesenho_agendado", None):
            self.after_cancel(self._redesenho_agendado)
        self._redesenho_agendado = self.after(
            150, lambda: self._mostrar_imagem(self.imagem_caminho_exibido))

    def _abrir_imagem_tamanho_real(self, _evento=None):
        """Abre a imagem no visualizador padrão do sistema."""
        caminho = getattr(self, "imagem_caminho_exibido", None)
        if not caminho:
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(caminho)
            elif sys.platform == "darwin":
                os.system(f'open "{caminho}"')
            else:
                os.system(f'xdg-open "{caminho}"')
        except Exception as e:
            messagebox.showerror("Erro ao abrir imagem", str(e))

    def _escolher_imagem(self):
        if not self.coluna_selecionada:
            messagebox.showwarning("Atenção", "Selecione uma tabela e uma coluna primeiro.")
            return
        caminho = filedialog.askopenfilename(
            title="Escolher imagem",
            filetypes=[("Imagens", "*.png *.jpg *.jpeg *.gif *.bmp")],
        )
        if caminho:
            self.imagem_temp_path = caminho
            self._mostrar_imagem(caminho)
            self.lbl_status.config(text="Imagem escolhida. Clique em 'Salvar' para confirmar.",
                                   foreground="#a06a00")

    def _salvar(self):
        if not self.tabela_selecionada or not self.coluna_selecionada:
            messagebox.showwarning("Atenção", "Selecione uma tabela e uma coluna primeiro.")
            return

        registro_atual = self.db.get_tooltip(self.banco_atual, self.tabela_selecionada, self.coluna_selecionada)
        nome_arquivo_final = registro_atual[0] if registro_atual else None

        aviso_tamanho = ""
        if self.imagem_temp_path:
            # Sempre .png: a compressão converte para PNG, então manter a
            # extensão da origem deixaria um .jpg com conteúdo PNG dentro.
            nome_anterior = nome_arquivo_final
            nome_arquivo_final = (
                f"{sanitize(self.banco_atual)}__{sanitize(self.tabela_selecionada)}__"
                f"{sanitize(self.coluna_selecionada)}.png"
            )
            destino = os.path.join(IMAGES_DIR, nome_arquivo_final)
            try:
                antes, depois = comprimir_para_png(self.imagem_temp_path, destino)
                aviso_tamanho = " " + resumo_economia(antes, depois)
            except Exception as e:
                # Compressão é otimização, não requisito: se falhar, grava
                # o original em vez de perder o cadastro do usuário.
                registrar(f"[imagem] compressão falhou, copiando original: {e}")
                shutil.copyfile(self.imagem_temp_path, destino)

            # Cadastro antigo podia ter outra extensão (.jpg/.bmp); sem isso
            # o arquivo velho ficaria órfão na pasta para sempre.
            if nome_anterior and nome_anterior != nome_arquivo_final:
                antigo = os.path.join(IMAGES_DIR, nome_anterior)
                if os.path.exists(antigo):
                    try:
                        os.remove(antigo)
                    except OSError:
                        pass

        descricao = self.txt_descricao.get("1.0", "end").strip()
        if not nome_arquivo_final and not descricao:
            messagebox.showwarning("Atenção", "Escolha uma imagem ou escreva uma observação antes de salvar.")
            return

        self.db.salvar_tooltip(self.banco_atual, self.tabela_selecionada,
                               self.coluna_selecionada, nome_arquivo_final, descricao)
        self.imagem_temp_path = None
        self.lbl_status.config(text="Salvo com sucesso!" + aviso_tamanho, foreground="#2a7a2a")

        coluna = self.coluna_selecionada
        self._on_selecionar_tabela(None)
        self._selecionar_coluna_por_nome(coluna)
        self._atualizar_contador()

    def _remover(self):
        if not self.tabela_selecionada or not self.coluna_selecionada:
            return
        if not messagebox.askyesno("Confirmar", "Remover o cadastro desta coluna?"):
            return
        registro = self.db.get_tooltip(self.banco_atual, self.tabela_selecionada, self.coluna_selecionada)
        if registro and registro[0]:
            caminho = os.path.join(IMAGES_DIR, registro[0])
            if os.path.exists(caminho):
                try:
                    os.remove(caminho)
                except OSError:
                    pass
        self.db.remover_tooltip(self.banco_atual, self.tabela_selecionada, self.coluna_selecionada)
        coluna = self.coluna_selecionada
        self._on_selecionar_tabela(None)
        self._selecionar_coluna_por_nome(coluna)
        self._atualizar_contador()

    def _atualizar_contador(self):
        total = self.db.contar_colunas(self.banco_atual)
        cadastrados = self.db.contar_tooltips(self.banco_atual)
        # O replace tem de ficar preso ao número: aplicado na frase inteira,
        # ele trocava também a vírgula de "coluna, de tabela".
        total_formatado = f"{total:,}".replace(",", ".")
        self.busca_frame.config(
            text=f"Procurar nas {total_formatado} colunas de '{self.banco_atual}'"
                 f" — por nome de coluna, de tabela ou palavra da observação")
        self.lbl_contador.config(
            text=f"[{self.banco_atual}] {cadastrados} de {total} colunas com tooltip cadastrado")

    FILTROS_BUSCA = {
        "Todas as colunas": "todas",
        "Só as já documentadas": "documentadas",
        "Só as com imagem": "com_imagem",
    }

    def _limpar_resultados(self, aviso=""):
        self.tree_resultados.delete(*self.tree_resultados.get_children())
        self.lbl_resultado_busca.config(text=aviso)

    def _buscar_geral(self):
        termo = self.busca_geral.get().strip()
        filtro = self.FILTROS_BUSCA.get(self.filtro_busca.get(), "todas")

        if not termo and filtro == "todas":
            self._limpar_resultados("Digite algo para buscar.")
            return

        linhas, truncado = self.db.buscar(self.banco_atual, termo, filtro)
        self._limpar_resultados()

        if not linhas:
            self.lbl_resultado_busca.config(text="Nada encontrado.")
            return

        for tabela, coluna, tipo, pk, imagem, descricao in linhas:
            if imagem:
                marca = "✔ img"
            elif descricao:
                marca = "✔"
            else:
                marca = ""
            resumo = " ".join(descricao.split())          # tira quebras de linha
            if len(resumo) > 110:
                resumo = resumo[:107] + "..."
            self.tree_resultados.insert(
                "", "end",
                values=(tabela, coluna, f"{tipo}{'  [PK]' if pk == 'PRI' else ''}",
                        marca, resumo))

        if truncado:
            texto = f"Mais de {len(linhas)} resultados — refine a busca."
        else:
            texto = f"{len(linhas)} resultado(s). Clique para abrir."
        self.lbl_resultado_busca.config(text=texto)

    def _ir_para_resultado(self, _evento=None):
        selecao = self.tree_resultados.selection()
        if not selecao:
            return
        valores = self.tree_resultados.item(selecao[0], "values")
        if len(valores) >= 2:
            self._selecionar_programaticamente(valores[0], valores[1])

    def _selecionar_programaticamente(self, tabela, coluna):
        self.busca_tabela.set("")
        self._atualizar_lista_tabelas()
        for i in range(self.lista_tabelas.size()):
            if self.lista_tabelas.get(i) == tabela:
                self.lista_tabelas.selection_clear(0, "end")
                self.lista_tabelas.selection_set(i)
                self.lista_tabelas.see(i)
                self._on_selecionar_tabela(None)
                break
        self._selecionar_coluna_por_nome(coluna)


def main():
    crono = Cronometro()
    ok, erro = verificar_pasta_compartilhada()
    crono.marcar("pasta_dados")
    if not ok:
        # Janela mínima só para conseguir mostrar o messagebox — sem isso o
        # Tk não desenha diálogo nenhum e o app morre calado.
        raiz = tk.Tk()
        raiz.withdraw()
        messagebox.showerror("Pasta do aplicativo indisponível", erro)
        raiz.destroy()
        return 1
    App(crono).mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())