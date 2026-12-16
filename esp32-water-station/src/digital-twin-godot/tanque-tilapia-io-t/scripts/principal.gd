extends Node3D
## Entrada da cena principal. Todos os dados chegam exclusivamente pelo autoload Gemeo.
const Tanque = preload("res://scripts/tanque_3d.gd")
const Interface = preload("res://scripts/interface.gd")
const CameraOrbita = preload("res://scripts/camera_orbita.gd")
var tanque
var hud
var camera
func _ready() -> void:
 tanque = Node3D.new()
 tanque.set_script(Tanque)
 tanque.name = "Tanque3D"
 add_child(tanque)
 camera = Camera3D.new()
 camera.set_script(CameraOrbita)
 camera.name = "CameraOrbita"
 camera.current = true
 add_child(camera)
 hud = Control.new()
 hud.set_script(Interface)
 hud.name = "Interface"
 add_child(hud)
 hud.dispositivo_escolhido.connect(tanque.destacar)
 camera.clique.connect(_ao_clique)
 Gemeo.contexto_atualizado.connect(tanque.atualizar)
 tanque.atualizar.call_deferred()
func _ao_clique(posicao: Vector2) -> void:
 var a = camera.project_ray_origin(posicao)
 var b = a + camera.project_ray_normal(posicao) * 100.0
 var query := PhysicsRayQueryParameters3D.create(a, b)
 var hit := get_world_3d().direct_space_state.intersect_ray(query)
 if not hit.is_empty() and hit.get("collider") is CollisionObject3D:
  var entidade := str(hit["collider"].get_meta("entidade", ""))
  if not entidade.is_empty(): hud.selecionar(entidade)
