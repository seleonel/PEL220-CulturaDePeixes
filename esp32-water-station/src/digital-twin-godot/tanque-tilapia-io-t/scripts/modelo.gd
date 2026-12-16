extends Node
## Simulação preditiva local SOMENTE leitura; não altera qualquer atuador.
const Catalogo = preload("res://scripts/catalogo.gd")
signal sincronizado
const VOLUME_M3 := 50.0
const KLA_AERADOR := 2.4
const KLA_NAT := 0.25
const RESP_PEIXES := 0.95
const RESP_ALIM := 0.55
const TAXA_TROCA_BOMBA := 0.45
const TEMP_REPOSICAO := 24.5
const PH_REPOSICAO := 7.3
const PASSO := 10.0
var pronto := false
var x := PackedFloat64Array([28.0, 6.0, 1.0, 7.2])
var u := PackedFloat64Array([0.0, 0.0, 0.0])
var previsto_o2 := 6.0
var medido_o2 := 6.0
var residuo_o2 := 0.0
var alertas := {}
var _ultimo_t := 0.0
func _ready() -> void:
 Gemeo.contexto_atualizado.connect(_ao_contexto)
func _derivadas(e: PackedFloat64Array, a: PackedFloat64Array) -> PackedFloat64Array:
 var temp := e[0]
 var o2 := e[1]
 var sal := e[2]
 var ph := e[3]
 var alim := a[0]
 var bomba := a[1]
 var aer := a[2]
 var d_temp := (0.012 - TAXA_TROCA_BOMBA * bomba * (temp - TEMP_REPOSICAO)) / 3600.0
 var sat := Catalogo.o2_saturacao(temp, sal)
 var kla := KLA_NAT + KLA_AERADOR * aer
 var consumo := RESP_PEIXES * pow(1.06, temp - 26.0) + RESP_ALIM * alim
 var d_o2 := (kla * (sat - o2) - consumo) / 3600.0
 var d_sal := -TAXA_TROCA_BOMBA * bomba * (sal - 0.5) / 3600.0
 var d_ph := (-0.06 - 0.03 * alim + 0.08 * aer + TAXA_TROCA_BOMBA * bomba * (PH_REPOSICAO - ph)) / 3600.0
 return PackedFloat64Array([d_temp, d_o2, d_sal, d_ph])
func _soma(a: PackedFloat64Array, b: PackedFloat64Array, k: float) -> PackedFloat64Array:
 var r := a.duplicate()
 for i in 4: r[i] += k * b[i]
 return r
func avancar(e: PackedFloat64Array, a: PackedFloat64Array, minutos: float) -> PackedFloat64Array:
 var resta := minutos * 60.0
 var s := e.duplicate()
 while resta > 1e-5:
  var h := minf(PASSO, resta)
  var k1 := _derivadas(s, a)
  var k2 := _derivadas(_soma(s, k1, h * 0.5), a)
  var k3 := _derivadas(_soma(s, k2, h * 0.5), a)
  var k4 := _derivadas(_soma(s, k3, h), a)
  for i in 4: s[i] += h / 6.0 * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i])
  s[0] = clampf(s[0], 10.0, 42.0)
  s[1] = clampf(s[1], 0.0, 16.0)
  s[2] = clampf(s[2], 0.0, 40.0)
  s[3] = clampf(s[3], 4.0, 10.0)
  resta -= h
 return s
func _ao_contexto() -> void:
 var zt = Gemeo.valor_fresco(Catalogo.TEMP, "waterTemperature")
 var zo2 = Gemeo.valor_fresco(Catalogo.OXIGENIO, "oxygenLevel")
 var zsal = Gemeo.valor_fresco(Catalogo.SALINIDADE, "salinityLevel")
 var zph = Gemeo.valor_fresco(Catalogo.PH, "phLevel")
 if zt == null or zo2 == null or zsal == null or zph == null:
  pronto = false
  return
 for id in Catalogo.ATUADORES_IDS:
  if Gemeo.estado_conhecido(id).is_empty():
   # Desconhecido não deve ser convertido em atuador OFF no modelo.
   pronto = false
   return
 var agora_s := Gemeo.agora()
 var novo := PackedFloat64Array([
  1.0 if Gemeo.estado_conhecido(Catalogo.ALIMENTADOR) == "ON" else 0.0,
  1.0 if Gemeo.estado_conhecido(Catalogo.BOMBA) == "ON" else 0.0,
  1.0 if Gemeo.estado_conhecido(Catalogo.AERADOR) == "ON" else 0.0
 ])
 if not pronto or agora_s - _ultimo_t <= 0.0 or agora_s - _ultimo_t > 60.0:
  x = PackedFloat64Array([zt, zo2, zsal, zph])
  u = novo
  previsto_o2 = zo2
  medido_o2 = zo2
  residuo_o2 = 0.0
  pronto = true
 else:
  x = avancar(x, u, (agora_s - _ultimo_t) / 60.0)
  previsto_o2 = x[1]
  medido_o2 = zo2
  residuo_o2 = zo2 - previsto_o2
  Gemeo.anotar("modelo|oxygenLevel", agora_s, snappedf(previsto_o2, 0.01))
  if novo[2] > 0.5 and residuo_o2 < -0.6: alertas[Catalogo.AERADOR] = "Oxigênio menor que o estimado com aerador ligado"
  else: alertas.erase(Catalogo.AERADOR)
  x[0] += 0.5 * (zt - x[0])
  x[1] += 0.5 * residuo_o2
  x[2] += 0.5 * (zsal - x[2])
  x[3] += 0.5 * (zph - x[3])
  u = novo
 _ultimo_t = agora_s
 sincronizado.emit()
func prever(minutos: float, cenario: Dictionary = {}) -> Array:
 if not pronto: return []
 var a := u.duplicate()
 for i in 3:
  var chave: String = ["alimentador", "bomba", "aerador"][i]
  if cenario.has(chave): a[i] = 1.0 if cenario[chave] else 0.0
 var s := x.duplicate()
 var t := 0.0
 var saida := [[0.0, s[0], s[1], s[2], s[3]]]
 while t < minutos - 0.01:
  var dt := minf(2.0, minutos - t)
  s = avancar(s, a, dt)
  t += dt
  saida.append([t, s[0], s[1], s[2], s[3]])
 return saida
