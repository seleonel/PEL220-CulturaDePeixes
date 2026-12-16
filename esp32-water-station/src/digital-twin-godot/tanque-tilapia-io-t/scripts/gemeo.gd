extends Node
## Estado read-only da plataforma Python. Sem conexão direta com Orion nem decisão local.
const Catalogo = preload("res://scripts/catalogo.gd")
signal contexto_atualizado
signal evento(texto: String, tipo: String)
var entidades := {}
var series := {}
var manual := {}
var confirmacoes := {}
var _status_por_atuador := {}
var _consultando_eventos := false
var _eventos_remotos_vistos := {}
var eventos: Array = []
var janela_minutos := 30.0
var automatico := true
var _lendo := false
var _ultimo_ts := {}
var _status_pendente := false
var _contexto_recebido := false
var _status_timer: Timer
var _ultimo_evento_offline := 0.0
func _ready() -> void:
 janela_minutos = Config.janela_minutos
 var timer := Timer.new()
 timer.wait_time = maxf(1.0, Config.intervalo_contexto)
 timer.autostart = true
 timer.timeout.connect(ler_contexto)
 add_child(timer)
 _status_timer = Timer.new()
 _status_timer.wait_time = 10.0
 _status_timer.autostart = true
 _status_timer.timeout.connect(consultar_status)
 _status_timer.timeout.connect(consultar_eventos)
 add_child(_status_timer)
 ler_contexto.call_deferred()
 consultar_status.call_deferred()
 consultar_eventos.call_deferred()
func agora() -> float:
 return Time.get_unix_time_from_system()
func ler_contexto() -> void:
 if _lendo: return
 _lendo = true
 Orion.pedir(HTTPClient.METHOD_GET, "/context", null, "python", _ao_contexto)
func _extrair_valor(atributo):
 return atributo.get("value") if atributo is Dictionary and atributo.has("value") else atributo
func _ao_contexto(codigo: int, dados) -> void:
 _lendo = false
 if codigo != 200 or not dados is Dictionary:
  if agora() - _ultimo_evento_offline > 60.0:
   registrar("Aguardando dados do Digital Twin Python; controles disponíveis somente com API online", "erro")
   _ultimo_evento_offline = agora()
  contexto_atualizado.emit()
  return
 var entity = dados.get("station", dados.get("entity", {}))
 if entity is Dictionary and not entity.is_empty():
  _registrar_entidade(Catalogo.ESTACAO, entity)
  for sensor in Catalogo.SENSORES:
   var virtual: Dictionary = entity.duplicate(true)
   virtual["_virtual"] = true
   _registrar_entidade(str(sensor["visual"]), virtual)
 # Cada /context é um snapshot: ausência de um atuador invalida o valor antigo.
 # O /status controla apenas override, NUNCA o estado observado.
 var vistos := {}
 var acts = dados.get("actuators", {})

 if acts is Dictionary:
  for id in Catalogo.ATUADORES_IDS:
   var chave := Catalogo.chave_atuador(id)
   var item = acts.get(chave, acts.get(id, {}))
   if item is Dictionary and not item.is_empty():
    _registrar_entidade(id, item, true)
    vistos[id] = true
    
 elif acts is Array:
  for item in acts:
   if item is Dictionary:
    var id := str(item.get("id", ""))
    if id in Catalogo.ATUADORES_IDS:
     _registrar_entidade(id, item, true)
     vistos[id] = true
 for id in Catalogo.ATUADORES_IDS:
  if not vistos.has(id):
   entidades.erase(id)
   anotar(id + "|state", agora(), null) # Rompe o traço verde do gráfico, não é OFF.
 _contexto_recebido = true
 contexto_atualizado.emit()
func _registrar_entidade(id: String, incoming: Dictionary, atuador: bool = false) -> void:
 var e: Dictionary = {"id":id}
 for key in incoming:
  e[key] = _extrair_valor(incoming[key])
 var t := Catalogo.iso_para_unix(str(e.get("TimeInstant", "")))
 if Catalogo.numero(e.get("_ts")): t = float(e["_ts"])
 if Catalogo.numero(e.get("timestamp")): t = float(e["timestamp"])
 # Atuação: o backend pode devolver 'state' sem timestamp NGSI.
 # A hora de RECEBIMENTO indica apenas quando a API foi lida, não quando o ESP32 atuou.
 e["_timestamp_origem"] = t > 0.0
 if atuador:
  if not e.has("state"): e["state"] = null
  e["_estado_normalizado"] = Catalogo.normalizar_estado(e["state"])
  if t <= 0.0: t = agora()
 elif t <= 0.0:
  t = 0.0  # Sensores sem timestamp NÃO são assumidos atuais.
 e["_ts"] = t
 entidades[id] = e
 _anotar_entidade(id, e)
func _anotar_entidade(id: String, e: Dictionary) -> void:
 var t := float(e["_ts"])
 # Dados sem novo TimeInstant não podem criar novos pontos de histórico.
 if t <= float(_ultimo_ts.get(id, 0.0)): return
 if id in Catalogo.ATUADORES_IDS and not e.get("_timestamp_origem", false):
  anotar(id + "|state", t, null) # Não atribuir um instante físico ao estado sem timestamp.
  return
 _ultimo_ts[id] = t
 for key in ["waterTemperature", "oxygenLevel", "salinityLevel", "phLevel", "state"]:
  if e.has(key):
   var v = e[key]
   if key == "state":
    v = e.get("_estado_normalizado", "")
    if v == "": v = null # Estado indefinido quebra o traço, não indica OFF.
   anotar(id + "|" + key, t, v)
func anotar(chave: String, t: float, v) -> void:
 if not series.has(chave): series[chave] = []
 var lista: Array = series[chave]
 if not lista.is_empty() and float(lista[-1][0]) >= t: return
 lista.append([t, v])
 var limite := agora() - janela_minutos * 60.0 - 60.0
 while lista.size() > 2 and float(lista[0][0]) < limite: lista.pop_front()
func valor(id: String, atributo: String):
 var e = entidades.get(id, {})
 return e.get(atributo) if e is Dictionary else null
func idade(id: String) -> float:
 var e = entidades.get(id, {})
 if not e is Dictionary or float(e.get("_ts", 0.0)) <= 0.0: return INF
 return maxf(0.0, agora() - float(e["_ts"]))
func fresco(id: String) -> bool:
 return idade(id) <= Config.idade_maxima
func valor_fresco(id: String, atributo: String):
 if not fresco(id): return null
 var v = valor(id, atributo)
 return float(v) if Catalogo.numero(v) else null
func estado_atuador(id: String) -> String:
 var e = entidades.get(id, {})
 return str(e.get("_estado_normalizado", "")) if e is Dictionary else ""
func estado_conhecido(id: String) -> String:
 return estado_atuador(id) if fresco(id) else ""
func tem_timestamp(id: String) -> bool:
 return entidades.get(id, {}).get("_timestamp_origem", false) == true
func confirmacao_comando(id: String) -> String:
 var item = confirmacoes.get(id, {})
 return str(item.get("texto", "")) if item is Dictionary else ""
func comando_manual(id: String, cmd: String) -> void:
 var chave := Catalogo.chave_atuador(id)
 if chave.is_empty() or cmd not in ["on", "off"]:
  registrar("Atuador ou comando manual inválido", "erro")
  return
 var comando := cmd
 if chave == "feeder": comando = "open" if cmd == "on" else "close"
 if Config.control_token.is_empty():
  registrar("Configure DIGITAL_TWIN_TOKEN para controle manual", "erro")
  return
 var corpo := {"actuator":chave, "command":comando, "durationSeconds":Config.manual_segundos, "requestId":"godot-" + str(Time.get_ticks_usec())}
 Orion.pedir(HTTPClient.METHOD_POST, "/manual", corpo, "python", func(codigo: int, dados) -> void:
  if codigo == 200 and dados is Dictionary and str(dados.get("outcome", "")) == "accepted_by_orion":
   # HTTP 200 + accepted_by_orion confirma recebimento no Orion, não execução física.
   confirmacoes[id] = {"texto":"%s aceito pelo Orion" % comando, "t":agora(), "outcome":str(dados.get("outcome", ""))}
   registrar("%s: %s solicitado ao Python; aceite Orion não confirma execução física" % [Catalogo.nome(id), comando], "comando")
   consultar_status()
  else:
   confirmacoes[id] = {"texto":"falha ao enviar %s" % comando, "t":agora(), "outcome":"error"}
   registrar("Comando manual não confirmado: %s" % str(dados), "erro")
   consultar_status()
 )
func voltar_automatico(id: String) -> void:
 var chave := Catalogo.chave_atuador(id)
 if chave.is_empty(): return
 Orion.pedir(HTTPClient.METHOD_POST, "/auto", {"actuator":chave}, "python", func(codigo: int, _dados) -> void:
  if codigo == 200:
   manual.erase(id)
   confirmacoes.erase(id)
   registrar("%s: retorno ao automático agendado pelo Python" % Catalogo.nome(id), "info")
   consultar_status()
  else: registrar("Falha ao retornar ao automático: %s" % Catalogo.nome(id), "erro")
 )
func consultar_status() -> void:
 if _status_pendente: return
 _status_pendente = true
 Orion.pedir(HTTPClient.METHOD_GET, "/status", null, "python", func(codigo: int, dados) -> void:
  _status_pendente = false
  if codigo != 200 or not dados is Dictionary: return
  var status = dados.get("actuators", {})
  if status is Dictionary:
   for id in Catalogo.ATUADORES_IDS:
    var st = status.get(Catalogo.chave_atuador(id), {})
    if st is Dictionary:
     manual[id] = str(st.get("mode", "auto")) == "manual"
     _status_por_atuador[id] = st
     # Outcome do backend descreve o último PATCH, nunca substitui state de /context.
     if manual[id] and st.has("outcome"):
      var outcome := str(st.get("outcome", ""))
      if not outcome.is_empty() and not confirmacoes.has(id):
       confirmacoes[id] = {"texto": "comando de override: " + outcome, "t":agora(), "outcome":outcome}
  contexto_atualizado.emit()
 )
func consultar_eventos() -> void:
 if _consultando_eventos: return
 _consultando_eventos = true
 Orion.pedir(HTTPClient.METHOD_GET, "/events", null, "python", func(codigo: int, dados) -> void:
  _consultando_eventos = false
  if codigo != 200 or not dados is Dictionary: return
  var lista = dados.get("events", [])
  if not lista is Array: return
  # /events vem do mais recente para o mais antigo: apresente cronologicamente.
  for i in range(lista.size() - 1, -1, -1):
   var evento_api = lista[i]
   if not evento_api is Dictionary: continue
   var chave := str(evento_api.get("_id", ""))
   if chave.is_empty() or _eventos_remotos_vistos.has(chave): continue
   _eventos_remotos_vistos[chave] = true
   if _eventos_remotos_vistos.size() > 500: _eventos_remotos_vistos.clear()
   var nome := str(evento_api.get("actuator", "sistema"))
   var comando := str(evento_api.get("command", ""))
   var resultado := str(evento_api.get("outcome", ""))
   registrar("Twin: %s %s | %s (não confirma execução física)" % [nome, comando, resultado], "erro" if resultado == "error" else "info")
 )
func registrar(texto: String, tipo: String) -> void:
 eventos.append({"t":agora(), "texto":texto, "tipo":tipo})
 if eventos.size() > 250: eventos.pop_front()
 evento.emit(texto, tipo)
