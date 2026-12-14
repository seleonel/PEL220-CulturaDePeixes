extends Node3D

# --- SENSORES ---
@export var temperatura_c: float = 28.0
@export var oxigenio_mg_l: float = 6.2
@export var salinidade_ppt: float = 1.0
@export var ph_agua: float = 7.2

# --- ATUADORES ---
@export var alimentador_ativo: bool = false
@export var bomba_agua_ativa: bool = false
@export var aerador_ativo: bool = false

# --- SIMULAÇÃO OU ORION ---
@export var usar_orion: bool = false
@export var orion_url: String = "http://localhost:1026/v2/entities/urn:ngsi-ld:TilapiaTank:001/attrs"
@export var fiware_service: String = "openiot"
@export var fiware_service_path: String = "/"

var _tempo: float = 0.0
var _timer_racao: float = 0.0
var _timer_orion: float = 0.0
var _timer_log: float = 0.0

var _agua_mat: StandardMaterial3D
var _alimentador_mat: StandardMaterial3D
var _bomba_mat: StandardMaterial3D
var _aerador_mat: StandardMaterial3D
var _jato_bomba: CSGCylinder3D

var _peixes: Array = []
var _bolhas: Array = []
var _racoes: Array = []
var _http: HTTPRequest

# Dimensões internas úteis do tanque (em metros na cena)
const TANQUE_X := 4.0
const TANQUE_Y := 2.0
const TANQUE_Z := 2.6

func _ready() -> void:
	_configurar_camera_e_luz()
	_construir_cenario_3d()
	_criar_peixes_3d(8)

	_http = get_node_or_null("HTTPRequest")
	if _http != null:
		_http.request_completed.connect(_on_orion_response)

func _configurar_camera_e_luz() -> void:
	var cam := get_node_or_null("Camera3D") as Camera3D
	if cam == null:
		cam = Camera3D.new()
		cam.name = "Camera3D"
		add_child(cam)
	cam.position = Vector3(0.0, 3.4, 7.2)
	cam.look_at(Vector3(0.0, 0.9, 0.0), Vector3.UP)

	var luz := get_node_or_null("DirectionalLight3D") as DirectionalLight3D
	if luz == null:
		luz = DirectionalLight3D.new()
		luz.name = "DirectionalLight3D"
		add_child(luz)
	luz.rotation_degrees = Vector3(-42.0, 32.0, 0.0)

func _construir_cenario_3d() -> void:
	# Piso / bancada
	var chao := CSGBox3D.new()
	chao.size = Vector3(12.0, 0.2, 10.0)
	chao.position = Vector3(0.0, -0.1, 0.0)
	var mat_chao := StandardMaterial3D.new()
	mat_chao.albedo_color = Color(0.16, 0.19, 0.24)
	chao.material = mat_chao
	add_child(chao)

	# Fundo do tanque
	var fundo := CSGBox3D.new()
	fundo.size = Vector3(TANQUE_X + 0.2, 0.15, TANQUE_Z + 0.2)
	fundo.position = Vector3(0.0, 0.075, 0.0)
	var mat_borda := StandardMaterial3D.new()
	mat_borda.albedo_color = Color(0.75, 0.80, 0.85)
	fundo.material = mat_borda
	add_child(fundo)

	# Paredes laterais finas e semitransparentes para enxergar dentro
	var parede_esq := CSGBox3D.new()
	parede_esq.size = Vector3(0.1, TANQUE_Y, TANQUE_Z + 0.1)
	parede_esq.position = Vector3(-TANQUE_X * 0.5, TANQUE_Y * 0.5 + 0.1, 0.0)
	parede_esq.material = mat_borda
	add_child(parede_esq)

	var parede_dir := CSGBox3D.new()
	parede_dir.size = Vector3(0.1, TANQUE_Y, TANQUE_Z + 0.1)
	parede_dir.position = Vector3(TANQUE_X * 0.5, TANQUE_Y * 0.5 + 0.1, 0.0)
	parede_dir.material = mat_borda
	add_child(parede_dir)

	var parede_tras := CSGBox3D.new()
	parede_tras.size = Vector3(TANQUE_X, TANQUE_Y, 0.1)
	parede_tras.position = Vector3(0.0, TANQUE_Y * 0.5 + 0.1, -TANQUE_Z * 0.5)
	parede_tras.material = mat_borda
	add_child(parede_tras)

	# Água interna
	var agua := CSGBox3D.new()
	agua.size = Vector3(TANQUE_X - 0.12, TANQUE_Y - 0.35, TANQUE_Z - 0.12)
	agua.position = Vector3(0.0, (TANQUE_Y - 0.35) * 0.5 + 0.15, 0.0)
	_agua_mat = StandardMaterial3D.new()
	_agua_mat.albedo_color = Color(0.2, 0.65, 0.88, 0.42)
	_agua_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	agua.material = _agua_mat
	add_child(agua)

	# Atuador 1: Alimentador (em cima, à direita)
	var alim := CSGBox3D.new()
	alim.size = Vector3(0.65, 0.45, 0.65)
	alim.position = Vector3(1.4, TANQUE_Y + 0.45, 0.0)
	_alimentador_mat = StandardMaterial3D.new()
	_alimentador_mat.albedo_color = Color(0.45, 0.48, 0.52)
	alim.material = _alimentador_mat
	add_child(alim)

	# Atuador 2: Bomba de água (lateral esquerda)
	var bomba := CSGCylinder3D.new()
	bomba.radius = 0.28
	bomba.height = 0.55
	bomba.rotation_degrees = Vector3(0.0, 0.0, 90.0)
	bomba.position = Vector3(-TANQUE_X * 0.5 - 0.35, 1.55, 0.0)
	_bomba_mat = StandardMaterial3D.new()
	_bomba_mat.albedo_color = Color(0.45, 0.48, 0.52)
	bomba.material = _bomba_mat
	add_child(bomba)

	# Jato da bomba entrando na água
	_jato_bomba = CSGCylinder3D.new()
	_jato_bomba.radius = 0.07
	_jato_bomba.height = 0.8
	_jato_bomba.rotation_degrees = Vector3(0.0, 0.0, 90.0)
	_jato_bomba.position = Vector3(-1.55, 1.55, 0.0)
	var mat_jato := StandardMaterial3D.new()
	mat_jato.albedo_color = Color(0.5, 0.88, 1.0, 0.75)
	mat_jato.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_jato_bomba.material = mat_jato
	_jato_bomba.visible = false
	add_child(_jato_bomba)

	# Atuador 3: Aerador (difusor no fundo)
	var aer := CSGBox3D.new()
	aer.size = Vector3(0.9, 0.16, 0.45)
	aer.position = Vector3(-0.7, 0.23, 0.0)
	_aerador_mat = StandardMaterial3D.new()
	_aerador_mat.albedo_color = Color(0.45, 0.48, 0.52)
	aer.material = _aerador_mat
	add_child(aer)

func _criar_peixes_3d(quantidade: int) -> void:
	var mat_peixe := StandardMaterial3D.new()
	mat_peixe.albedo_color = Color(0.45, 0.49, 0.54)

	for i in range(quantidade):
		var raiz := Node3D.new()
		var corpo := CSGSphere3D.new()
		corpo.radius = 0.14
		corpo.scale = Vector3(1.6, 0.75, 0.55)
		corpo.material = mat_peixe
		raiz.add_child(corpo)

		var cauda := CSGBox3D.new()
		cauda.size = Vector3(0.12, 0.16, 0.04)
		cauda.position = Vector3(-0.24, 0.0, 0.0)
		cauda.material = mat_peixe
		raiz.add_child(cauda)

		raiz.position = Vector3(
			randf_range(-1.4, 1.4),
			randf_range(0.5, 1.5),
			randf_range(-0.8, 0.8)
		)
		add_child(raiz)

		var vx := randf_range(-1.2, 1.2)
		if abs(vx) < 0.35:
			vx = 0.75
		_peixes.append({
			"node": raiz,
			"cauda": cauda,
			"vel": Vector3(vx, randf_range(-0.25, 0.25), randf_range(-0.7, 0.7)),
			"fase": randf_range(0.0, TAU)
		})

func _process(delta: float) -> void:
	_tempo += delta

	if not usar_orion:
		_simular_dinamica(delta)
	else:
		_timer_orion += delta
		if _timer_orion >= 2.0:
			_timer_orion = 0.0
			_buscar_dados_orion()

	_atualizar_visuais_atuadores()
	_atualizar_peixes(delta)
	_atualizar_bolhas_e_racao(delta)

	_timer_log += delta
	if _timer_log >= 2.0:
		_timer_log = 0.0
		print("T=%.1fC | O2=%.2f mg/L | Sal=%.1f ppt | pH=%.2f | Alim=%s | Bomba=%s | Aer=%s" % [
			temperatura_c, oxigenio_mg_l, salinidade_ppt, ph_agua,
			alimentador_ativo, bomba_agua_ativa, aerador_ativo
		])

func _simular_dinamica(delta: float) -> void:
	oxigenio_mg_l -= 0.08 * delta
	temperatura_c += 0.04 * delta
	ph_agua -= 0.015 * delta

	aerador_ativo = oxigenio_mg_l < 5.0
	bomba_agua_ativa = temperatura_c > 30.5 or ph_agua < 6.4

	_timer_racao += delta
	alimentador_ativo = fmod(_timer_racao, 8.0) < 1.5

	if aerador_ativo:
		oxigenio_mg_l += 0.35 * delta
	if bomba_agua_ativa:
		temperatura_c -= 0.25 * delta
		ph_agua += 0.08 * delta
		salinidade_ppt = max(0.0, salinidade_ppt - 0.02 * delta)

	temperatura_c = clamp(temperatura_c, 15.0, 38.0)
	oxigenio_mg_l = clamp(oxigenio_mg_l, 0.5, 14.0)
	salinidade_ppt = clamp(salinidade_ppt, 0.0, 35.0)
	ph_agua = clamp(ph_agua, 4.0, 10.0)

func _atualizar_visuais_atuadores() -> void:
	var ratio_o2 = clamp(oxigenio_mg_l / 7.0, 0.0, 1.0)
	var cor_agua := Color(0.14, 0.42, 0.62).lerp(Color(0.22, 0.68, 0.88), ratio_o2)
	cor_agua.a = 0.42
	_agua_mat.albedo_color = cor_agua

	_alimentador_mat.albedo_color = Color(0.2, 0.85, 0.4) if alimentador_ativo else Color(0.45, 0.48, 0.52)
	_bomba_mat.albedo_color = Color(0.2, 0.75, 1.0) if bomba_agua_ativa else Color(0.45, 0.48, 0.52)
	_aerador_mat.albedo_color = Color(0.3, 0.95, 0.85) if aerador_ativo else Color(0.45, 0.48, 0.52)
	_jato_bomba.visible = bomba_agua_ativa

func _atualizar_peixes(delta: float) -> void:
	var fator := 1.0
	if oxigenio_mg_l < 3.5:
		fator = 0.35
	elif alimentador_ativo:
		fator = 1.6

	for p in _peixes:
		var node: Node3D = p["node"]
		var cauda: Node3D = p["cauda"]
		var vel: Vector3 = p["vel"]

		p["fase"] += delta * 9.0 * fator
		cauda.rotation.y = sin(p["fase"]) * 0.45

		node.position += vel * delta * fator
		if node.position.x < -1.65:
			node.position.x = -1.65
			vel.x = abs(vel.x)
		elif node.position.x > 1.65:
			node.position.x = 1.65
			vel.x = -abs(vel.x)

		if node.position.y < 0.45:
			node.position.y = 0.45
			vel.y = abs(vel.y)
		elif node.position.y > 1.65:
			node.position.y = 1.65
			vel.y = -abs(vel.y)

		if node.position.z < -0.95:
			node.position.z = -0.95
			vel.z = abs(vel.z)
		elif node.position.z > 0.95:
			node.position.z = 0.95
			vel.z = -abs(vel.z)

		p["vel"] = vel
		var alvo := node.position + Vector3(vel.x, 0.0, vel.z)
		if node.position.distance_to(alvo) > 0.001:
			node.look_at(alvo, Vector3.UP)
			# Como a frente do nosso peixe foi feita no eixo +X local, ajustamos a rotação
			node.rotate_y(-PI * 0.5)

func _atualizar_bolhas_e_racao(delta: float) -> void:
	if aerador_ativo:
		var bolha := CSGSphere3D.new()
		bolha.radius = 0.045
		bolha.position = Vector3(-0.7 + randf_range(-0.35, 0.35), 0.35, randf_range(-0.15, 0.15))
		add_child(bolha)
		_bolhas.append({"node": bolha, "vel_y": randf_range(0.8, 1.5)})

	for i in range(_bolhas.size() - 1, -1, -1):
		var b = _bolhas[i]
		b["node"].position.y += b["vel_y"] * delta
		if b["node"].position.y > 1.85:
			b["node"].queue_free()
			_bolhas.remove_at(i)

	if alimentador_ativo and randf() < 0.35:
		var mat_racao := StandardMaterial3D.new()
		mat_racao.albedo_color = Color(0.55, 0.35, 0.15)
		var racao := CSGSphere3D.new()
		racao.radius = 0.035
		racao.material = mat_racao
		racao.position = Vector3(1.4 + randf_range(-0.15, 0.15), TANQUE_Y + 0.15, randf_range(-0.15, 0.15))
		add_child(racao)
		_racoes.append({"node": racao, "vel_y": randf_range(0.7, 1.2)})

	for i in range(_racoes.size() - 1, -1, -1):
		var r = _racoes[i]
		r["node"].position.y -= r["vel_y"] * delta
		if r["node"].position.y < 0.25:
			r["node"].queue_free()
			_racoes.remove_at(i)

func _buscar_dados_orion() -> void:
	if _http == null:
		return
	var headers := [
		"Fiware-Service: " + fiware_service,
		"Fiware-ServicePath: " + fiware_service_path,
		"Accept: application/json"
	]
	_http.request(orion_url, headers, HTTPClient.METHOD_GET)

func _on_orion_response(_result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if response_code != 200:
		return
	var parsed = JSON.parse_string(body.get_string_from_utf8())
	if typeof(parsed) != TYPE_DICTIONARY:
		return

	if parsed.has("temperature") and parsed["temperature"].has("value"):
		temperatura_c = float(parsed["temperature"]["value"])
	if parsed.has("dissolvedOxygen") and parsed["dissolvedOxygen"].has("value"):
		oxigenio_mg_l = float(parsed["dissolvedOxygen"]["value"])
	if parsed.has("salinity") and parsed["salinity"].has("value"):
		salinidade_ppt = float(parsed["salinity"]["value"])
	if parsed.has("ph") and parsed["ph"].has("value"):
		ph_agua = float(parsed["ph"]["value"])
