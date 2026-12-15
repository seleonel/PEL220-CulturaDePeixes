extends Control
const Catalogo = preload("res://scripts/catalogo.gd")
const COR_TEXTO := Color(0.86, 0.9, 0.95)
const COR_SUAVE := Color(0.55, 0.62, 0.7)
const COR_GRADE := Color(1, 1, 1, 0.07)
var titulo := ""
var casas := 1
var series: Array = []
var referencias: Array = []
var t0 := 0.0
var t1 := 1.0
var y_min := NAN
var y_max := NAN
var modo_estados := false
var eixo_futuro := false
func _init() -> void:
 custom_minimum_size = Vector2(0, 145)
 mouse_filter = Control.MOUSE_FILTER_IGNORE
func _draw() -> void:
 var f := get_theme_default_font()
 draw_rect(Rect2(Vector2.ZERO, size), Color(1, 1, 1, 0.035))
 draw_string(f, Vector2(10, 17), titulo, HORIZONTAL_ALIGNMENT_LEFT, -1, 13, COR_TEXTO)
 var esquerda := 105.0 if modo_estados else 48.0
 var area := Rect2(esquerda, 26, size.x - esquerda - 10, size.y - 50)
 if area.size.x < 20 or area.size.y < 10: return
 if modo_estados: _estados(area, f)
 else: _linhas(area, f)
 _eixo_tempo(area, f)
func _x(t: float, area: Rect2) -> float:
 return area.position.x + (t - t0) / maxf(1.0, t1 - t0) * area.size.x
func _linhas(area: Rect2, f: Font) -> void:
 var lo := INF
 var hi := -INF
 for s in series:
  for p in s["pontos"]:
   if Catalogo.numero(p[1]) and float(p[0]) >= t0 and float(p[0]) <= t1:
    lo = minf(lo, float(p[1]))
    hi = maxf(hi, float(p[1]))
 if lo == INF:
  draw_string(f, area.position + Vector2(8, area.size.y * 0.5), "aguardando leituras…", HORIZONTAL_ALIGNMENT_LEFT, -1, 12, COR_SUAVE)
  return
 for r in referencias:
  lo = minf(lo, float(r["y"]))
  hi = maxf(hi, float(r["y"]))
 if not is_nan(y_min): lo = y_min
 if not is_nan(y_max): hi = y_max
 if hi - lo < 1e-5:
  hi += 0.5
  lo -= 0.5
 var y_fn := func(v: float) -> float: return area.end.y - (v - lo) / (hi - lo) * area.size.y
 for i in 3:
  var v := lo + (hi - lo) * i / 2.0
  var yy: float = y_fn.call(v)
  draw_line(Vector2(area.position.x, yy), Vector2(area.end.x, yy), COR_GRADE)
  draw_string(f, Vector2(4, yy + 4), Catalogo.fmt(v, casas), HORIZONTAL_ALIGNMENT_RIGHT, area.position.x - 8, 11, COR_SUAVE)
 for r in referencias:
  var yy: float = y_fn.call(float(r["y"]))
  draw_dashed_line(Vector2(area.position.x, yy), Vector2(area.end.x, yy), r["cor"], 1, 5)
 for s in series:
  var trecho := PackedVector2Array()
  for p in s["pontos"]:
   if not Catalogo.numero(p[1]): continue
   var t := float(p[0])
   if t < t0 or t > t1: continue
   trecho.append(Vector2(clampf(_x(t, area), area.position.x, area.end.x), clampf(y_fn.call(float(p[1])), area.position.y, area.end.y)))
  if trecho.size() >= 2: draw_polyline(trecho, s["cor"], 2.0, true)
  elif trecho.size() == 1: draw_circle(trecho[0], 2.5, s["cor"])
func _estados(area: Rect2, f: Font) -> void:
 var alto := area.size.y / maxf(1.0, float(series.size()))
 for i in series.size():
  var s: Dictionary = series[i]
  var y0 := area.position.y + i * alto
  var barra := Rect2(area.position.x, y0 + 3, area.size.x, alto - 6)
  draw_rect(barra, Color(1, 1, 1, 0.05))
  draw_string(f, Vector2(6, y0 + alto * 0.5 + 4), str(s["nome"]), HORIZONTAL_ALIGNMENT_LEFT, area.position.x - 10, 12, COR_TEXTO)
  var pontos: Array = s["pontos"]
  for k in pontos.size():
   var ta := float(pontos[k][0])
   var tb := minf(float(pontos[k + 1][0]) if k + 1 < pontos.size() else t1, ta + Config.idade_maxima)
   if tb < t0 or not Catalogo.ligado(pontos[k][1]): continue
   var xa := clampf(_x(ta, area), area.position.x, area.end.x)
   var xb := clampf(_x(tb, area), area.position.x, area.end.x)
   if xb > xa: draw_rect(Rect2(xa, barra.position.y, maxf(2, xb - xa), barra.size.y), s["cor"])
func _eixo_tempo(area: Rect2, f: Font) -> void:
 var passo := maxf(1.0, (t1 - t0) / 4.0)
 var t := t0
 while t <= t1 + 0.01:
  var px := _x(t, area)
  draw_line(Vector2(px, area.position.y), Vector2(px, area.end.y), COR_GRADE)
  var rot := "+%d min" % int(round(t)) if eixo_futuro else Catalogo.hora_local(t)
  draw_string(f, Vector2(px - 28, area.end.y + 15), rot, HORIZONTAL_ALIGNMENT_CENTER, 56, 11, COR_SUAVE)
  t += passo
