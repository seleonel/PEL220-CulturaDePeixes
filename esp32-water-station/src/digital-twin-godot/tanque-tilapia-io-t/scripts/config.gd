extends Node
## URL e credencial para a API Python, nunca para Orion/IoT Agent/ESP32.
var digital_twin_url := "http://127.0.0.1:8010"
var control_token := "cefdbb4feb0a3d003089298d75a0cae99704c5306afa8e1a149e64cd27fd26f325e81884d5906f3eacf646ed62352577bd7dc9ddbc053c2ae20c0634c62e077b" # Configure via DIGITAL_TWIN_TOKEN (não publicar credenciais no projeto)
var intervalo_contexto := 3.0
var janela_minutos := 30.0
var idade_maxima := 90.0
var manual_segundos := 300
var modo_demonstracao := false
var tanque_id := "urn:ngsi-ld:TilapiaTank:001"
func _ready() -> void:
 _ler_json("res://config.json")
 var env_url := OS.get_environment("DIGITAL_TWIN_URL")
 if not env_url.is_empty(): digital_twin_url = env_url
 var env_token := OS.get_environment("DIGITAL_TWIN_TOKEN")
 if not env_token.is_empty(): control_token = env_token
 for arg in OS.get_cmdline_user_args():
  if arg.begins_with("--digital_twin_url="):
   digital_twin_url = arg.substr("--digital_twin_url=".length())
 digital_twin_url = digital_twin_url.trim_suffix("/")
func _ler_json(caminho: String) -> void:
 if not FileAccess.file_exists(caminho): return
 var data = JSON.parse_string(FileAccess.get_file_as_string(caminho))
 if not data is Dictionary: return
 for key in ["digital_twin_url", "intervalo_contexto", "janela_minutos", "idade_maxima", "manual_segundos", "modo_demonstracao", "tanque_id"]:
  if data.has(key): set(key, data[key])
func cabecalhos(com_corpo: bool = false) -> PackedStringArray:
 var headers := PackedStringArray(["Accept: application/json", "X-Control-Token: " + control_token])
 if com_corpo: headers.append("Content-Type: application/json")
 return headers
