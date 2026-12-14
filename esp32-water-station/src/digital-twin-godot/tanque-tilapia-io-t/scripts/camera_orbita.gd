extends Camera3D
signal clique(posicao: Vector2)
var alvo := Vector3(0, 0.75, 0)
var distancia := 6.8
var azimute := deg_to_rad(36.0)
var elevacao := deg_to_rad(28.0)
var _arrastando := false
var _botao := 0
var _moveu := 0.0
func _ready() -> void:
 fov = 48.0
 _posicionar()
func _unhandled_input(ev: InputEvent) -> void:
 if ev is InputEventMouseButton:
  var b := ev as InputEventMouseButton
  if b.button_index == MOUSE_BUTTON_WHEEL_UP and b.pressed:
   distancia = maxf(2.4, distancia * 0.9)
   _posicionar()
  elif b.button_index == MOUSE_BUTTON_WHEEL_DOWN and b.pressed:
   distancia = minf(18.0, distancia * 1.1)
   _posicionar()
  elif b.button_index in [MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE]:
   if b.pressed:
    _arrastando = true
    _botao = b.button_index
    _moveu = 0.0
   else:
    if _arrastando and b.button_index == MOUSE_BUTTON_LEFT and _moveu < 5.0: clique.emit(b.position)
    _arrastando = false
 elif ev is InputEventMouseMotion and _arrastando:
  var m := ev as InputEventMouseMotion
  if m.button_mask == 0:
   _arrastando = false
   return
  _moveu += m.relative.length()
  if _botao == MOUSE_BUTTON_MIDDLE or m.shift_pressed:
   var direita := global_transform.basis.x
   var frente := Vector3(-sin(azimute), 0.0, -cos(azimute))
   alvo += (-direita * m.relative.x + frente * m.relative.y) * distancia * 0.0015
   alvo.x = clampf(alvo.x, -4.0, 4.0)
   alvo.z = clampf(alvo.z, -4.0, 4.0)
  else:
   azimute -= m.relative.x * 0.008
   elevacao = clampf(elevacao + m.relative.y * 0.006, deg_to_rad(5.0), deg_to_rad(85.0))
  _posicionar()
 elif ev is InputEventKey and ev.pressed and not ev.echo:
  match (ev as InputEventKey).keycode:
   KEY_1: vista(Vector3(0, 0.75, 0), 6.8, 36, 28)
   KEY_2: vista(Vector3(0, 0.60, 0), 5.6, 0, 82)
   KEY_3: vista(Vector3(0, 0.75, 0), 4.6, 0, 12)
func vista(novo_alvo: Vector3, nova_distancia: float, graus_a: float, graus_e: float) -> void:
 alvo = novo_alvo
 distancia = nova_distancia
 azimute = deg_to_rad(graus_a)
 elevacao = deg_to_rad(graus_e)
 _posicionar()
func _posicionar() -> void:
 var d := Vector3(cos(elevacao) * sin(azimute), sin(elevacao), cos(elevacao) * cos(azimute))
 position = alvo + d * distancia
 h_offset = distancia * 0.08
 if is_inside_tree(): look_at(alvo, Vector3.UP)
