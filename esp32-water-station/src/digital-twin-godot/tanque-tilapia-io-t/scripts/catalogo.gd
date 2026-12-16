extends RefCounted
## Catálogo de entidades: sensores são atributos da WaterStation, não entidades separadas.
const TANQUE := "urn:ngsi-ld:TilapiaTank:001"
const ESTACAO := "urn:ngsi-ld:WaterStation:WS001"
const TEMP := "urn:ngsi-ld:WaterTempSensor:001"
const OXIGENIO := "urn:ngsi-ld:DissolvedOxygenSensor:001"
const SALINIDADE := "urn:ngsi-ld:SalinitySensor:001"
const PH := "urn:ngsi-ld:PhSensor:001"
const ALIMENTADOR := "urn:ngsi-ld:Feeder:F001"
const BOMBA := "urn:ngsi-ld:WaterPump:P001"
const AERADOR := "urn:ngsi-ld:Aerator:A001"
const GEMEO := "urn:ngsi-ld:DigitalTwin:001"
const SENSORES_IDS := [TEMP, OXIGENIO, SALINIDADE, PH]
const ATUADORES_IDS := [ALIMENTADOR, BOMBA, AERADOR]
const SENSORES := [
 {"rotulo":"Temperatura da água", "entidade":ESTACAO, "visual":TEMP, "atributo":"waterTemperature", "unidade":"°C", "casas":1, "min":15.0, "max":38.0, "passo":0.5},
 {"rotulo":"Oxigênio dissolvido", "entidade":ESTACAO, "visual":OXIGENIO, "atributo":"oxygenLevel", "unidade":"mg/L", "casas":2, "min":0.0, "max":14.0, "passo":0.2},
 {"rotulo":"Salinidade da água", "entidade":ESTACAO, "visual":SALINIDADE, "atributo":"salinityLevel", "unidade":"ppt", "casas":1, "min":0.0, "max":35.0, "passo":0.5},
 {"rotulo":"pH da água", "entidade":ESTACAO, "visual":PH, "atributo":"phLevel", "unidade":"", "casas":2, "min":4.0, "max":10.0, "passo":0.1}
]
const ATUADORES := [
 {"rotulo":"Alimentador", "entidade":ALIMENTADOR, "chave":"feeder", "on":"acionado", "off":"parado", "verbo_on":"Arraçoar", "verbo_off":"Parar"},
 {"rotulo":"Bomba de água", "entidade":BOMBA, "chave":"water_pump", "on":"ligada", "off":"desligada", "verbo_on":"Ligar", "verbo_off":"Desligar"},
 {"rotulo":"Aerador", "entidade":AERADOR, "chave":"aerator", "on":"ligado", "off":"desligado", "verbo_on":"Ligar", "verbo_off":"Desligar"}
]
const NOMES := {ESTACAO:"ESP32 WaterStation", TEMP:"Sonda Temperatura (DS18B20)", OXIGENIO:"Sonda Oxigênio (OD)", SALINIDADE:"Sonda Salinidade (EC)", PH:"Sonda pH", ALIMENTADOR:"Alimentador Automático", BOMBA:"Bomba de Recirculação", AERADOR:"Aerador Difusor"}
const O2_CRITICO := 3.0
const O2_IDEAL := 5.5
const TEMP_IDEAL_MIN := 26.0
const TEMP_IDEAL_MAX := 30.0
const PH_IDEAL_MIN := 6.5
const PH_IDEAL_MAX := 8.0
const SAL_MAX_IDEAL := 10.0
static func nome(id: String) -> String:
 return str(NOMES.get(id, id))
static func atuador(id: String) -> Dictionary:
 for a in ATUADORES:
  if a["entidade"] == id: return a
 return {}
static func chave_atuador(id: String) -> String:
 return str(atuador(id).get("chave", ""))
static func fmt(v: float, casas: int) -> String:
 return String.num(v, casas).replace(".", ",")
static func numero(v) -> bool:
 return (v is int or v is float) and not is_nan(float(v)) and not is_inf(float(v))
static func num(v, padrao: float = 0.0) -> float:
 return float(v) if numero(v) else padrao
static func fmt_ou(v, casas: int) -> String:
 return fmt(float(v), casas) if numero(v) else "—"
static func normalizar_estado(v) -> String:
 if v is bool: return "ON" if v else "OFF"
 if v is int and v in [0, 1]: return "ON" if v == 1 else "OFF"
 if v is float and v in [0.0, 1.0]: return "ON" if v == 1.0 else "OFF"
 if v == null: return ""
 var texto := str(v).strip_edges().to_upper()
 if texto in ["ON", "TRUE", "1", "OPEN", "OPENED", "LIGADO", "RUNNING", "ACTIVE"]: return "ON"
 if texto in ["OFF", "FALSE", "0", "CLOSE", "CLOSED", "DESLIGADO", "STOPPED", "INACTIVE"]: return "OFF"
 return ""  # UNKNOWN, PENDING e erro não equivalem a desligado.
static func ligado(v) -> bool:
 return normalizar_estado(v) == "ON"
static func iso_para_unix(texto: String) -> float:
 if texto.length() < 19: return 0.0
 var base := texto.substr(0, 19)
 var unix := float(Time.get_unix_time_from_datetime_string(base))
 var fim := 19
 if texto.length() > 19 and texto[19] == ".":
  fim = 20
  while fim < texto.length() and texto[fim] >= "0" and texto[fim] <= "9": fim += 1
  if fim > 20: unix += float("0." + texto.substr(20, fim - 20))
 if fim + 6 <= texto.length() and texto.substr(fim, 1) in ["+", "-"]:
  var hh := texto.substr(fim + 1, 2).to_int()
  var mm := texto.substr(fim + 4, 2).to_int()
  var off := hh * 3600 + mm * 60
  unix += -off if texto[ fim ] == "+" else off
 return unix
static func iso_agora() -> String:
 return Time.get_datetime_string_from_system(true) + "Z"
static func hora_local(t: float) -> String:
 var bias := float(Time.get_time_zone_from_system().get("bias", 0)) * 60.0
 var d := Time.get_datetime_dict_from_unix_time(int(t + bias))
 return "%02d:%02d" % [d["hour"], d["minute"]]
static func hora_local_seg(t: float) -> String:
 var bias := float(Time.get_time_zone_from_system().get("bias", 0)) * 60.0
 var d := Time.get_datetime_dict_from_unix_time(int(t + bias))
 return "%02d:%02d:%02d" % [d["hour"], d["minute"], d["second"]]
static func o2_saturacao(temp_c: float, sal_ppt: float = 0.0) -> float:
 var sat := 14.62 - 0.3898 * temp_c + 0.006969 * temp_c * temp_c - 0.00005897 * pow(temp_c, 3)
 return maxf(1.0, sat * (1.0 - 0.0055 * sal_ppt))
static func bem_estar(temp: float, o2: float, sal: float, ph: float) -> float:
 var ox := clampf((o2 - O2_CRITICO) / (O2_IDEAL - O2_CRITICO), 0.0, 1.0)
 var tt := clampf(1.0 - maxf(maxf(TEMP_IDEAL_MIN - temp, temp - TEMP_IDEAL_MAX), 0.0) / 8.0, 0.0, 1.0)
 var pp := clampf(1.0 - maxf(maxf(PH_IDEAL_MIN - ph, ph - PH_IDEAL_MAX), 0.0) / 2.0, 0.0, 1.0)
 var ss := clampf(1.0 - maxf(0.0, sal - SAL_MAX_IDEAL) / 20.0, 0.0, 1.0)
 return minf(minf(ox, tt), minf(pp, ss))
