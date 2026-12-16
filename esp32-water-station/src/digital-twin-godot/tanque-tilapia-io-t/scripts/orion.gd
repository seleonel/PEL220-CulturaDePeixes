extends Node
## Nome legado do Autoload. Transporte exclusivo para Digital Twin Python.
## Erros HTTP nunca são convertidos em estados físicos ou sucesso de comandos.
signal requisicao_falhou(caminho: String, status: int, detalhe: String)
var ok := {"orion":false, "historico":false, "python":false}
var respostas := {"orion":0, "historico":0, "python":0}
var erros := 0
var ultimo_erro := ""
var _fila: Array[Dictionary] = []
var _ocupado := false
var _http: HTTPRequest
const LIMITE_FILA := 32
func _ready() -> void:
 _http = HTTPRequest.new()
 _http.timeout = 9.0
 add_child(_http)
 _http.request_completed.connect(_ao_completar)
func pedir(metodo: int, caminho: String, corpo, alvo: String = "python", callback: Callable = Callable()) -> void:
 if not caminho.begins_with("/") or caminho.begins_with("//") or caminho.contains("\\") or caminho.contains(":"):
  _falha(caminho, 0, "Caminho de API Python inválido", callback)
  return
 if _fila.size() >= LIMITE_FILA:
  _falha(caminho, 0, "Fila de API cheia", callback)
  return
 _fila.append({"metodo":metodo, "caminho":caminho, "corpo":corpo, "alvo":alvo, "cb":callback})
 _proximo()
func _proximo() -> void:
 if _ocupado or _fila.is_empty(): return
 _ocupado = true
 var item: Dictionary = _fila.pop_front()
 _http.set_meta("atual", item)
 var tem_corpo: bool = item["corpo"] != null
 var payload := JSON.stringify(item["corpo"]) if tem_corpo else ""
 var erro := _http.request(Config.digital_twin_url + item["caminho"], Config.cabecalhos(tem_corpo), item["metodo"], payload)
 if erro != OK:
  _ocupado = false
  _falha(item["caminho"], 0, "HTTPRequest: %d" % erro, item["cb"])
  _proximo.call_deferred()
func _falha(caminho: String, status: int, detalhe: String, cb: Callable) -> void:
 erros += 1
 ultimo_erro = detalhe
 ok["python"] = false
 ok["orion"] = false
 requisicao_falhou.emit(caminho, status, detalhe)
 if cb.is_valid(): cb.call(status, null)
func _ao_completar(resultado: int, codigo: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
 var item: Dictionary = _http.get_meta("atual", {})
 _ocupado = false
 var dados = null
 var texto := body.get_string_from_utf8()
 if not texto.is_empty(): dados = JSON.parse_string(texto)
 if resultado == HTTPRequest.RESULT_SUCCESS and codigo >= 200 and codigo < 300:
  ok["python"] = true
  ok["orion"] = false # Godot não verifica conectividade direta do Orion.
  respostas["python"] += 1
 else:
  _falha(str(item.get("caminho", "")), codigo, str(dados.get("error", texto)) if dados is Dictionary else "HTTP %d / rede %d" % [codigo, resultado], Callable())
 if item.get("cb", Callable()).is_valid(): item["cb"].call(codigo if resultado == HTTPRequest.RESULT_SUCCESS else 0, dados)
 _proximo.call_deferred()
