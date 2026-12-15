extends Node3D  
## Tanque de Tilápia em 3D (procedural, reativo aos estados observados via Python)  
const Catalogo = preload("res://scripts/catalogo.gd")  
const L := 3.6          # comprimento (x)  
const W := 2.2          # largura (z)  
const H := 1.45         # altura das paredes  
const NIVEL_AGUA := 1.22  
var _mat_agua: StandardMaterial3D  
var _mat_luz_bomba: StandardMaterial3D  
var _mat_luz_aer: StandardMaterial3D  
var _mat_luz_alim: StandardMaterial3D  
var _rotor_bomba: Node3D  
var _disco_alim: Node3D  
var _part_bolhas: CPUParticles3D  
var _part_jato: CPUParticles3D  
var _part_racao: CPUParticles3D  
var _peixes: Array = []  
var _rotulos := {}  
var _nomes_rotulo := {}  
var _destaque := ""  
func _ready() -> void:  
	_montar_ambiente()  
	_montar_piso_e_tanque()  
	_montar_atuadores()  
	_montar_sensores()  
	_montar_cardume(12)  
# ---------------------------------------------------------------------------  
# Helpers de geometria e interação (padrão modular)  
# ---------------------------------------------------------------------------  
func _material(cor: Color, rugosidade := 0.75, metal := 0.0) -> StandardMaterial3D:  
	var m := StandardMaterial3D.new()  
	m.albedo_color = cor  
	m.roughness = rugosidade  
	m.metallic = metal  
	return m  
func _caixa(tam: Vector3, pos: Vector3, mat: Material, pai: Node3D = null) -> MeshInstance3D:  
	var mi := MeshInstance3D.new()  
	var b := BoxMesh.new()  
	b.size = tam  
	mi.mesh = b  
	mi.material_override = mat  
	mi.position = pos  
	(pai if pai != null else self).add_child(mi)  
	return mi  
func _cilindro(r_top: float, r_bot: float, altura: float, pos: Vector3, mat: Material, pai: Node3D = null) -> MeshInstance3D:  
	var mi := MeshInstance3D.new()  
	var c := CylinderMesh.new()  
	c.top_radius = r_top  
	c.bottom_radius = r_bot  
	c.height = altura  
	c.radial_segments = 20  
	mi.mesh = c  
	mi.material_override = mat  
	mi.position = pos  
	(pai if pai != null else self).add_child(mi)  
	return mi  
func _esfera(raio: float, altura: float, pos: Vector3, mat: Material, pai: Node3D) -> MeshInstance3D:  
	var mi := MeshInstance3D.new()  
	var s := SphereMesh.new()  
	s.radius = raio  
	s.height = altura  
	s.radial_segments = 14  
	s.rings = 8  
	mi.mesh = s  
	mi.material_override = mat  
	mi.position = pos  
	pai.add_child(mi)  
	return mi  
func _clicavel(id: String, tam: Vector3, pos: Vector3) -> void:  
	var corpo := StaticBody3D.new()  
	corpo.position = pos  
	corpo.set_meta("entidade", id)  
	var forma := CollisionShape3D.new()  
	var caixa := BoxShape3D.new()  
	caixa.size = tam  
	forma.shape = caixa  
	corpo.add_child(forma)  
	add_child(corpo)  
func _rotulo(id: String, titulo: String, pos: Vector3) -> void:  
	var l := Label3D.new()  
	l.position = pos  
	l.billboard = BaseMaterial3D.BILLBOARD_ENABLED  
	l.no_depth_test = true  
	l.fixed_size = true  
	l.pixel_size = 0.00048  
	l.font_size = 26  
	l.outline_size = 8  
	l.outline_modulate = Color(0, 0, 0, 0.88)  
	l.render_priority = 10  
	  
	l.text = titulo  
	add_child(l)  
	_rotulos[id] = l  
	_nomes_rotulo[id] = titulo  
	_clicavel(id, Vector3(0.55, 0.25, 0.55), pos)  
# ---------------------------------------------------------------------------  
# Ambiente e Estrutura do Tanque  
# ---------------------------------------------------------------------------  
func _montar_ambiente() -> void:  
	var ceu_mat := ProceduralSkyMaterial.new()  
	ceu_mat.sky_top_color = Color(0.16, 0.34, 0.58)  
	ceu_mat.sky_horizon_color = Color(0.55, 0.70, 0.82)  
	ceu_mat.ground_horizon_color = Color(0.22, 0.26, 0.30)  
	ceu_mat.ground_bottom_color = Color(0.10, 0.12, 0.15)  
	var sky := Sky.new()  
	sky.sky_material = ceu_mat  
	var env := Environment.new()  
	env.background_mode = Environment.BG_SKY  
	env.sky = sky  
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY  
	  
	var we := WorldEnvironment.new()  
	we.environment = env  
	add_child(we)  
	var sol := DirectionalLight3D.new()  
	sol.shadow_enabled = true  
	sol.rotation_degrees = Vector3(-48.0, 34.0, 0.0)  
	sol.light_energy = 1.15  
	add_child(sol)  
func _montar_piso_e_tanque() -> void:  
	# Piso do laboratório de aquicultura  
	var piso := MeshInstance3D.new()  
	var pl := PlaneMesh.new()  
	pl.size = Vector2(40.0, 40.0)  
	piso.mesh = pl  
	piso.material_override = _material(Color(0.18, 0.21, 0.25), 0.9)  
	add_child(piso)  
	var concreto := _material(Color("#37474f"), 0.85)  
	var borda_azul := _material(Color("#1565c0"), 0.45, 0.2)  
	var substrato := _material(Color("#546e7a"), 0.95)  
	# Base e substrato do fundo  
	_caixa(Vector3(L + 0.24, 0.12, W + 0.24), Vector3(0.0, 0.06, 0.0), concreto)  
	_caixa(Vector3(L - 0.04, 0.04, W - 0.04), Vector3(0.0, 0.14, 0.0), substrato)  
	# Paredes traseira, esquerda e direita em fibra/concreto  
	_caixa(Vector3(L + 0.16, H, 0.10), Vector3(0.0, H * 0.5 + 0.1, -W * 0.5 - 0.03), concreto)  
	_caixa(Vector3(0.10, H, W + 0.16), Vector3(-L * 0.5 - 0.03, H * 0.5 + 0.1, 0.0), concreto)  
	_caixa(Vector3(0.10, H, W + 0.16), Vector3(L * 0.5 + 0.03, H * 0.5 + 0.1, 0.0), concreto)  
	# Visor frontal de vidro temperado (permite ver peixes, sondas e bolhas em corte)  
	var vidro := StandardMaterial3D.new()  
	vidro.albedo_color = Color(0.78, 0.93, 1.0, 0.14)  
	vidro.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA  
	vidro.roughness = 0.15  
	vidro.metallic_specular = 0.2  
	vidro.cull_mode = BaseMaterial3D.CULL_DISABLED  
	_caixa(Vector3(L, H - 0.06, 0.03), Vector3(0.0, H * 0.5 + 0.08, W * 0.5), vidro)  
	# Bordas superiores de acabamento  
	_caixa(Vector3(L + 0.24, 0.07, 0.14), Vector3(0.0, H + 0.11, -W * 0.5 - 0.03), borda_azul)  
	_caixa(Vector3(L + 0.24, 0.07, 0.10), Vector3(0.0, H + 0.11, W * 0.5), borda_azul)  
	_caixa(Vector3(0.14, 0.07, W + 0.24), Vector3(-L * 0.5 - 0.03, H + 0.11, 0.0), borda_azul)  
	_caixa(Vector3(0.14, 0.07, W + 0.24), Vector3(L * 0.5 + 0.03, H + 0.11, 0.0), borda_azul)  
	# Volume da água  
	_mat_agua = StandardMaterial3D.new()  
	_mat_agua.albedo_color = Color(0.14, 0.62, 0.82, 0.36)  
	_mat_agua.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA  
	_mat_agua.roughness = 0.2  
	_mat_agua.cull_mode = BaseMaterial3D.CULL_BACK  
	_caixa(Vector3(L - 0.04, NIVEL_AGUA, W - 0.04), Vector3(0.0, NIVEL_AGUA * 0.5 + 0.15, 0.0), _mat_agua)  
# ---------------------------------------------------------------------------  
# Atuadores: Bomba de Água, Aerador e Alimentador  
# ---------------------------------------------------------------------------  
func _montar_atuadores() -> void:  
	var pvc := _material(Color("#78909c"), 0.45, 0.2)  
	var metal := _material(Color("#cfd8dc"), 0.35, 0.6)  
	var escuro := _material(Color("#263238"), 0.6, 0.3)  
	# 1. BOMBA DE ÁGUA (lado esquerdo: sucção inferior + motor + retorno superior)  
	var pos_bomba := Vector3(-L * 0.5 - 0.45, 0.42, 0.0)  
	_caixa(Vector3(0.55, 0.12, 0.45), Vector3(pos_bomba.x, 0.06, 0.0), escuro)  
	var corpo_bomba := _cilindro(0.20, 0.20, 0.42, pos_bomba, _material(Color("#1976d2"), 0.4, 0.4))  
	corpo_bomba.rotation.z = PI * 0.5  
	_mat_luz_bomba = _material(Color("#90a4ae"))  
	_esfera(0.045, 0.08, pos_bomba + Vector3(0.0, 0.23, 0.0), _mat_luz_bomba, self)  
	_rotor_bomba = Node3D.new()  
	_rotor_bomba.position = pos_bomba + Vector3(-0.23, 0.0, 0.0)  
	add_child(_rotor_bomba)  
	_caixa(Vector3(0.03, 0.28, 0.06), Vector3.ZERO, metal, _rotor_bomba)  
	_caixa(Vector3(0.03, 0.06, 0.28), Vector3.ZERO, metal, _rotor_bomba)  
	# Tubulação PVC de recalque até a boca de entrada  
	_cilindro(0.045, 0.045, 1.15, Vector3(pos_bomba.x, 1.0, 0.0), pvc)  
	var tubo_horiz := _cilindro(0.045, 0.045, 0.65, Vector3(-L * 0.5 - 0.15, 1.54, 0.0), pvc)  
	tubo_horiz.rotation.z = PI * 0.5  
	# Partículas do jato d'água da bomba  
	_part_jato = CPUParticles3D.new()  
	_part_jato.position = Vector3(-L * 0.5 + 0.16, 1.50, 0.0)  
	_part_jato.amount = 110  
	_part_jato.lifetime = 0.45  
	_part_jato.direction = Vector3(1.0, -0.45, 0.0)  
	_part_jato.spread = 14.0  
	_part_jato.initial_velocity_min = 1.4  
	_part_jato.initial_velocity_max = 2.1  
	_part_jato.gravity = Vector3(0.0, -4.5, 0.0)  
	var gota := SphereMesh.new()  
	gota.radius = 0.022  
	gota.height = 0.044  
	var mat_gota := StandardMaterial3D.new()  
	mat_gota.albedo_color = Color("#74c0fc")  
	mat_gota.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED  
	gota.material = mat_gota  
	_part_jato.mesh = gota  
	_part_jato.emitting = false  
	add_child(_part_jato)  
	_rotulo(Catalogo.BOMBA, "Bomba de água", pos_bomba + Vector3(-0.1, 0.62, 0.0))  
	_clicavel(Catalogo.BOMBA, Vector3(0.7, 0.7, 0.7), pos_bomba)  
	# 2. AERADOR (compressor na traseira + mangueira + barra difusora no fundo)  
	var pos_comp := Vector3(-0.6, 0.24, -W * 0.5 - 0.42)  
	_caixa(Vector3(0.42, 0.28, 0.32), pos_comp, escuro)  
	_mat_luz_aer = _material(Color("#90a4ae"))  
	_esfera(0.045, 0.08, pos_comp + Vector3(0.0, 0.18, 0.0), _mat_luz_aer, self)  
	# Barra difusora porosa no fundo do tanque  
	var pos_difusor := Vector3(-0.6, 0.20, -0.25)  
	var difusor := _cilindro(0.045, 0.045, 1.15, pos_difusor, _material(Color("#26a69a"), 0.9))  
	difusor.rotation.z = PI * 0.5  
	_part_bolhas = CPUParticles3D.new()  
	_part_bolhas.position = pos_difusor + Vector3(0.0, 0.05, 0.0)  
	_part_bolhas.amount = 180  
	_part_bolhas.lifetime = 1.15  
	_part_bolhas.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX  
	_part_bolhas.emission_box_extents = Vector3(0.55, 0.02, 0.05)  
	_part_bolhas.direction = Vector3(0.0, 1.0, 0.0)  
	_part_bolhas.spread = 12.0  
	_part_bolhas.initial_velocity_min = 0.75  
	_part_bolhas.initial_velocity_max = 1.25  
	_part_bolhas.gravity = Vector3(0.0, 0.35, 0.0)  
	var bolha := SphereMesh.new()  
	bolha.radius = 0.02  
	bolha.height = 0.04  
	var mat_bolha := StandardMaterial3D.new()  
	mat_bolha.albedo_color = Color(0.88, 0.98, 1.0, 0.75)  
	mat_bolha.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA  
	mat_bolha.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED  
	bolha.material = mat_bolha  
	_part_bolhas.mesh = bolha  
	_part_bolhas.emitting = false  
	add_child(_part_bolhas)  
	_rotulo(Catalogo.AERADOR, "Aerador", pos_difusor + Vector3(0.0, 0.38, 0.0))  
	_clicavel(Catalogo.AERADOR, Vector3(1.2, 0.4, 0.4), pos_difusor)  
	# 3. ALIMENTADOR AUTOMÁTICO (silo cônico + disco lançador na borda direita)  
	var pos_alim := Vector3(1.15, H + 0.55, -0.35)  
	_caixa(Vector3(0.08, 0.55, 0.08), Vector3(pos_alim.x, H + 0.28, -W * 0.5 - 0.03), metal)  
	_caixa(Vector3(0.08, 0.08, 0.78), Vector3(pos_alim.x, H + 0.55, -W * 0.5 + 0.35), metal)  
	# Silo de ração  
	_cilindro(0.26, 0.14, 0.42, pos_alim + Vector3(0.0, 0.18, 0.0), _material(Color("#ef6c00"), 0.45, 0.2))  
	_mat_luz_alim = _material(Color("#90a4ae"))  
	_esfera(0.045, 0.08, pos_alim + Vector3(0.0, 0.43, 0.0), _mat_luz_alim, self)  
	_disco_alim = Node3D.new()  
	_disco_alim.position = pos_alim + Vector3(0.0, -0.07, 0.0)  
	add_child(_disco_alim)  
	_cilindro(0.16, 0.16, 0.03, Vector3.ZERO, metal, _disco_alim)  
	_part_racao = CPUParticles3D.new()  
	_part_racao.position = pos_alim + Vector3(0.0, -0.10, 0.0)  
	_part_racao.amount = 90  
	_part_racao.lifetime = 0.85  
	_part_racao.direction = Vector3(-0.35, -1.0, 0.25)  
	_part_racao.spread = 32.0  
	_part_racao.initial_velocity_min = 0.6  
	_part_racao.initial_velocity_max = 1.4  
	_part_racao.gravity = Vector3(0.0, -3.5, 0.0)  
	var pellet := SphereMesh.new()  
	pellet.radius = 0.018  
	pellet.height = 0.025  
	var mat_pellet := StandardMaterial3D.new()  
	mat_pellet.albedo_color = Color("#6d4c41")  
	pellet.material = mat_pellet  
	_part_racao.mesh = pellet  
	_part_racao.emitting = false  
	add_child(_part_racao)  
	_rotulo(Catalogo.ALIMENTADOR, "Alimentador", pos_alim + Vector3(0.0, 0.68, 0.0))  
	_clicavel(Catalogo.ALIMENTADOR, Vector3(0.6, 0.7, 0.6), pos_alim)  
# ---------------------------------------------------------------------------  
# Sensores Submersos (Temperatura, O2, Salinidade, pH)  
# ---------------------------------------------------------------------------  
func _montar_sensores() -> void:  
	var cabo := _material(Color("#263238"), 0.8)  
	var sensores_cfg := [  
		{"id": Catalogo.TEMP, "nome": "Temperatura", "x": -0.95, "z": 0.45, "cor": Color("#ff7043")},  
		{"id": Catalogo.OXIGENIO, "nome": "Oxigênio", "x": -0.25, "z": 0.55, "cor": Color("#29b6f6")},  
		{"id": Catalogo.SALINIDADE, "nome": "Salinidade", "x": 0.45, "z": 0.45, "cor": Color("#ab47bc")},  
		{"id": Catalogo.PH, "nome": "pH", "x": 1.15, "z": 0.55, "cor": Color("#66bb6a")},  
	]  
	# Régua superior de suporte das sondas  
	_caixa(Vector3(2.5, 0.05, 0.06), Vector3(0.1, H + 0.08, 0.50), _material(Color("#546e7a"), 0.5, 0.4))  
	for s in sensores_cfg:  
		var pos_sonda := Vector3(s["x"], 0.78, s["z"])  
		_cilindro(0.008, 0.008, 0.72, Vector3(s["x"], 1.16, s["z"]), cabo)  
		_cilindro(0.032, 0.028, 0.24, pos_sonda, _material(s["cor"], 0.35, 0.3))  
		_rotulo(s["id"], s["nome"], pos_sonda + Vector3(0.0, -0.24, 0.0))  
# ---------------------------------------------------------------------------  
# Cardume de Tilápias 3D  
# ---------------------------------------------------------------------------  
func _montar_cardume(qtd: int) -> void:  
	var mat_corpo := _material(Color("#607d8b"), 0.35, 0.15)  
	var mat_barriga := _material(Color("#b0bec5"), 0.4, 0.1)  
	var mat_nadadeira := _material(Color("#455a64"), 0.6)  
	for i in qtd:  
		var peixe := Node3D.new()  
		var esc := randf_range(0.85, 1.2)  
		peixe.scale = Vector3(esc, esc, esc)  
		# Corpo fusiforme comprimido lateralmente (típico de tilápia)  
		var corpo := _esfera(0.11, 0.16, Vector3.ZERO, mat_corpo, peixe)  
		corpo.scale = Vector3(1.75, 0.88, 0.42)  
		var ventre := _esfera(0.09, 0.12, Vector3(0.02, -0.025, 0.0), mat_barriga, peixe)  
		ventre.scale = Vector3(1.5, 0.65, 0.44)  
		# Nadadeira dorsal  
		var dorsal := _caixa(Vector3(0.18, 0.05, 0.012), Vector3(-0.02, 0.08, 0.0), mat_nadadeira, peixe)  
		dorsal.rotation.z = -0.18  
		# Cauda articulada  
		var pivo_cauda := Node3D.new()  
		pivo_cauda.position = Vector3(-0.18, 0.0, 0.0)  
		peixe.add_child(pivo_cauda)  
		_caixa(Vector3(0.11, 0.13, 0.014), Vector3(-0.055, 0.0, 0.0), mat_nadadeira, pivo_cauda)  
		peixe.position = Vector3(  
			randf_range(-L * 0.38, L * 0.38),  
			randf_range(0.32, NIVEL_AGUA - 0.08),  
			randf_range(-W * 0.36, W * 0.36)  
		)  
		add_child(peixe)  
		var vx := randf_range(-0.9, 0.9)  
		if absf(vx) < 0.3:  
			vx = 0.55  
		_peixes.append({  
			"node": peixe,  
			"cauda": pivo_cauda,  
			"vel": Vector3(vx, randf_range(-0.12, 0.12), randf_range(-0.55, 0.55)),  
			"fase": randf_range(0.0, TAU)  
		})  
# ---------------------------------------------------------------------------  
# Atualização Visual (somente dados observados via Digital Twin Python)  
# ---------------------------------------------------------------------------  
func atualizar() -> void:  
	var o2 = Gemeo.valor_fresco(Catalogo.OXIGENIO, "oxygenLevel")  
	var sal = Gemeo.valor_fresco(Catalogo.SALINIDADE, "salinityLevel")  
	var ratio_o2 := clampf((Catalogo.num(o2, 6.0) - 2.0) / 5.5, 0.0, 1.0)  
	var cor_agua := Color(0.16, 0.38, 0.44).lerp(Color(0.12, 0.65, 0.88), ratio_o2)  
	cor_agua.a = clampf(0.34 + Catalogo.num(sal, 0.0) * 0.005, 0.34, 0.52)  
	_mat_agua.albedo_color = cor_agua  
	var bomba_on := Gemeo.estado_conhecido(Catalogo.BOMBA) == "ON"  
	var aer_on := Gemeo.estado_conhecido(Catalogo.AERADOR) == "ON"  
	var alim_on := Gemeo.estado_conhecido(Catalogo.ALIMENTADOR) == "ON"  
	_part_jato.emitting = bomba_on  
	_part_bolhas.emitting = aer_on  
	_part_racao.emitting = alim_on  
	_mat_luz_bomba.albedo_color = Color("#4dabf7") if bomba_on else Color("#90a4ae")  
	_mat_luz_aer.albedo_color = Color("#63e6be") if aer_on else Color("#90a4ae")  
	_mat_luz_alim.albedo_color = Color("#69db7c") if alim_on else Color("#90a4ae")  
	_atualizar_rotulos()  
func _process(delta: float) -> void:  
	var bomba_on := Gemeo.estado_conhecido(Catalogo.BOMBA) == "ON"  
	var alim_on := Gemeo.estado_conhecido(Catalogo.ALIMENTADOR) == "ON"  
	if bomba_on and _rotor_bomba:  
		_rotor_bomba.rotate_x(delta * 16.0)  
	if alim_on and _disco_alim:  
		_disco_alim.rotate_y(delta * 10.0)  
	var o2 := Catalogo.num(Gemeo.valor_fresco(Catalogo.OXIGENIO, "oxygenLevel"), 6.0)  
	var hipoxia := o2 < 3.5  
	var fator_vel := 0.45 if hipoxia else (1.55 if alim_on else 1.0)  
	for p in _peixes:  
		var node: Node3D = p["node"]  
		var cauda: Node3D = p["cauda"]  
		var vel: Vector3 = p["vel"]  
		p["fase"] += delta * 10.0 * fator_vel  
		cauda.rotation.y = sin(p["fase"]) * 0.42  
		# Comportamento biológico: atração pela ração ou subida à superfície em hipóxia  
		if alim_on:  
			var alvo_racao := Vector3(1.0, NIVEL_AGUA - 0.12, -0.35)  
			vel = vel.lerp((alvo_racao - node.position).normalized() * 0.95, delta * 1.4)  
		elif hipoxia:  
			vel.y = lerpf(vel.y, 0.35, delta * 2.0)  
		node.position += vel * delta * fator_vel  
		var lim_x := L * 0.42  
		var lim_z := W * 0.40  
		if node.position.x < -lim_x:  
			node.position.x = -lim_x  
			vel.x = absf(vel.x)  
		elif node.position.x > lim_x:  
			node.position.x = lim_x  
			vel.x = -absf(vel.x)  
		if node.position.y < 0.28:  
			node.position.y = 0.28  
			vel.y = absf(vel.y)  
		elif node.position.y > NIVEL_AGUA - 0.04:  
			node.position.y = NIVEL_AGUA - 0.04  
			vel.y = -absf(vel.y) * 0.5  
		if node.position.z < -lim_z:  
			node.position.z = -lim_z  
			vel.z = absf(vel.z)  
		elif node.position.z > lim_z:  
			node.position.z = lim_z  
			vel.z = -absf(vel.z)  
		p["vel"] = vel  
		var dir := Vector3(vel.x, 0.0, vel.z)  
		if dir.length() > 0.01:  
			node.look_at(node.position + dir, Vector3.UP)  
			node.rotate_y(-PI * 0.5)  
func _atualizar_rotulos() -> void:  
	for id in _rotulos:  
		var l: Label3D = _rotulos[id]  
		var titulo: String = _nomes_rotulo[id]  
		var texto := titulo  
		var e = Gemeo.entidades.get(id)  
		if e == null:  
			l.text = titulo + "\\n(sem dado)"  
			l.modulate = Color(0.65, 0.65, 0.65)  
			continue  
		match id:  
			Catalogo.TEMP:  
				texto += "\\n%s °C" % Catalogo.fmt_ou(e.get("waterTemperature"), 1)  
			Catalogo.OXIGENIO:  
				texto += "\\n%s mg/L" % Catalogo.fmt_ou(e.get("oxygenLevel"), 2)  
			Catalogo.SALINIDADE:  
				texto += "\\n%s ppt" % Catalogo.fmt_ou(e.get("salinityLevel"), 1)  
			Catalogo.PH:  
				texto += "\\n%s" % Catalogo.fmt_ou(e.get("phLevel"), 2)  
			_:  
				var a := Catalogo.atuador(id)  
				var est := Gemeo.estado_conhecido(id)  
				texto += "\\n" + ("—" if est == "" else (str(a.get("on", "ON")) if est == "ON" else (str(a.get("off", "OFF")) if est == "OFF" else "—")).to_upper())  
				if Modelo.alertas.has(id):  
					texto += "\\nalerta: verificar"  
		l.text = texto  
		var parado := not Gemeo.fresco(id)  
		if id == _destaque:  
			l.modulate = Color("#ffd43b")  
		elif Modelo.alertas.has(id):  
			l.modulate = Color("#ff8787")  
		elif parado:  
			l.modulate = Color("#ffa94d")  
		elif id in Catalogo.ATUADORES_IDS and Gemeo.estado_conhecido(id) == "ON":  
			l.modulate = Color("#74c0fc")  
		else:  
			l.modulate = Color(1, 1, 1)  
func destacar(id: String) -> void:  
	_destaque = id  
	_atualizar_rotulos()
