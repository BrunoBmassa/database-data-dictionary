import os
import sys
import tempfile

# Credencial e chave de cifra vão para %APPDATA%\MapaDeDados (ver caminhos.py).
# Nos testes, um APPDATA descartável, definido antes de qualquer import do app.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="mapa_testes_")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
