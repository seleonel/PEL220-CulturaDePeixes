extends Control  
## Interface HUD do Gêmeo Digital do Tanque de Tilápia (sobreposta à cena 3D)  
const Catalogo = preload("res://scripts/catalogo.gd")  
const Grafico = preload("res://scripts/grafico.gd")  
const EditorRegra = preload("res://scripts/editor_regra.gd")  
signal dispositivo_escolhido(id: String)  
const COR_SUAVE := Color(0.6, 0.67, 0.75)  
const COR_OK := Color("#69db7c")  
const COR_ALERTA := Color("#ffa94d")  
const COR_ERRO := Color("#ff8787")  
const COR_ON := Color("#4dabf7")  
var selecionado := ""  
var _negrito: FontVariation  
var _conexao: Label  
var _bem_estar_lbl: Label  
var _auto: CheckButton  
var _cartoes := {}  
var _detalhe_caixa: PanelContainer  
var _detalhe: Label  
var _abas: TabContainer
var _navegacao: Array[Button] = []  
var _graficos := {}  
var _lista_regras: VBoxContainer  
var _itens_regra := {}  
var _editor  
var _btn_nova_regra: Button  
var _eventos: RichTextLabel  
var _plataforma: RichTextLabel  
var _modelo_txt: RichTextLabel  
var _cenario: Array = []  
var _estilo_cartao: StyleBoxFlat  
var _estilo_sel: StyleBoxFlat
var _botoes_manuais: Array[Button] = []  
func _ready() -> void:  
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)  
	mouse_filter = Control.MOUSE_FILTER_IGNORE  
	theme = _tema()  
	_montar_topo()  
	_montar_esquerda()  
	_montar_direita()  
	_montar_dica()  
	Gemeo.contexto_atualizado.connect(atualizar)  
	Gemeo.evento.connect(_ao_evento)  
	Regras.definicoes_mudaram.connect(_montar_lista_regras)
	Regras.erro_api.connect(func(msg: String) -> void: Gemeo.registrar("Regras: " + msg, "erro"))
	Regras.operacao_concluida.connect(_regra_operacao)  
	Regras.estado_mudou.connect(_atualizar_lista_regras)  
	_montar_lista_regras()  
func _tema() -> Theme:  
	var t := Theme.new()  
	t.default_font_size = 14  
	_negrito = FontVariation.new()  
	_negrito.base_font = ThemeDB.fallback_font  
	_negrito.variation_embolden = 0.8  
	var painel := StyleBoxFlat.new()  
	painel.bg_color = Color(0.06, 0.08, 0.11, 0.90)  
	painel.set_corner_radius_all(10)  
	painel.set_content_margin_all(10)  
	painel.border_color = Color(1, 1, 1, 0.09)  
	painel.set_border_width_all(1)  
	t.set_stylebox("panel", "PanelContainer", painel)  
	_estilo_cartao = StyleBoxFlat.new()  
	_estilo_cartao.bg_color = Color(1, 1, 1, 0.045)  
	_estilo_cartao.set_corner_radius_all(8)  
	_estilo_cartao.set_content_margin_all(8)  
	_estilo_sel = _estilo_cartao.duplicate()  
	_estilo_sel.border_color = Color("#ffd43b")  
	_estilo_sel.set_border_width_all(2)  
	t.set_type_variation("Cartao", "PanelContainer")  
	t.set_stylebox("panel", "Cartao", _estilo_cartao)  
	return t  
func _rotulo(texto: String, tamanho := 14, cor := Color(0.88, 0.92, 0.96)) -> Label:  
	var l := Label.new()  
	l.text = texto  
	l.add_theme_font_size_override("font_size", tamanho)  
	l.add_theme_color_override("font_color", cor)  
	return l  
func _painel(esq: float, topo: float, dir: float, base: float, ancora_dir: bool, ancora_esq: bool) -> PanelContainer:  
	var p := PanelContainer.new()  
	p.anchor_left = 1.0 if ancora_dir and not ancora_esq else 0.0  
	p.anchor_right = 1.0 if ancora_dir else 0.0  
	p.anchor_top = 0.0  
	p.anchor_bottom = 1.0 if base <= 0.0 else 0.0  
	p.offset_left = esq  
	p.offset_right = dir  
	p.offset_top = topo  
	p.offset_bottom = base  
	add_child(p)  
	return p  
func _montar_topo() -> void:  
	var topo := _painel(8, 8, -8, 56, true, true)  
	var h := HBoxContainer.new()  
	h.add_theme_constant_override("separation", 16)  
	topo.add_child(h)  
	var titulo := _rotulo("Gêmeo Digital · Tanque de Tilápia", 18)  
	titulo.add_theme_font_override("font", _negrito)  
	h.add_child(titulo)  
	h.add_child(_rotulo("IoT · via Python Digital Twin", 13, COR_SUAVE))  
	var espaco := Control.new()  
	espaco.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	h.add_child(espaco)  
	_bem_estar_lbl = _rotulo("", 14, COR_OK)  
	_bem_estar_lbl.add_theme_font_override("font", _negrito)  
	h.add_child(_bem_estar_lbl)  
	_conexao = _rotulo("", 13, COR_SUAVE)  
	h.add_child(_conexao)  
	_auto = CheckButton.new()  
	_auto.text = "Automático (gerenciado pelo Python)"
	_auto.disabled = true  
	_auto.button_pressed = Gemeo.automatico  

	h.add_child(_auto)  
func _montar_esquerda() -> void:  
	var p := _painel(8, 64, 330, -8, false, false)  
	var scroll := ScrollContainer.new()  
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED  
	p.add_child(scroll)  
	var vb := VBoxContainer.new()  
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	vb.add_theme_constant_override("separation", 6)  
	scroll.add_child(vb)  
	var sec_s := _rotulo("SENSORES DO TANQUE", 12, COR_SUAVE)  
	sec_s.add_theme_font_override("font", _negrito)  
	vb.add_child(sec_s)  
	_cartao(vb, Catalogo.TEMP, "Temperatura da água")  
	_cartao(vb, Catalogo.OXIGENIO, "Oxigênio dissolvido")  
	_cartao(vb, Catalogo.SALINIDADE, "Salinidade da água")  
	_cartao(vb, Catalogo.PH, "pH da água")  
	var sec_a := _rotulo("ATUADORES", 12, COR_SUAVE)  
	sec_a.add_theme_font_override("font", _negrito)  
	vb.add_child(sec_a)  
	for a in Catalogo.ATUADORES:  
		var c := _cartao(vb, a["entidade"], a["rotulo"])  
		var hb := HBoxContainer.new()  
		c["caixa"].add_child(hb)  
		var b_on := Button.new()  
		b_on.text = a["verbo_on"]  
		b_on.pressed.connect(Gemeo.comando_manual.bind(a["entidade"], "on"))
		_botoes_manuais.append(b_on)  
		hb.add_child(b_on)  
		var b_off := Button.new()  
		b_off.text = a["verbo_off"]  
		b_off.pressed.connect(Gemeo.comando_manual.bind(a["entidade"], "off"))
		_botoes_manuais.append(b_off)  
		hb.add_child(b_off)  
		var b_auto := Button.new()  
		b_auto.text = "Auto"  
		b_auto.pressed.connect(Gemeo.voltar_automatico.bind(a["entidade"]))  
		hb.add_child(b_auto)  
		c["auto"] = b_auto
		_botoes_manuais.append(b_auto)  
	# Inspetor JSON flutuante  
	_detalhe_caixa = _painel(338, -250, 740, -34, false, false)  
	_detalhe_caixa.anchor_top = 1.0  
	_detalhe_caixa.offset_top = -250  
	_detalhe_caixa.offset_bottom = -34  
	_detalhe_caixa.visible = false  
	var dv := VBoxContainer.new()  
	_detalhe_caixa.add_child(dv)  
	var dh := HBoxContainer.new()  
	dv.add_child(dh)  
	var dt := _rotulo("Contexto NGSI (via Digital Twin Python)", 13, COR_SUAVE)  
	dt.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	dh.add_child(dt)  
	var fechar := Button.new()  
	fechar.text = "×"  
	fechar.flat = true  
	fechar.pressed.connect(func() -> void: selecionar(""))  
	dh.add_child(fechar)  
	_detalhe = _rotulo("", 11, Color(0.82, 0.88, 0.94))  
	_detalhe.autowrap_mode = TextServer.AUTOWRAP_ARBITRARY  
	dv.add_child(_detalhe)  
func _cartao(pai: Control, id: String, titulo: String) -> Dictionary:  
	var p := PanelContainer.new()  
	p.theme_type_variation = "Cartao"  
	p.mouse_filter = Control.MOUSE_FILTER_STOP  
	var vb := VBoxContainer.new()  
	vb.add_theme_constant_override("separation", 2)  
	p.add_child(vb)  
	var cab := HBoxContainer.new()  
	vb.add_child(cab)  
	var t := _rotulo(titulo, 12, COR_SUAVE)  
	t.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	cab.add_child(t)  
	var idade_lbl := _rotulo("", 11, COR_SUAVE)  
	cab.add_child(idade_lbl)  
	var val_lbl := _rotulo("—", 20)  
	val_lbl.add_theme_font_override("font", _negrito)  
	vb.add_child(val_lbl)  
	var sub_lbl := _rotulo("", 12, COR_SUAVE)  
	sub_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART  
	vb.add_child(sub_lbl)  
	p.gui_input.connect(func(ev: InputEvent) -> void:  
		if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:  
			selecionar("" if selecionado == id else id)  
	)  
	pai.add_child(p)  
	var c := {"painel": p, "idade": idade_lbl, "valor": val_lbl, "sub": sub_lbl, "caixa": vb}  
	_cartoes[id] = c  
	return c  
func selecionar(id: String) -> void:  
	selecionado = id  
	for k in _cartoes:  
		_cartoes[k]["painel"].add_theme_stylebox_override("panel", _estilo_sel if k == id else _estilo_cartao)  
	_detalhe_caixa.visible = id != ""  
	_atualizar_detalhe()  
	dispositivo_escolhido.emit(id)  
func _atualizar_detalhe() -> void:  
	if selecionado == "":  
		return  
	var e: Dictionary = Gemeo.entidades.get(selecionado, {})  
	if e.is_empty():  
		_detalhe.text = "%s\\n(sem dados)" % selecionado  
		return  
	var limpo := {}  
	for k in e:  
		if not str(k).begins_with("_"):  
			limpo[k] = e[k]  
	_detalhe.text = "Snapshot da API Python: %s\\n%s" % [selecionado, JSON.stringify(limpo, "  ")]  
	if selecionado in Catalogo.ATUADORES_IDS:
		_detalhe.text += "\nConfirmação de comando (não é estado físico): " + Gemeo.confirmacao_comando(selecionado)
func _montar_direita() -> void:  
	var p := _painel(-490, 64, -8, -8, true, false)  
	# Cinco títulos não cabem na largura do painel. Menu em duas linhas,
	# com botões reais, mantém todas as abas acessíveis sem scroll horizontal.
	var corpo := VBoxContainer.new()
	corpo.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	corpo.size_flags_vertical = Control.SIZE_EXPAND_FILL
	p.add_child(corpo)
	var menu := GridContainer.new()
	menu.columns = 3
	menu.add_theme_constant_override("h_separation", 4)
	menu.add_theme_constant_override("v_separation", 4)
	corpo.add_child(menu)
	_abas = TabContainer.new()
	_abas.tabs_visible = false
	_abas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_abas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	corpo.add_child(_abas)
	var paginas: Array[Control] = [_aba_historico(), _aba_regras(), _aba_modelo(), _aba_eventos(), _aba_plataforma()]
	var titulos := ["Telemetria", "Regras", "Modelo & E se...", "Eventos", "Plataforma"]
	for i in paginas.size():
		var pagina: Control = paginas[i]
		pagina.name = titulos[i]
		_abas.add_child(pagina)
		var botao := Button.new()
		botao.text = titulos[i]
		botao.toggle_mode = true
		botao.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		botao.pressed.connect(_abrir_aba.bind(i))
		menu.add_child(botao)
		_navegacao.append(botao)
	_abas.tab_changed.connect(func(_i: int) -> void:
		_sincronizar_navegacao()
		atualizar()
	)
	_abrir_aba(0)
func _abrir_aba(indice: int) -> void:
	if _abas == null: return
	_abas.current_tab = indice
	_sincronizar_navegacao()
func _sincronizar_navegacao() -> void:
	for i in _navegacao.size():
		_navegacao[i].set_pressed_no_signal(i == _abas.current_tab)
func _aba_historico() -> Control:  
	var scroll := ScrollContainer.new()  
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED  
	var vb := VBoxContainer.new()  
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	vb.add_theme_constant_override("separation", 8)  
	scroll.add_child(vb)  
	for chave in ["o2", "temp", "ph_sal", "atuadores"]:  
		var g := Grafico.new()  
		vb.add_child(g)  
		_graficos[chave] = g  
	_graficos["o2"].titulo = "Oxigênio Dissolvido (mg/L)"  
	_graficos["o2"].casas = 2  
	_graficos["o2"].y_min = 0.0  
	_graficos["o2"].y_max = 12.0  
	_graficos["temp"].titulo = "Temperatura da Água (°C)"  
	_graficos["temp"].y_min = 18.0  
	_graficos["temp"].y_max = 36.0  
	_graficos["ph_sal"].titulo = "pH (verde) e Salinidade ppt (roxo)"  
	_graficos["ph_sal"].casas = 1  
	_graficos["atuadores"].titulo = "Estado dos Atuadores (colorido = ON)"  
	_graficos["atuadores"].modo_estados = true  
	_graficos["atuadores"].custom_minimum_size.y = 125  
	return scroll  
func _aba_regras() -> Control:  
	var vb := VBoxContainer.new()  
	vb.add_theme_constant_override("separation", 8)  
	var cab := HBoxContainer.new()  
	vb.add_child(cab)  
	_btn_nova_regra = Button.new()  
	_btn_nova_regra.text = "+ Nova regra"  
	_btn_nova_regra.pressed.connect(abrir_editor_regra.bind(""))  
	cab.add_child(_btn_nova_regra)  
	var dica := _rotulo("As regras são avaliadas somente pelo Python; o Godot edita as definições.", 11, COR_SUAVE)  
	dica.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART  
	dica.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	cab.add_child(dica)  
	var scroll := ScrollContainer.new()  
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL  
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED  
	vb.add_child(scroll)  
	var corpo := VBoxContainer.new()  
	corpo.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	corpo.add_theme_constant_override("separation", 8)  
	scroll.add_child(corpo)  
	_editor = EditorRegra.new()  
	_editor.visible = false  
	_editor.salvar.connect(_ao_salvar_regra)  
	_editor.cancelar.connect(_ao_cancelar_editor_regra)  
	corpo.add_child(_editor)  
	_lista_regras = VBoxContainer.new()  
	_lista_regras.add_theme_constant_override("separation", 6)  
	corpo.add_child(_lista_regras)  
	return vb  
func abrir_editor_regra(id: String) -> void:  
	_abrir_aba(1)  
	if id == "":  
		_editor.limpar()  
	elif Regras.definicoes.has(id):  
		_editor.editar(id, Regras.definicoes[id])  
	_editor.visible = true  
	_btn_nova_regra.disabled = true  
func _ao_cancelar_editor_regra() -> void:  
	_editor.visible = false  
	_btn_nova_regra.disabled = false  
func _ao_salvar_regra(def: Dictionary) -> void:  
	Regras.salvar(def)  
func _montar_lista_regras() -> void:  
	if _lista_regras == null:  
		return  
	for filho in _lista_regras.get_children():  
		filho.queue_free()  
	_itens_regra.clear()  
	for id in Regras.ordem:  
		var r: Dictionary = Regras.definicoes[id]  
		var p := PanelContainer.new()  
		p.theme_type_variation = "Cartao"  
		var vb := VBoxContainer.new()  
		p.add_child(vb)  
		var cab := HBoxContainer.new()  
		vb.add_child(cab)  
		var liga := CheckBox.new()  
		liga.button_pressed = Regras.ligada(r)  
		liga.toggled.connect(func(v: bool) -> void: Regras.alternar(id, v))  
		cab.add_child(liga)  
		var nome_lbl := _rotulo(str(r.get("name", id)), 14)  
		nome_lbl.add_theme_font_override("font", _negrito)  
		nome_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
		cab.add_child(nome_lbl)  
		var status_lbl := _rotulo("", 12)  
		cab.add_child(status_lbl)  
		var desc_lbl := _rotulo(Regras.descrever(r), 12, Color(0.82, 0.87, 0.92))  
		desc_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART  
		vb.add_child(desc_lbl)  
		var sit_lbl := _rotulo("", 11, COR_SUAVE)  
		sit_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART  
		vb.add_child(sit_lbl)  
		var hb := HBoxContainer.new()  
		hb.alignment = BoxContainer.ALIGNMENT_END  
		vb.add_child(hb)  
		var btn_edit := Button.new()  
		btn_edit.text = "Editar"  
		btn_edit.pressed.connect(abrir_editor_regra.bind(id))  
		hb.add_child(btn_edit)  
		var btn_del := Button.new()  
		btn_del.text = "Apagar"  
		btn_del.pressed.connect(func() -> void: Regras.excluir(id))  
		hb.add_child(btn_del)  
		_lista_regras.add_child(p)  
		_itens_regra[id] = {"liga": liga, "status": status_lbl, "sit": sit_lbl}  
	_atualizar_lista_regras()  
func _atualizar_lista_regras() -> void:  
	for id in _itens_regra:  
		if not Regras.definicoes.has(id):  
			continue  
		var item: Dictionary = _itens_regra[id]  
		var r: Dictionary = Regras.definicoes[id]  
		var ligada := Regras.ligada(r)  
		var prob := Regras.problema(r)  
		item["liga"].set_pressed_no_signal(ligada)  
		var st: Dictionary = Regras.estado.get(id, {})  
		var ativa: bool = ligada and prob == "" and st.get("ativa", false) == true  
		if prob != "":  
			item["status"].text = "inválida"  
			item["status"].add_theme_color_override("font_color", COR_ERRO)  
			item["sit"].text = "inválida: " + prob  
		elif ativa:  
			item["status"].text = "● ATIVA"  
			item["status"].add_theme_color_override("font_color", COR_OK)  
			item["sit"].text = str(st.get("situacao", ""))  
		elif ligada:  
			item["status"].text = "○ em espera"  
			item["status"].add_theme_color_override("font_color", COR_SUAVE)  
			item["sit"].text = str(st.get("situacao", ""))  
		else:  
			item["status"].text = "desligada"  
			item["status"].add_theme_color_override("font_color", COR_SUAVE)  
			item["sit"].text = ""  
func _aba_modelo() -> Control:  
	var scroll := ScrollContainer.new()  
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED  
	var vb := VBoxContainer.new()  
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL  
	vb.add_theme_constant_override("separation", 8)  
	scroll.add_child(vb)  
	_modelo_txt = RichTextLabel.new()  
	_modelo_txt.bbcode_enabled = true  
	_modelo_txt.fit_content = true  
	_modelo_txt.add_theme_font_size_override("normal_font_size", 12)  
	vb.add_child(_modelo_txt)  
	var linha := HFlowContainer.new()  
	vb.add_child(linha)  
	for item in [["Aerador", "ligado", "desligado"], ["Bomba", "ligada", "desligada"], ["Alimentador", "ativo", "parado"]]:  
		linha.add_child(_rotulo(item[0], 12, COR_SUAVE))  
		var opt := OptionButton.new()  
		opt.add_item("atual")  
		opt.add_item(item[1])  
		opt.add_item(item[2])  
		opt.item_selected.connect(func(_i: int) -> void: _atualizar_modelo())  
		linha.add_child(opt)  
		_cenario.append(opt)  
	var g_o2 := Grafico.new()  
	g_o2.titulo = "Previsão 60 min: Oxigênio Dissolvido (mg/L)"  
	g_o2.casas = 2  
	g_o2.eixo_futuro = true  
	vb.add_child(g_o2)  
	_graficos["prev_o2"] = g_o2  
	var g_t := Grafico.new()  
	g_t.titulo = "Previsão 60 min: Temperatura (°C)"  
	g_t.eixo_futuro = true  
	vb.add_child(g_t)  
	_graficos["prev_t"] = g_t  
	return scroll  
func _aba_eventos() -> Control:  
	_eventos = RichTextLabel.new()  
	_eventos.bbcode_enabled = true  
	_eventos.scroll_following = true  
	_eventos.add_theme_font_size_override("normal_font_size", 12)  
	return _eventos  
func _ao_evento(texto: String, tipo: String) -> void:  
	var cores := {"comando": "#4dabf7", "erro": "#ff8787", "info": "#c9d2dc"}  
	_eventos.append_text("[color=#7f8b99]%s[/color]  [color=%s]%s[/color]\\n" % [  
		Catalogo.hora_local_seg(Gemeo.agora()), cores.get(tipo, "#c9d2dc"), texto])  
func _aba_plataforma() -> Control:  
	_plataforma = RichTextLabel.new()  
	_plataforma.bbcode_enabled = true  
	_plataforma.add_theme_font_size_override("normal_font_size", 12)  
	return _plataforma  
func _montar_dica() -> void:  
	var l := _rotulo("arrastar: girar · Shift/meio: mover · roda: zoom · teclas 1/2/3: câmeras · clique no sensor/atuador: detalhes",  
		12, Color(1, 1, 1, 0.55))  
	l.anchor_left = 0.0  
	l.anchor_right = 1.0  
	l.anchor_top = 1.0  
	l.anchor_bottom = 1.0  
	l.offset_left = 336  
	l.offset_right = -496  
	l.offset_top = -26  
	l.offset_bottom = -6  
	l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER  
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE  
	add_child(l)  
func atualizar() -> void:  
	_conexao.text = "Twin Python ●" if Orion.ok["python"] else "Twin Python ○ (sem conexão)"  
	_conexao.add_theme_color_override("font_color", COR_OK if Orion.ok["python"] else COR_ERRO)  
	var t := Catalogo.num(Gemeo.valor_fresco(Catalogo.TEMP, "waterTemperature"), 28.0)  
	var o2 := Catalogo.num(Gemeo.valor_fresco(Catalogo.OXIGENIO, "oxygenLevel"), 6.0)  
	var sal := Catalogo.num(Gemeo.valor_fresco(Catalogo.SALINIDADE, "salinityLevel"), 1.0)  
	var ph := Catalogo.num(Gemeo.valor_fresco(Catalogo.PH, "phLevel"), 7.2)  
	var tem_sensores := Gemeo.fresco(Catalogo.TEMP) and Gemeo.fresco(Catalogo.OXIGENIO) and Gemeo.fresco(Catalogo.SALINIDADE) and Gemeo.fresco(Catalogo.PH)
	var be := Catalogo.bem_estar(t, o2, sal, ph)  
	_bem_estar_lbl.text = ("Bem-estar Tilápia: %d%%" % int(round(be * 100.0))) if tem_sensores else "Bem-estar: sem dados atuais"  
	_bem_estar_lbl.add_theme_color_override("font_color", (COR_OK if be >= 0.7 else (COR_ALERTA if be >= 0.4 else COR_ERRO)) if tem_sensores else COR_SUAVE)  
	for id in _cartoes:  
		var s := Gemeo.idade(id)  
		_cartoes[id]["idade"].text = "—" if s == INF else "há %d s" % int(s)  
	_cartoes[Catalogo.TEMP]["valor"].text = ("%s °C" % Catalogo.fmt(t, 1)) if Gemeo.fresco(Catalogo.TEMP) else "—"
	_cartoes[Catalogo.TEMP]["sub"].text = "Faixa ideal tilápia: 26,0 a 30,0 °C"
	_cartoes[Catalogo.OXIGENIO]["valor"].text = ("%s mg/L" % Catalogo.fmt(o2, 2)) if Gemeo.fresco(Catalogo.OXIGENIO) else "—"
	_cartoes[Catalogo.OXIGENIO]["sub"].text = ("Saturação teórica: %s mg/L" % Catalogo.fmt(Catalogo.o2_saturacao(t, sal), 2)) if tem_sensores else "Sem dados atuais"
	_cartoes[Catalogo.SALINIDADE]["valor"].text = ("%s ppt" % Catalogo.fmt(sal, 1)) if Gemeo.fresco(Catalogo.SALINIDADE) else "—"
	_cartoes[Catalogo.SALINIDADE]["sub"].text = ("Água doce / baixa salinidade" if sal <= 5.0 else "Salobra") if Gemeo.fresco(Catalogo.SALINIDADE) else "Sem dados atuais"
	_cartoes[Catalogo.PH]["valor"].text = Catalogo.fmt(ph, 2) if Gemeo.fresco(Catalogo.PH) else "—"
	_cartoes[Catalogo.PH]["sub"].text = "Faixa ideal: 6,50 a 8,00"
	for a in Catalogo.ATUADORES:  
		var id: String = a["entidade"]  
		var est := Gemeo.estado_conhecido(id)  
		var c: Dictionary = _cartoes[id]  
		c["valor"].text = a["on"].to_upper() if est == "ON" else (a["off"].to_upper() if est == "OFF" else "—")
		c["valor"].add_theme_color_override("font_color", COR_ON if est == "ON" else (COR_SUAVE if est == "" else Color(0.88, 0.92, 0.96)))
		var modo := "MANUAL" if Gemeo.manual.get(id, false) else "Automático"
		var confirmado := Gemeo.confirmacao_comando(id)
		c["sub"].text = modo + " · " + ("estado sem timestamp da origem" if est != "" and not Gemeo.tem_timestamp(id) else ("estado não observado / expirado" if est == "" else "valor observado pelo Twin (não prova execução física)"))
		if not confirmado.is_empty(): c["sub"].text += "\nÚltimo comando: " + confirmado + " (não confirma execução)"
		c["auto"].visible = Gemeo.manual.get(id, false)  
	_atualizar_detalhe()  
	_atualizar_graficos()  
	_atualizar_modelo()  
	_atualizar_plataforma()  
func _serie(id: String, atr: String) -> Array:  
	return Gemeo.series.get(id + "|" + atr, [])  

func _regra_operacao(_tipo: String, _id: String) -> void:
	_editor.visible = false
	_btn_nova_regra.disabled = false
func _atualizar_graficos() -> void:
	if _graficos.is_empty(): return
	var agora_s := Gemeo.agora()
	var inicio := agora_s - Config.janela_minutos * 60.0
	for chave in ["o2", "temp", "ph_sal", "atuadores"]:
		_graficos[chave].t0 = inicio
		_graficos[chave].t1 = agora_s
	var o2 = _graficos["o2"]
	o2.series = [{"nome":"O2", "cor":Color("#4dabf7"), "pontos":_serie(Catalogo.OXIGENIO, "oxygenLevel")}, {"nome":"Previsão", "cor":Color("#ffd43b"), "pontos":Gemeo.series.get("modelo|oxygenLevel", [])}]
	o2.referencias = [{"y":Catalogo.O2_CRITICO, "cor":Color("#ff8787")}, {"y":Catalogo.O2_IDEAL, "cor":Color("#69db7c")}]
	_graficos["temp"].series = [{"nome":"Temp", "cor":Color("#ffa94d"), "pontos":_serie(Catalogo.TEMP, "waterTemperature")}]
	_graficos["ph_sal"].series = [{"nome":"pH", "cor":Color("#69db7c"), "pontos":_serie(Catalogo.PH, "phLevel")}, {"nome":"Sal", "cor":Color("#9775fa"), "pontos":_serie(Catalogo.SALINIDADE, "salinityLevel")}]
	_graficos["atuadores"].series = [
		{"nome":"Alimentador", "cor":Color("#69db7c"), "pontos":_serie(Catalogo.ALIMENTADOR, "state")},
		{"nome":"Bomba", "cor":Color("#4dabf7"), "pontos":_serie(Catalogo.BOMBA, "state")},
		{"nome":"Aerador", "cor":Color("#63e6be"), "pontos":_serie(Catalogo.AERADOR, "state")}
	]
	for chave in ["o2", "temp", "ph_sal", "atuadores"]: _graficos[chave].queue_redraw()
func _atualizar_modelo() -> void:
	if _modelo_txt == null: return
	if not Modelo.pronto:
		_modelo_txt.text = "Modelo preditivo aguardando as quatro medidas da estação.\nSimulação local apenas visual, sem controle físico."
		return
	var nomes := ["aerador", "bomba", "alimentador"]
	var cenario := {}
	for i in _cenario.size():
		if _cenario[i].selected > 0: cenario[nomes[i]] = _cenario[i].selected == 1
	var previsao: Array = Modelo.prever(60.0, cenario)
	if previsao.is_empty(): return
	var ultimo: Array = previsao[-1]
	_modelo_txt.text = "Oxigênio: %.2f mg/L | previsto: %.2f | resíduo: %.2f\nCenário local em 60 min: %.1f °C, %.2f mg/L, %.2f ppt, pH %.2f\nHipóteses demonstrativas (50 m³), sem ação nos dispositivos." % [Modelo.medido_o2, Modelo.previsto_o2, Modelo.residuo_o2, ultimo[1], ultimo[2], ultimo[3], ultimo[4]]
	var pontos_o2 := []
	var pontos_temp := []
	for item in previsao:
		pontos_o2.append([item[0], item[2]])
		pontos_temp.append([item[0], item[1]])
	var g1 = _graficos["prev_o2"]
	var g2 = _graficos["prev_t"]
	for g in [g1, g2]:
		g.t0 = 0.0
		g.t1 = 60.0
	g1.series = [{"nome":"O2 simulado", "cor":Color("#4dabf7"), "pontos":pontos_o2}]
	g2.series = [{"nome":"Temp simulada", "cor":Color("#ffa94d"), "pontos":pontos_temp}]
	g1.queue_redraw()
	g2.queue_redraw()
func _atualizar_plataforma() -> void:
	if _plataforma == null: return
	_plataforma.text = "[b]Integração:[/b] Godot → Digital Twin Python → Orion → IoT Agent → MQTT → ESP32 Motor Commander → atuadores\n"
	_plataforma.text += "Python API: %s\nEstado da API: %s\nRespostas: %d | Erros: %d\n" % [Config.digital_twin_url, "conectada" if Orion.ok["python"] else "indisponível", Orion.respostas["python"], Orion.erros]
	if not Orion.ultimo_erro.is_empty(): _plataforma.text += "Último erro: %s\n" % Orion.ultimo_erro
	_plataforma.text += "Regras: %d | Ativas: %d\nControle manual: override com duração %d s. Aceite Orion não prova execução física.\nModelo: exibição local, sem autoridade de comando." % [Regras.ordem.size(), Regras.quantas_ativas(), Config.manual_segundos]
