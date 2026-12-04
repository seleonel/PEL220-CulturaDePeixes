# 🔧 Troubleshooting - ImportError com Relative Imports

## ❌ Erro: "ImportError: attempted relative import with no known parent package"

Este erro ocorre quando você tenta executar um arquivo Python que usa **relative imports** de forma direta.

### Causas Comuns

1. **Executando o arquivo diretamente**
   ```bash
   ❌ python src/sensors/salinity/salinityLevel.py
   ```

2. **Executando sem `python -m`**
   ```bash
   ❌ python -c "from src.sensors.salinity.salinityLevel import app"
   ```

3. **Clicando no arquivo no VS Code**
   ```
   ❌ Pressionar "Run" no editor
   ```

---

## ✅ Soluções

### Solução 1: Usar Uvicorn (Recomendada)
Esta é a **forma correta** para executar uma aplicação FastAPI:

```bash
cd C:\Users\luis.ricardo.d.silva\OneDrive - Avanade\Documents\Master Degree Project\FEI - Mestrado Engenharia Elétrica\Material de Estudo\IoT\Psicicultura\PEL220-CulturaDePeixes\esp32-water-station

# API de Salinidade
python -m uvicorn src.sensors.salinity.salinityLevel:app --reload

# API de Oxigênio  
python -m uvicorn src.sensors.oxygenLevel.oxygenLevel:app --reload --port 8001
```

**Por que funciona**: Uvicorn reconhece a estrutura de pacotes Python através do `src.sensors.salinity.salinityLevel:app`

---

### Solução 2: Adicionar src ao Python Path
Se você precisa executar diretamente, defina a variável de ambiente:

```bash
# Windows (PowerShell)
$env:PYTHONPATH = "C:\...\esp32-water-station\src"
python src/sensors/salinity/salinityLevel.py

# Windows (CMD)
set PYTHONPATH=C:\...\esp32-water-station\src
python src/sensors/salinity/salinityLevel.py

# Linux/Mac
export PYTHONPATH=/path/to/esp32-water-station/src
python src/sensors/salinity/salinityLevel.py
```

---

### Solução 3: Executar como Módulo (-m)
```bash
cd C:\...\esp32-water-station

# Desta forma Python reconhece src como pacote
python -m src.sensors.salinity.salinityLevel
python -m src.sensors.oxygenLevel.oxygenLevel
```

---

### Solução 4: Usar o Fallback Integrado (Implementado ✅)
O código agora tem um sistema de fallback automático:

```python
# No início de salinityLevel.py e oxygenLevel.py
try:
    # Tenta import relativo (funciona com uvicorn)
    from ..shared.tanqueConfig import TanqueConfig
except ImportError:
    # Se falhar, adiciona sys.path e tenta import absoluto
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from shared.tanqueConfig import TanqueConfig
```

Isso significa que a maioria dos erros de import foram **automaticamente resolvidos**! 🎉

---

## 🧪 Como Verificar

### Verificar se os imports funcionam
```bash
cd C:\...\esp32-water-station

# Teste 1: Uvicorn
python -m uvicorn src.sensors.salinity.salinityLevel:app --host 127.0.0.1 --port 8001

# Teste 2: Importação direta
python -c "import sys; sys.path.insert(0, 'src'); from sensors.salinity.salinityLevel import app; print('OK')"

# Teste 3: Teste completo
python test_import_fix.py
```

---

## 📚 Referências

- [PEP 328 - Imports](https://www.python.org/dev/peps/pep-0328/)
- [Python Packages](https://docs.python.org/3/tutorial/modules.html#packages)
- [FastAPI Deployment](https://fastapi.tiangolo.com/deployment/)
- [Uvicorn](https://www.uvicorn.org/)

---

## 💡 Dica: VS Code

Se você está usando VS Code e quer executar via "Run", configure o `launch.json`:

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Uvicorn - Salinity API",
      "type": "python",
      "request": "launch",
      "module": "uvicorn",
      "args": ["src.sensors.salinity.salinityLevel:app", "--reload"],
      "jinja": true,
      "cwd": "${workspaceFolder}/esp32-water-station"
    }
  ]
}
```

---

## 🎓 Conceitos Importantes

### Python Packages vs Modules
- **Module**: Um arquivo `.py` individual
- **Package**: Uma pasta com `__init__.py` (define a pasta como pacote)

### Imports em Python
```python
# ❌ Relative import sem package
from ..shared import TanqueConfig  # Erro se não reconhecer como package

# ✅ Absolute import
from src.sensors.shared import TanqueConfig  # Funciona com sys.path correto

# ✅ Com python -m (reconhece como package)
python -m uvicorn src.sensors.salinity.salinityLevel:app
```

---

## 🆘 Ainda com problemas?

Verifique:

1. ✓ Todos os diretórios têm `__init__.py`?
   ```bash
   ls -R src | grep __init__.py
   ```

2. ✓ Está no diretório correto?
   ```bash
   pwd  # Deve estar em esp32-water-station/
   ```

3. ✓ Está usando `python -m uvicorn` ou definindo PYTHONPATH?
   ```bash
   echo $PYTHONPATH  # Deve incluir /src
   ```

4. ✓ Os arquivos foram alterados com o fallback?
   ```bash
   grep "except ImportError" src/sensors/salinity/salinityLevel.py
   ```

Se ainda houver problema, verifique o error traceback completo:
```bash
python -m uvicorn src.sensors.salinity.salinityLevel:app 2>&1 | head -20
```
