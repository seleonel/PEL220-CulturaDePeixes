extends Node
## Apenas CRUD e apresentação. Avaliação, prioridades e comandos são do Python.
const Catalogo = preload("res://scripts/catalogo.gd")
signal definicoes_mudaram
signal estado_mudou
signal erro_api(mensagem: String)
signal operacao_concluida(tipo: String, id: String)
var definicoes := {}
var ordem: Array = []
var estado := {}
var regras_ativas_set := {}
var ultima_falha := ""
var sincronizando := false
var _status_pendente := false
func _ready() -> void:
 var timer := Timer.new()
 timer.wait_time = 7.0
 timer.autostart = true
 timer.timeout.connect(func() -> void: atualizar_estado())
 add_child(timer)
 carregar.call_deferred()
func _erro(caminho: String, codigo: int, dados) -> void:
 ultima_falha = str(dados.get("error", "HTTP %d %s" % [codigo, caminho])) if dados is Dictionary else "HTTP %d %s" % [codigo, caminho]
 erro_api.emit(ultima_falha)
 Gemeo.registrar(ultima_falha, "erro")
func _request(metodo: int, caminho: String, corpo, callback: Callable) -> void:
 Orion.pedir(metodo, caminho, corpo, "python", func(codigo: int, dados) -> void:
  if codigo >= 200 and codigo < 300:
   ultima_falha = ""
   callback.call(true, dados)
  else:
   _erro(caminho, codigo, dados)
   callback.call(false, {})
 )
func carregar() -> void:
 if sincronizando: return
 sincronizando = true
 _request(HTTPClient.METHOD_GET, "/rules", null, func(ok: bool, dados) -> void:
  sincronizando = false
  if not ok or not dados is Dictionary: return
  var novas := {}
  var ids: Array = []
  for item in dados.get("rules", []):
   if item is Dictionary:
    var id := str(item.get("id", ""))
    if not id.is_empty():
     novas[id] = item
     ids.append(id)
  definicoes = novas
  ordem = ids
  _ordenar()
  definicoes_mudaram.emit()
  atualizar_estado()
 )
func atualizar_estado() -> void:
 if _status_pendente: return
 _status_pendente = true
 _request(HTTPClient.METHOD_GET, "/rules/status", null, func(ok: bool, dados) -> void:
  _status_pendente = false
  if not ok or not dados is Dictionary: return
  estado.clear()
  regras_ativas_set.clear()
  for item in dados.get("rules", []):
   if item is Dictionary:
    var id := str(item.get("id", ""))
    var ativa: bool = item.get("active", false) == true
    regras_ativas_set[id] = ativa
    var situacao := "Aguardando condição"
    if item.get("enabled", false) != true: situacao = "Desabilitada"
    elif item.get("winning", false) == true: situacao = "Prioritária: comando solicitado"
    elif item.get("ready", false) == true: situacao = "Ativa (prioridade/override podem bloquear comando)"
    elif ativa: situacao = "Aguardando duração mínima"
    estado[id] = {"ativa":ativa, "situacao":situacao}
  estado_mudou.emit()
 )
func _ordenar() -> void:
 ordem.sort_custom(func(a: String, b: String) -> bool:
  var pa := int(Catalogo.num(definicoes.get(a, {}).get("priority"), 1))
  var pb := int(Catalogo.num(definicoes.get(b, {}).get("priority"), 1))
  return pa > pb if pa != pb else a < b
 )
func ligada(r: Dictionary) -> bool:
 return r.get("enabled", false) == true
func habilitada(r: Dictionary) -> bool:
 return ligada(r) and problema(r).is_empty()
func nome(id: String) -> String:
 return str(definicoes.get(id, {}).get("name", id))
func quantas_ativas() -> int:
 var n := 0
 for id in regras_ativas_set:
  if regras_ativas_set[id]: n += 1
 return n
func tem_condicao(cond) -> bool:
 return cond is Dictionary and str(cond.get("attribute", "")) != "" and cond.has("trigger")
func problema(r: Dictionary) -> String:
 if str(r.get("name", "")).strip_edges().is_empty(): return "sem nome"
 if str(r.get("refActuator", "")).is_empty(): return "sem atuador"
 if str(r.get("kind", "threshold")) == "periodic": return ""
 var cond = r.get("condition")
 if not tem_condicao(cond): return "sem condição de sensor"
 var op := str(cond.get("operator", ""))
 if op not in ["above", "below"]: return "operador inválido"
 var trig := Catalogo.num(cond.get("trigger"))
 var rel := Catalogo.num(cond.get("release"), trig)
 if op == "above" and rel > trig: return "liberação acima do gatilho"
 if op == "below" and rel < trig: return "liberação abaixo do gatilho"
 return ""
func descrever(r: Dictionary) -> String:
 if str(r.get("kind", "threshold")) == "periodic": return "Alimentar a cada %s segundos" % str(r.get("period_seconds", 86400))
 var cond = r.get("condition", {})
 if not tem_condicao(cond): return str(r.get("name", "Regra"))
 var a := Catalogo.nome(str(r.get("refActuator", "")))
 var op := "acima de" if str(cond.get("operator")) == "above" else "abaixo de"
 return "Se %s %s %s (libera em %s) → %s: %s" % [str(cond.get("attribute", "")), op, str(cond.get("trigger", "")), str(cond.get("release", "")), a, str(r.get("action", "on"))]
func salvar(definicao: Dictionary) -> void:
 var id := str(definicao.get("id", ""))
 var corpo := definicao.duplicate(true)
 corpo["kind"] = "threshold"
 corpo["priority"] = int(corpo.get("priority", 1))
 corpo["duration_seconds"] = int(corpo.get("duration_seconds", 0))
 if id.is_empty(): corpo.erase("id")
 var caminho := "/rules" if id.is_empty() else "/rules/" + id.uri_encode()
 _request(HTTPClient.METHOD_POST if id.is_empty() else HTTPClient.METHOD_PUT, caminho, corpo, func(ok: bool, dados) -> void:
  if ok:
   operacao_concluida.emit("salvar", str(dados.get("id", id)) if dados is Dictionary else id)
   carregar()
 )
func alternar(id: String, habilitada_nova: bool) -> void:
 _request(HTTPClient.METHOD_PATCH, "/rules/" + id.uri_encode() + "/enabled", {"enabled":habilitada_nova}, func(ok: bool, _dados) -> void:
  if ok:
   operacao_concluida.emit("alternar", id)
   carregar()
 )
func excluir(id: String) -> void:
 _request(HTTPClient.METHOD_DELETE, "/rules/" + id.uri_encode(), null, func(ok: bool, _dados) -> void:
  if ok:
   operacao_concluida.emit("excluir", id)
   carregar()
 )
func avaliar() -> void:
 # Somente consulta. Godot nunca executa regras nem comandos automáticos.
 atualizar_estado()
