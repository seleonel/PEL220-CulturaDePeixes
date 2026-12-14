extends Node3D
const Interface = preload("res://scripts/interface.gd")
const Tanque3D = preload("res://scripts/tanque_3d.gd")
const CameraOrbita = preload("res://scripts/camera_orbita.gd")
var tanque
var camera
var ui
func _ready() -> void:
 tanque = Tanque3D.new()
 add_child(tanque)
 camera = CameraOrbita.new()
 add_child(camera)
 camera.make_current()
 camera.clique.connect(_ao_clicar)
 var camada := CanvasLayer.new()
 add_child(camada)
 ui = Interface.new()
 camada.add_child(ui)
 ui.dispositivo_escolhido.connect(tanque.destacar)
 Gemeo.contexto_atualizado.connect(tanque.atualizar)
 get_window().title = "Gêmeo Digital · Tanque de Tilápia · Python Digital Twin"
func _ao_clicar(pos: Vector2) -> void:
 var de = camera.project_ray_origin(pos)
 var ate = de + camera.project_ray_normal(pos) * 150.0
 var hit := get_world_3d().direct_space_state.intersect_ray(PhysicsRayQueryParameters3D.create(de, ate))
 if hit.is_empty():
  ui.selecionar("")
  return
 var corpo = hit["collider"]
 if corpo != null and corpo.has_meta("entidade"): ui.selecionar(str(corpo.get_meta("entidade")))
