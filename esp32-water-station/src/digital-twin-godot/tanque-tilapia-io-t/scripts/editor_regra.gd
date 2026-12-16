extends PanelContainer
## Editor threshold; salvo no Python. Regras periódicas só leitura.
const Catalogo = preload("res://scripts/catalogo.gd")
signal salvar(definicao: Dictionary)
signal cancelar
const MODELOS := [
 {"titulo":"Aerar quando O2 cair", "atuador":2, "acao":"on", "sensor":1, "op":"below", "gatilho":4.8, "liberacao":5.8, "prio":5},
 {"titulo":"Recircular água quando esquentar", "atuador":1, "acao":"on", "sensor":0, "op":"above", "gatilho":30.5, "liberacao":29.0, "prio":4},
 {"titulo":"Arraçoar com água saudável", "atuador":0, "acao":"on", "sensor":1, "op":"above", "gatilho":5.5, "liberacao":5.0, "prio":3}
]
var id_atual := ""
var _periodica := false
var _nome: LineEdit
var _desc: LineEdit
var _modelo: OptionButton
var _atuador: OptionButton
var _acao: OptionButton
var _sensor: OptionButton
var _operador: OptionButton
var _gatilho: SpinBox
var _liberacao: SpinBox
var _prioridade: SpinBox
var _duracao: SpinBox
var _ligada: CheckBox
var _erro: Label
func _init() -> void:
 theme_type_variation = "Cartao"
 var vb := VBoxContainer.new()
 vb.add_theme_constant_override("separation", 6)
 add_child(vb)
 vb.add_child(_label("Nova / editar regra"))
 _modelo = OptionButton.new()
 _modelo.add_item("Começar de um modelo…")
 for m in MODELOS: _modelo.add_item(m["titulo"])
 _modelo.item_selected.connect(_ao_modelo)
 vb.add_child(_modelo)
 _nome = _texto(vb, "Nome")
 _desc = _texto(vb, "Descrição")
 _atuador = OptionButton.new()
 for a in Catalogo.ATUADORES: _atuador.add_item(a["rotulo"])
 _atuador.item_selected.connect(func(_i: int) -> void: _atualizar_acoes())
 _acao = OptionButton.new()
 vb.add_child(_linha(vb, "Atuador", _atuador, _acao))
 _atualizar_acoes()
 _sensor = OptionButton.new()
 for s in Catalogo.SENSORES: _sensor.add_item(s["rotulo"])
 _sensor.item_selected.connect(func(_i: int) -> void: _ajustar_faixa(true))
 _operador = OptionButton.new()
 _operador.add_item("acima de")
 _operador.add_item("abaixo de")
 vb.add_child(_linha(vb, "Sensor", _sensor, _operador))
 _gatilho = _spin(0, 100, 0.1)
 _liberacao = _spin(0, 100, 0.1)
 vb.add_child(_linha(vb, "Gatilho / liberação", _gatilho, _liberacao))
 _ajustar_faixa(true)
 _prioridade = _spin(1, 10, 1)
 _duracao = _spin(0, 86400, 1)
 vb.add_child(_linha(vb, "Prioridade / duração (s)", _prioridade, _duracao))
 _ligada = CheckBox.new()
 _ligada.text = "Regra habilitada"
 vb.add_child(_ligada)
 _erro = _label("")
 _erro.add_theme_color_override("font_color", Color("#ff8787"))
 vb.add_child(_erro)
 var hb := HBoxContainer.new()
 vb.add_child(hb)
 var cancelar_btn := Button.new()
 cancelar_btn.text = "Cancelar"
 cancelar_btn.pressed.connect(func() -> void: cancelar.emit())
 hb.add_child(cancelar_btn)
 var salvar_btn := Button.new()
 salvar_btn.text = "Salvar regra"
 salvar_btn.pressed.connect(_ao_salvar)
 hb.add_child(salvar_btn)
 limpar()
func _label(texto: String) -> Label:
 var l := Label.new()
 l.text = texto
 return l
func _linha(_pai: Control, rotulo: String, a: Control, b: Control) -> HBoxContainer:
 var h := HBoxContainer.new()
 var label := _label(rotulo)
 label.custom_minimum_size.x = 155
 h.add_child(label)
 a.size_flags_horizontal = Control.SIZE_EXPAND_FILL
 b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
 h.add_child(a)
 h.add_child(b)
 return h
func _texto(pai: Control, label: String) -> LineEdit:
 var e := LineEdit.new()
 pai.add_child(_linha(pai, label, e, Control.new()))
 return e
func _spin(lo: float, hi: float, passo: float) -> SpinBox:
 var s := SpinBox.new()
 s.min_value = lo
 s.max_value = hi
 s.step = passo
 s.custom_minimum_size.x = 100
 return s
func _atualizar_acoes() -> void:
 if _acao == null or _atuador == null: return
 var a: Dictionary = Catalogo.ATUADORES[_atuador.selected]
 _acao.clear()
 _acao.add_item(str(a["verbo_on"]))
 _acao.add_item(str(a["verbo_off"]))
 _acao.select(0)
func _ajustar_faixa(sugerir: bool) -> void:
 if _sensor == null or _gatilho == null: return
 var s: Dictionary = Catalogo.SENSORES[_sensor.selected]
 for spin in [_gatilho, _liberacao]:
  spin.min_value = s["min"]
  spin.max_value = s["max"]
  spin.step = s["passo"]
  spin.suffix = str(s["unidade"])
 if sugerir:
  _gatilho.value = (float(s["min"]) + float(s["max"])) / 2
  _liberacao.value = _gatilho.value
func limpar() -> void:
 id_atual = ""
 _periodica = false
 _modelo.select(0)
 _nome.text = ""
 _desc.text = ""
 _atuador.select(0)
 _atualizar_acoes()
 _sensor.select(0)
 _operador.select(0)
 _ajustar_faixa(true)
 _prioridade.value = 1
 _duracao.value = 0
 _ligada.button_pressed = true
 _erro.text = ""
func _ao_modelo(index: int) -> void:
 if index <= 0: return
 var m: Dictionary = MODELOS[index - 1]
 _nome.text = m["titulo"]
 _atuador.select(m["atuador"])
 _atualizar_acoes()
 _acao.select(0 if m["acao"] == "on" else 1)
 _sensor.select(m["sensor"])
 _operador.select(0 if m["op"] == "above" else 1)
 _ajustar_faixa(false)
 _gatilho.value = m["gatilho"]
 _liberacao.value = m["liberacao"]
 _prioridade.value = m["prio"]
func editar(id: String, r: Dictionary) -> void:
 limpar()
 id_atual = id
 _periodica = str(r.get("kind", "threshold")) == "periodic"
 _nome.text = str(r.get("name", ""))
 _desc.text = str(r.get("description", ""))
 for i in Catalogo.ATUADORES.size():
  if Catalogo.ATUADORES[i]["entidade"] == str(r.get("refActuator", "")): _atuador.select(i)
 _atualizar_acoes()
 _acao.select(0 if str(r.get("action", "on")) in ["on", "open"] else 1)
 var cond = r.get("condition", {})
 if cond is Dictionary:
  for i in Catalogo.SENSORES.size():
   if Catalogo.SENSORES[i]["atributo"] == str(cond.get("attribute", "")): _sensor.select(i)
  _ajustar_faixa(false)
  _operador.select(1 if str(cond.get("operator", "above")) == "below" else 0)
  _gatilho.value = Catalogo.num(cond.get("trigger"))
  _liberacao.value = Catalogo.num(cond.get("release"), _gatilho.value)
 _prioridade.value = Catalogo.num(r.get("priority"), 1)
 _duracao.value = Catalogo.num(r.get("duration_seconds"))
 _ligada.button_pressed = r.get("enabled", false) == true
func _ao_salvar() -> void:
 _erro.text = ""
 if _periodica:
  _erro.text = "Regra periódica administrada apenas pelo Python."
  return
 if _nome.text.strip_edges().is_empty():
  _erro.text = "Informe um nome."
  return
 var acima := _operador.selected == 0
 if (acima and _liberacao.value > _gatilho.value) or (not acima and _liberacao.value < _gatilho.value):
  _erro.text = "A liberação precisa criar histerese na direção oposta ao gatilho."
  return
 var s: Dictionary = Catalogo.SENSORES[_sensor.selected]
 var a: Dictionary = Catalogo.ATUADORES[_atuador.selected]
 salvar.emit({"id":id_atual, "name":_nome.text.strip_edges(), "description":_desc.text.strip_edges(), "enabled":_ligada.button_pressed, "priority":int(_prioridade.value), "duration_seconds":int(_duracao.value), "refActuator":a["entidade"], "action":("open" if _acao.selected == 0 else "close") if a["chave"] == "feeder" else ("on" if _acao.selected == 0 else "off"), "condition":{"sensor":Catalogo.ESTACAO, "attribute":s["atributo"], "operator":"above" if acima else "below", "trigger":_gatilho.value, "release":_liberacao.value}})
