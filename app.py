import datetime
import json
import os
import re
import streamlit as st

st.set_page_config(page_title="Control de Rutas", layout="centered")

st.title("📦 Control de rutas")

DB_FILE = "rutas_db.json"


def cargar_base_datos():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                datos = json.load(f)
                for fecha, rutas in datos.items():
                    for r_name, r_data in rutas.items():
                        if "parada_idx" not in r_data:
                            r_data["parada_idx"] = 0
                        if "faltantes" not in r_data:
                            r_data["faltantes"] = []
                        if "veces_controlada" not in r_data:
                            r_data["veces_controlada"] = 0
                        if "id_ruta" not in r_data:
                            r_data["id_ruta"] = ""
                        if "total_paquetes_ruta" not in r_data:
                            r_data["total_paquetes_ruta"] = sum(
                                int(p.get("paquetes", 1) or 1)
                                for p in r_data.get("paradas", [])
                            )
                        for p in r_data.get("paradas", []):
                            if "contactos" not in p:
                                p["contactos"] = []
                            if "zona" not in p:
                                p["zona"] = ""
                            if "tipo" not in p:
                                p["tipo"] = ""
                return datos
        except Exception:
            return {}
    return {}


def guardar_base_datos(datos):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=4)


if "rutas_por_fecha" not in st.session_state:
    st.session_state.rutas_por_fecha = cargar_base_datos()

if "ruta_seleccionada" not in st.session_state:
    st.session_state.ruta_seleccionada = None
if "fecha_activa_control" not in st.session_state:
    st.session_state.fecha_activa_control = None
if "admin_logueado" not in st.session_state:
    st.session_state.admin_logueado = False
if "mensaje_contacto" not in st.session_state:
    st.session_state.mensaje_contacto = None


def clave_orden_natural(nombre_ruta):
    partes = re.findall(r"(\d+|\D+)", nombre_ruta)
    return [int(p) if p.isdigit() else p.lower() for p in partes]


def normalizar_texto(txt):
    txt = (txt or "").lower()
    txt = re.sub(
        r"\b(calle|avenida|av\.?|pasaje|pje\.?|barrio|b°|villa\s+dolores?)\b",
        " ",
        txt,
    )
    txt = re.sub(r"[^a-z0-9\s]", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def procesar_texto_completo(texto_crudo):
    match_nombre = re.search(r"\b([A-Z]{1,3}\d+_[A-Za-z0-9]+)\b", texto_crudo)
    if not match_nombre:
        match_nombre = re.search(
            r"(?:Ruta\s+)?([FKMHI]\d+_[A-Za-z0-9]+)", texto_crudo, re.IGNORECASE
        )
    nombre_ruta = match_nombre.group(1).upper() if match_nombre else "RUTA_NUEVA"

    match_id_ruta = re.search(
        r"ID\s+de\s+la\s+ruta:\s*(\d+)", texto_crudo, re.IGNORECASE
    )
    id_ruta = match_id_ruta.group(1) if match_id_ruta else ""

    # Lee "Paquetes" del encabezado de la ruta si está presente
    total_paquetes_encabezado = 0
    match_tot_paq = re.search(
        r"(?:^|\n)\s*Paquetes\s*(?:\n+\s*)?(\d+)\s*(?:\n|$)",
        texto_crudo,
        re.IGNORECASE,
    )
    if match_tot_paq:
        total_paquetes_encabezado = int(match_tot_paq.group(1))

    paradas = []
    lineas = [l.strip() for l in texto_crudo.split("\n") if l.strip()]

    inicio_idx = 0
    for idx_l, l in enumerate(lineas):
        if l.lower() == "resumen de ruta":
            inicio_idx = idx_l + 1
            break

    zona_actual = ""
    i = inicio_idx
    nro_esperado = 1

    while i < len(lineas):
        linea = lineas[i]

        match_zona = re.match(r"^(ZONA\s+\d+)$", linea, re.IGNORECASE)
        if match_zona:
            zona_actual = match_zona.group(1).upper()
            i += 1
            continue

        if linea.isdigit() and int(linea) == nro_esperado:
            nro = int(linea)
            direccion = ""
            tipo_punto = ""
            paquetes = 1
            contactos_iniciales = []

            j = i + 1
            while j < len(lineas):
                siguiente = lineas[j]

                if siguiente.isdigit() and int(siguiente) == nro_esperado + 1:
                    break
                if re.match(r"^ZONA\s+\d+$", siguiente, re.IGNORECASE):
                    break
                if siguiente.lower().startswith("capas de mapa"):
                    break

                if re.match(r"^\d+\s+paradas?$", siguiente, re.IGNORECASE) or re.search(
                    r"\d{1,2}:\d{2}\s+a\s+\d{1,2}:\d{2}", siguiente
                ):
                    j += 1
                    continue

                if siguiente.startswith("Etiqueta:") or "punto" in siguiente.lower():
                    j += 1
                    continue

                match_paq = re.search(r"(\d+)\s+paquete", siguiente, re.IGNORECASE)
                if match_paq:
                    paquetes = int(match_paq.group(1))
                    j += 1
                    continue

                match_id_hash = re.fullmatch(r"#(\d{7,18})", siguiente)
                if match_id_hash:
                    id_detectado = match_id_hash.group(1)
                    if not any(c.get("id") == id_detectado for c in contactos_iniciales):
                        contactos_iniciales.append({
                            "id": id_detectado,
                            "nombre": "",
                            "telefono": "",
                            "direccion": direccion,
                        })
                    j += 1
                    continue

                if re.search(
                    r"\b(residencial|residenciales|comercial|comerciales)\b",
                    siguiente,
                    re.IGNORECASE,
                ):
                    tipo_punto = siguiente
                    j += 1
                    continue

                if not direccion and any(c.isalpha() for c in siguiente):
                    direccion = siguiente

                j += 1

            if direccion:
                for c in contactos_iniciales:
                    if not c.get("direccion"):
                        c["direccion"] = direccion
                paradas.append({
                    "nro": nro,
                    "dir": direccion,
                    "tipo": tipo_punto,
                    "paquetes": paquetes,
                    "zona": zona_actual,
                    "contactos": contactos_iniciales,
                })
                nro_esperado += 1
                i = j - 1

        i += 1

    suma_paradas = sum(int(p.get("paquetes", 1) or 1) for p in paradas)
    total_paquetes = (
        total_paquetes_encabezado if total_paquetes_encabezado > 0 else suma_paradas
    )

    return nombre_ruta, id_ruta, total_paquetes, paradas


def parsear_detalle_paquete(texto_detalle):
    lineas = [l.strip() for l in (texto_detalle or "").split("\n") if l.strip()]
    registros = []

    id_actual = ""
    nombre_actual = ""
    telefono_actual = ""
    calle_actual = ""
    numero_actual = ""
    mas_datos_actual = ""

    etiquetas_corte = {
        "id envío",
        "id envio",
        "estado",
        "origen",
        "promesa de entrega",
        "historial de procesos del sc",
        "datos del comprador",
        "nombre y apellido",
        "teléfono",
        "telefono",
        "dirección de entrega",
        "direccion de entrega",
        "calle",
        "número",
        "numero",
        "cp",
        "ciudad",
        "provincia",
        "más datos",
        "mas datos",
        "referencias (opcional)",
        "tipo de domicilio",
        "datos del paquete",
        "historial del paquete",
        "actualizaciones de estado",
    }

    def es_id_valido(val):
        return bool(re.fullmatch(r"\d{8,18}", (val or "").strip()))

    def guardar_bloque():
        nonlocal id_actual, nombre_actual, telefono_actual, calle_actual, numero_actual, mas_datos_actual
        dir_armada = (
            mas_datos_actual
            or " ".join([x for x in [calle_actual, numero_actual] if x]).strip()
        )
        if es_id_valido(id_actual) or nombre_actual or telefono_actual:
            registros.append({
                "id": id_actual if es_id_valido(id_actual) else "",
                "nombre": nombre_actual,
                "telefono": telefono_actual,
                "direccion": dir_armada,
            })
        id_actual = ""
        nombre_actual = ""
        telefono_actual = ""
        calle_actual = ""
        numero_actual = ""
        mas_datos_actual = ""

    i = 0
    while i < len(lineas):
        actual = lineas[i]
        actual_low = actual.lower()
        siguiente = lineas[i + 1] if i + 1 < len(lineas) else ""
        siguiente_es_etiqueta = siguiente.lower() in etiquetas_corte

        if actual_low in ("id envío", "id envio"):
            if es_id_valido(id_actual) or nombre_actual or telefono_actual:
                guardar_bloque()
            if siguiente and not siguiente_es_etiqueta and es_id_valido(siguiente):
                id_actual = siguiente
                i += 2
                continue

        elif actual_low == "nombre y apellido":
            if siguiente and not siguiente_es_etiqueta:
                nombre_actual = siguiente
                i += 2
                continue

        elif actual_low in ("teléfono", "telefono"):
            if siguiente and not siguiente_es_etiqueta:
                telefono_actual = siguiente
                i += 2
                continue

        elif actual_low == "calle":
            if siguiente and not siguiente_es_etiqueta:
                calle_actual = siguiente
                i += 2
                continue

        elif actual_low in ("número", "numero"):
            if siguiente and not siguiente_es_etiqueta:
                numero_actual = siguiente
                i += 2
                continue

        elif actual_low in ("más datos", "mas datos"):
            if siguiente and not siguiente_es_etiqueta and not siguiente.lower().startswith("ver en google maps"):
                mas_datos_actual = siguiente
                i += 2
                continue

        i += 1

    guardar_bloque()
    return registros


def contar_ids_cargados_ruta(ruta_data):
    ids_vistos = set()
    sin_id_con_datos = 0
    for p in ruta_data.get("paradas", []):
        for c in p.get("contactos", []):
            cid = (c.get("id") or "").strip()
            if cid:
                ids_vistos.add(cid)
            elif (c.get("nombre") or "").strip() or (c.get("telefono") or "").strip():
                sin_id_con_datos += 1
    return len(ids_vistos) + sin_id_con_datos


# --- MENÚ LATERAL SEGURO ---
st.sidebar.subheader("🔒 Acceso al Sistema")
modo_app = st.sidebar.radio(
    "Seleccionar Vista:", ["👷‍♂️ Panel de Operadores", "⚙️ Carga (Admin)"]
)

st.sidebar.write("---")
st.sidebar.subheader("📅 Fecha de Operación")
fecha_hoy = datetime.date.today()
fecha_seleccionada = st.sidebar.date_input(
    "Seleccionar Día", value=fecha_hoy, key="selector_fecha_global"
)
fecha_str = str(fecha_seleccionada)

if fecha_str not in st.session_state.rutas_por_fecha:
    st.session_state.rutas_por_fecha[fecha_str] = {}

rutas_dia_actual = st.session_state.rutas_por_fecha[fecha_str]

# --- VISTA 1: ZONA DE CARGA (ADMIN) ---
if modo_app == "⚙️ Carga (Admin)":
    st.subheader("🔐 Área de Administración de Rutas")
    PIN_SECRETO = "2026"

    if not st.session_state.admin_logueado:
        pin_ingresado = st.text_input(
            "Ingresá el PIN de Administrador para desbloquear la carga:",
            type="password",
        )
        if st.button("Ingresar", type="primary"):
            if pin_ingresado == PIN_SECRETO:
                st.session_state.admin_logueado = True
                st.rerun()
            else:
                st.error("PIN incorrecto.")
    else:
        st.success("🔓 Modo Administrador Activo")
        if st.button("Cerrar sesión de Admin"):
            st.session_state.admin_logueado = False
            st.rerun()

        if st.session_state.mensaje_contacto:
            st.info(st.session_state.mensaje_contacto)

        st.write("---")
        st.subheader(f"📥 Cargar Ruta para el día: {fecha_str}")

        st.markdown("##### 📊 Control Visual de Rutas Cargadas:")
        if rutas_dia_actual:
            cols_resumen = st.columns(4)
            idx_col = 0
            rutas_ordenadas_keys = sorted(
                rutas_dia_actual.keys(), key=clave_orden_natural
            )
            for r_name in rutas_ordenadas_keys:
                r_info = rutas_dia_actual[r_name]
                est = r_info["estado"]
                veces = r_info.get("veces_controlada", 0)
                if est == "Disponible":
                    icon = "🟢"
                elif est == "En Control":
                    icon = "🟡"
                else:
                    icon = f"✅ ({veces})"

                with cols_resumen[idx_col % 4]:
                    st.markdown(f"`{r_name}` {icon}")
                idx_col += 1
        else:
            st.info("Todavía no hay rutas cargadas para esta fecha.")
        st.write("---")

        # --- GESTIÓN, REINICIO Y BORRADO DE RUTAS ---
        if rutas_dia_actual:
            with st.expander("🛠️ Administrar / Reiniciar / Borrar rutas"):
                for r_name in list(rutas_dia_actual.keys()):
                    col_g1, col_g2, col_g3 = st.columns([2, 1, 1])
                    with col_g1:
                        est_actual = rutas_dia_actual[r_name]["estado"]
                        prog_actual = rutas_dia_actual[r_name]["parada_idx"]
                        total_p = len(rutas_dia_actual[r_name]["paradas"])
                        id_r = rutas_dia_actual[r_name].get("id_ruta", "")
                        etiqueta_id = f" [ID {id_r}]" if id_r else ""
                        st.write(
                            f"**{r_name}**{etiqueta_id} ({total_p} paradas) — *{est_actual}*"
                            f" {f'({prog_actual}/{total_p})' if prog_actual > 0 else ''}"
                        )
                    with col_g2:
                        if st.button("🔄 Reiniciar", key=f"reset_admin_{r_name}"):
                            rutas_dia_actual[r_name]["parada_idx"] = 0
                            rutas_dia_actual[r_name]["estado"] = "Disponible"
                            rutas_dia_actual[r_name]["faltantes"] = []
                            rutas_dia_actual[r_name]["veces_controlada"] = 0
                            guardar_base_datos(st.session_state.rutas_por_fecha)
                            st.session_state.mensaje_contacto = (
                                f"🔄 Ruta {r_name} reiniciada a cero."
                            )
                            st.rerun()
                    with col_g3:
                        if st.button("🗑️ Eliminar", key=f"del_admin_{r_name}"):
                            del rutas_dia_actual[r_name]
                            guardar_base_datos(st.session_state.rutas_por_fecha)
                            st.session_state.mensaje_contacto = (
                                f"🗑️ Ruta {r_name} eliminada correctamente."
                            )
                            st.rerun()

            # --- CARGAR DETALLE DE PAQUETE (ID + NOMBRE + TELÉFONO) CON CUPO ---
            with st.expander("🔗 Cargar ID y Datos del Paquete en la Ruta"):
                ruta_vincular = st.selectbox(
                    "Seleccioná la ruta:",
                    options=sorted(rutas_dia_actual.keys(), key=clave_orden_natural),
                    key="sel_ruta_contactos",
                )
                ruta_obj = rutas_dia_actual[ruta_vincular]
                paradas_obj = ruta_obj.get("paradas", [])
                cupo_paquetes = int(
                    ruta_obj.get("total_paquetes_ruta")
                    or sum(int(p.get("paquetes", 1) or 1) for p in paradas_obj)
                    or len(paradas_obj)
                )
                cargados_actuales = contar_ids_cargados_ruta(ruta_obj)

                st.caption(
                    f"Paquetes/IDs cargados en {ruta_vincular}: **{cargados_actuales} / {cupo_paquetes}**"
                )

                texto_contactos = st.text_area(
                    "Pegá aquí el texto del detalle del paquete (ID Envío, Nombre y apellido, Teléfono):",
                    height=180,
                    key="txt_contactos_pegados",
                )

                if st.button("Guardar ID y Contacto", key="btn_guardar_contactos"):
                    registros = parsear_detalle_paquete(texto_contactos)
                    if not registros:
                        st.session_state.mensaje_contacto = (
                            "⚠️ No se detectaron datos válidos (ID Envío, Nombre y apellido o Teléfono)."
                        )
                        st.rerun()
                    else:
                        ids_ya_en_ruta = {
                            (c.get("id") or "").strip()
                            for p in paradas_obj
                            for c in p.get("contactos", [])
                            if (c.get("id") or "").strip()
                        }

                        nuevos_agregados = 0
                        actualizados = 0
                        ignorados_por_cupo = 0

                        for reg in registros:
                            reg_id = (reg.get("id") or "").strip()
                            dir_norm_reg = normalizar_texto(reg.get("direccion", ""))
                            parada_match = None

                            if dir_norm_reg:
                                for p in paradas_obj:
                                    dir_norm_p = normalizar_texto(p.get("dir", ""))
                                    if dir_norm_p and (
                                        dir_norm_reg in dir_norm_p
                                        or dir_norm_p in dir_norm_reg
                                    ):
                                        parada_match = p
                                        break

                            if parada_match is None and paradas_obj:
                                for p in paradas_obj:
                                    cupo_p = int(p.get("paquetes", 1) or 1)
                                    if len(p.get("contactos", [])) < cupo_p:
                                        parada_match = p
                                        break
                                if parada_match is None:
                                    parada_match = paradas_obj[0]

                            if parada_match is not None:
                                if not reg.get("direccion"):
                                    reg["direccion"] = parada_match.get("dir", "")
                                contactos_p = parada_match.setdefault("contactos", [])
                                existente = next(
                                    (
                                        c
                                        for c in contactos_p
                                        if reg_id and (c.get("id") or "").strip() == reg_id
                                    ),
                                    None,
                                )

                                if existente:
                                    if reg.get("nombre"):
                                        existente["nombre"] = reg["nombre"]
                                    if reg.get("telefono"):
                                        existente["telefono"] = reg["telefono"]
                                    if reg.get("direccion"):
                                        existente["direccion"] = reg["direccion"]
                                    actualizados += 1
                                else:
                                    total_actual_con_nuevos = (
                                        contar_ids_cargados_ruta(ruta_obj)
                                        + nuevos_agregados
                                    )
                                    if total_actual_con_nuevos >= cupo_paquetes:
                                        ignorados_por_cupo += 1
                                        continue
                                    contactos_p.append(reg)
                                    if reg_id:
                                        ids_ya_en_ruta.add(reg_id)
                                    nuevos_agregados += 1

                        guardar_base_datos(st.session_state.rutas_por_fecha)
                        total_final = contar_ids_cargados_ruta(ruta_obj)
                        extra_cupo = (
                            f" ({ignorados_por_cupo} omitido(s) por alcanzar el cupo de {cupo_paquetes})"
                            if ignorados_por_cupo > 0
                            else ""
                        )
                        st.session_state.mensaje_contacto = (
                            f"✅ Guardado en {ruta_vincular} — Paquetes/IDs cargados: "
                            f"**{total_final} / {cupo_paquetes}** "
                            f"(nuevos: {nuevos_agregados}, actualizados: {actualizados}){extra_cupo}."
                        )
                        st.rerun()
            st.write("---")

        # --- FORMULARIO DE CARGA CON AUTOLIMPIEZA ---
        with st.form("form_carga_ruta", clear_on_submit=True):
            texto_pegado = st.text_area(
                "Pegá el texto completo de la plataforma aquí:", height=220
            )
            submit_btn = st.form_submit_button(
                "Procesar y Publicar Ruta", type="primary"
            )

        if submit_btn:
            if texto_pegado:
                (
                    nombre_detectado,
                    id_ruta_detectado,
                    total_paquetes_detectados,
                    paradas_extraidas,
                ) = procesar_texto_completo(texto_pegado)

                if paradas_extraidas:
                    if nombre_detectado in rutas_dia_actual:
                        st.error(
                            f"⚠️ ¡Atención! La ruta **{nombre_detectado}** ya se encuentra"
                            f" cargada para la fecha {fecha_str}. Usá 'Eliminar' arriba"
                            " para reemplazarla."
                        )
                    else:
                        rutas_dia_actual[nombre_detectado] = {
                            "id_ruta": id_ruta_detectado,
                            "total_paquetes_ruta": total_paquetes_detectados,
                            "estado": "Disponible",
                            "paradas": paradas_extraidas,
                            "parada_idx": 0,
                            "faltantes": [],
                            "veces_controlada": 0,
                        }
                        guardar_base_datos(st.session_state.rutas_por_fecha)
                        st.session_state.mensaje_contacto = (
                            f"✅ Ruta **{nombre_detectado}** guardada con "
                            f"{len(paradas_extraidas)} paradas y {total_paquetes_detectados} paquetes."
                        )
                        st.rerun()
                else:
                    st.error(
                        "No se pudieron extraer las paradas. Verificá el formato del texto."
                    )
            else:
                st.warning("Por favor pegá el texto de la ruta.")

# --- VISTA 2: PANEL DE OPERADORES ---
else:
    if st.session_state.ruta_seleccionada is None:
        st.subheader(f"🔍 Rutas Disponibles para Controlar ({fecha_str}):")

        if not rutas_dia_actual:
            st.warning(
                f"⚠️ No hay rutas cargadas para la fecha {fecha_str} todavía."
            )
        else:
            rutas_ordenadas_keys = sorted(
                rutas_dia_actual.keys(), key=clave_orden_natural
            )
            for nombre_ruta in rutas_ordenadas_keys:
                data = rutas_dia_actual[nombre_ruta]
                col1, col2, col3 = st.columns([2, 1, 1])

                estado = data.get("estado", "Disponible")
                veces = data.get("veces_controlada", 0)
                progreso_actual = data.get("parada_idx", 0)
                total_paradas = len(data.get("paradas", []))

                with col1:
                    st.write(
                        f"**{nombre_ruta}** — *{total_paradas} paradas*"
                        f" {f'(Progreso: {progreso_actual}/{total_paradas})' if progreso_actual > 0 and estado == 'En Control' else ''}"
                    )
                with col2:
                    if estado == "Disponible":
                        st.markdown("🟢 **Disponible**")
                    elif estado == "En Control":
                        st.markdown("🟡 **En Proceso**")
                    else:
                        st.markdown(f"✅ **Finalizada** ({veces} 🔄)")

                with col3:
                    if estado == "Disponible":
                        texto_boton = "Tomar Ruta"
                    elif estado == "En Control":
                        texto_boton = "Continuar 🟡"
                    else:
                        texto_boton = "Recontrolar 🔄"

                    if st.button(
                        texto_boton,
                        key=f"btn_{fecha_str}_{nombre_ruta}",
                        use_container_width=True,
                    ):
                        if estado == "Finalizada":
                            data["parada_idx"] = 0
                            data["faltantes"] = []
                        data["estado"] = "En Control"
                        guardar_base_datos(st.session_state.rutas_por_fecha)
                        st.session_state.ruta_seleccionada = nombre_ruta
                        st.session_state.fecha_activa_control = fecha_str
                        st.rerun()

    # --- CONTROL PASO A PASO DEL OPERADOR ---
    else:
        fecha_activa = st.session_state.fecha_activa_control
        ruta_activa = st.session_state.ruta_seleccionada
        datos_ruta = st.session_state.rutas_por_fecha[fecha_activa][ruta_activa]
        paradas = datos_ruta.get("paradas", [])
        idx = datos_ruta.get("parada_idx", 0)

        id_ruta_txt = datos_ruta.get("id_ruta", "")
        sufijo_id = f" · ID `{id_ruta_txt}`" if id_ruta_txt else ""
        st.markdown(f"### 🚚 Controlando: `{ruta_activa}`{sufijo_id} ({fecha_activa})")

        if idx < len(paradas):
            parada = paradas[idx]

            st.progress((idx) / len(paradas))
            st.write(f"Progreso de descarga: Parada {idx + 1} de {len(paradas)}")

            st.markdown(f"#### Parada N° {parada['nro']}")
            if parada.get("zona"):
                st.caption(f"📍 {parada['zona']}")

            st.info(f"**Dirección de entrega:** {parada['dir']}")
            st.warning(f"**Paquetes:** {parada['paquetes']}")

            contactos_parada = parada.get("contactos", [])
            if contactos_parada:
                st.markdown("**Datos de paquete y contacto:**")
                for c in contactos_parada:
                    id_p = c.get("id") or "-"
                    nom_p = c.get("nombre") or "-"
                    tel_p = c.get("telefono") or "-"
                    st.write(
                        f"• **ID:** `{id_p}` | **Cliente:** {nom_p} | **Tel:** {tel_p}"
                    )
            else:
                st.caption("Sin ID / datos de contacto vinculados todavía para esta parada.")

            col1, col2, col3 = st.columns(3)

            with col1:
                if st.button(
                    "⬅️ Anterior",
                    disabled=(idx == 0),
                    use_container_width=True,
                ):
                    if idx > 0:
                        datos_ruta["parada_idx"] -= 1
                        guardar_base_datos(st.session_state.rutas_por_fecha)
                        st.rerun()

            with col2:
                if st.button(
                    "✔ Todo OK / Siguiente", type="primary", use_container_width=True
                ):
                    datos_ruta["parada_idx"] += 1
                    guardar_base_datos(st.session_state.rutas_por_fecha)
                    st.rerun()

            with col3:
                if st.button(
                    "⚠️ Falta Paquete", type="secondary", use_container_width=True
                ):
                    if parada["nro"] not in datos_ruta.get("faltantes", []):
                        datos_ruta.setdefault("faltantes", []).append(parada["nro"])
                    datos_ruta["parada_idx"] += 1
                    guardar_base_datos(st.session_state.rutas_por_fecha)
                    st.rerun()

            st.write("---")
            if st.button("❌ Guardar y Salir (Continuar luego)"):
                guardar_base_datos(st.session_state.rutas_por_fecha)
                st.session_state.ruta_seleccionada = None
                st.rerun()

        else:
            st.success("✅ Ruta controlada y finalizada con éxito.")
            faltantes_fin = datos_ruta.get("faltantes", [])
            if faltantes_fin:
                st.error(f"Faltantes registrados en paradas: {faltantes_fin}")
            else:
                st.info("Sin faltantes registrados en esta ejecución.")

            datos_ruta["estado"] = "Finalizada"
            datos_ruta["veces_controlada"] = (
                datos_ruta.get("veces_controlada", 0) + 1
            )
            guardar_base_datos(st.session_state.rutas_por_fecha)

            if st.button("Volver al listado general de rutas", type="primary"):
                st.session_state.ruta_seleccionada = None
                st.rerun()
