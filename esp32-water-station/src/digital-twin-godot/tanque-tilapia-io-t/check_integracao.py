"""Safe, offline static checks. Does not contact Orion or send commands."""
from pathlib import Path
import ast
import re

root = Path(__file__).resolve().parent
names = ["orion", "principal", "regras", "tanque_3d", "camera_orbita", "catalogo", "config", "editor_regra", "gemeo", "grafico", "interface", "modelo"]
for name in names:
    path = root / "scripts" / (name + ".gd")
    data = path.read_text(encoding="utf-8")
    assert data.startswith("extends "), name
    assert re.search(r"^(?:static )?func ", data, re.M), name
    for dep in re.findall(r'preload\("res://([^\"]+)"\)', data):
        assert (root / dep).exists(), (name, dep)
    assert not re.search(r"http://orion:|/v2/entities|http://iot-agent|http://esp32|http://aerator-controller", data), name
    # Minimal lexer balance check for accidental multiline GDScript strings.
    quoted, escape, brackets = False, False, []
    for char in data:
        if char == "\\" and quoted and not escape:
            escape = True
            continue
        if char == '"' and not escape:
            quoted = not quoted
        if not quoted and char in "([{":
            brackets.append(char)
        elif not quoted and char in ")]}":
            assert brackets and "([{".index(brackets.pop()) == ")]}".index(char), name
        escape = False
    assert not quoted and not brackets, name
print("OK: 12/12 scripts, preloads, strings, delimitadores e sem API Orion direta")

patch = root / "patch_digital_twin_context.py"
ast.parse(patch.read_text(encoding="utf-8"))
print("OK: patch Python de endpoint read-only compilável")
