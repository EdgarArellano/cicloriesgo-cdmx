from flask import Flask, render_template, redirect, url_for, jsonify, request, abort, send_from_directory
import os
import sqlite3
import time
import hashlib
import math
import json
import html
import urllib.request
import uuid
from PIL import Image

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')

base_dir = os.path.dirname(os.path.abspath(__file__))
public_dir = os.path.join(base_dir, 'public')

app = Flask(__name__, 
            template_folder=os.path.join(public_dir, 'templates'),
            static_folder=os.path.join(public_dir, 'static'))

app.config['MAX_CONTENT_LENGTH'] = 15 * 1024 * 1024  # Máximo 15 MB (hasta 3 fotos de 5 MB)
UPLOAD_FOLDER = os.path.join(public_dir, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
EXTENSIONES_IMAGEN = {'jpg', 'jpeg', 'png', 'webp'}

def guardar_imagen_evidencia(archivo):
    if not archivo or not archivo.filename:
        return None
    ext = archivo.filename.rsplit('.', 1)[-1].lower() if '.' in archivo.filename else ''
    if ext not in EXTENSIONES_IMAGEN:
        return None
    try:
        img = Image.open(archivo.stream)
        img.verify()
        archivo.stream.seek(0)
        img = Image.open(archivo.stream).convert('RGB')
        img.thumbnail((1280, 1280))
        nombre_final = f"{uuid.uuid4().hex}.jpg"
        ruta_destino = os.path.join(UPLOAD_FOLDER, nombre_final)
        img.save(ruta_destino, format='JPEG', quality=82, optimize=True)
        return nombre_final
    except Exception:
        return None

def guardar_evidencias_multiples(archivos, max_fotos=3):
    guardadas = []
    for archivo in archivos[:max_fotos]:
        nombre = guardar_imagen_evidencia(archivo)
        if nombre:
            guardadas.append(nombre)
    return json.dumps(guardadas) if guardadas else None

def obtener_urls_imagenes(valor_db):
    if not valor_db or not str(valor_db).strip():
        return []
    texto = str(valor_db).strip()
    if texto.startswith('['):
        try:
            nombres = json.loads(texto)
            return [f"/static/uploads/{n}" for n in nombres if isinstance(n, str) and n.strip()]
        except Exception:
            return []
    return [f"/static/uploads/{texto}"]


EXTENSIONES_BLOQUEADAS = {
    ".db", ".sqlite", ".sqlite3", ".sql",
    ".py", ".pyc", ".env", ".log", ".bak", ".sh", ".git"
}

@app.before_request
def bloquear_archivos_sensibles():
    ruta = request.path.lower()
    segmentos = [s for s in ruta.split("/") if s]

    # Bloquear cualquier ruta con segmentos ocultos (/.env, /.git/config)
    if any(seg.startswith(".") for seg in segmentos):
        abort(404)

    # Bloquear extensiones sensibles
    _, ext = os.path.splitext(ruta)
    if ext in EXTENSIONES_BLOQUEADAS:
        abort(404)

DB_PATH = '/home/dh_xgqwz8/cicloriesgo.dreamhosters.com.mx/siniestros.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def asegurar_columna_publicacion(conn):
    try:
        conn.execute('ALTER TABLE siniestros_bici ADD COLUMN fecha_publicacion TEXT')
        conn.commit()
    except sqlite3.OperationalError:
        pass

def inicializar_tablas_sociales(conn):
    conn.execute('''
        CREATE TABLE IF NOT EXISTS likes_siniestros (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            siniestro_id INTEGER NOT NULL,
            client_id TEXT NOT NULL,
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(siniestro_id, client_id)
        )
    ''')
    conn.execute('''
        CREATE TABLE IF NOT EXISTS comentarios_hilo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            siniestro_id INTEGER NOT NULL,
            parent_id INTEGER,
            alias TEXT NOT NULL,
            mensaje TEXT NOT NULL,
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

def es_spam_o_limite(ip_cliente, form_ts):
    if request.form.get('website_url', '').strip() != '':
        return True

    try:
        transcurrido = time.time() - float(form_ts)
        if transcurrido < 3.0 or transcurrido > 86400:
            return True
    except (ValueError, TypeError):
        return True

    ip_hash = hashlib.sha256(ip_cliente.encode('utf-8')).hexdigest()
    ahora = int(time.time())
    ventana = 600
    max_reportes = 3

    conn = get_db_connection()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS rate_limits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip_hash TEXT NOT NULL,
            timestamp INTEGER NOT NULL
        )
    ''')
    conn.execute('DELETE FROM rate_limits WHERE timestamp < ?', (ahora - ventana,))
    conteo = conn.execute(
        'SELECT COUNT(*) FROM rate_limits WHERE ip_hash = ?',
        (ip_hash,)
    ).fetchone()[0]

    if conteo >= max_reportes:
        conn.commit()
        conn.close()
        return True

    conn.execute('INSERT INTO rate_limits (ip_hash, timestamp) VALUES (?, ?)', (ip_hash, ahora))
    conn.commit()
    conn.close()
    return False

@app.route('/')
def index():
    return render_template('index.html', form_ts=int(time.time()))

@app.route('/reporte/<int:reporte_id>')
def ver_reporte_compartido(reporte_id):
    conn = get_db_connection()
    row = conn.execute('''
        SELECT id, latitud, longitud, tipo_siniestro, modelo_bici,
               alcaldia, colonia, comentarios, imagen_evidencia
        FROM siniestros_bici
        WHERE id = ?
    ''', (reporte_id,)).fetchone()
    conn.close()

    if not row:
        return redirect(url_for('index'))

    zona = ", ".join([z for z in [row['colonia'], row['alcaldia']] if z]).strip() or "CDMX"
    og_title = f"{row['tipo_siniestro']} en {zona} · Cicloriesgo"
    og_desc = (row['comentarios'] or f"Reporte ciclista ({row['modelo_bici']}) en {zona}.").strip()[:180]
    urls_imgs = obtener_urls_imagenes(row['imagen_evidencia'])
    base_url = request.host_url.rstrip('/')
    og_image = f"{base_url}{urls_imgs[0]}" if urls_imgs else f"{base_url}/static/img/logo.png"
    og_url = f"{base_url}/reporte/{reporte_id}"

    return render_template(
        'index.html',
        form_ts=int(time.time()),
        reporte_destacado_id=row['id'],
        og_title=og_title,
        og_desc=og_desc,
        og_image=og_image,
        og_url=og_url
    )

@app.route('/sw.js')
def service_worker():
    respuesta = send_from_directory(os.path.join(public_dir, 'static'), 'sw.js')
    respuesta.headers['Content-Type'] = 'application/javascript'
    respuesta.headers['Service-Worker-Allowed'] = '/'
    respuesta.headers['Cache-Control'] = 'no-cache'
    return respuesta

@app.route('/reportar', methods=['POST'])
def reportar():
    forwarded = request.headers.get('X-Forwarded-For', '')
    ip_cliente = forwarded.split(',')[0].strip() if forwarded else (request.remote_addr or '0.0.0.0')
    form_ts = request.form.get('form_ts')

    if es_spam_o_limite(ip_cliente, form_ts):
        return redirect(url_for('index'))

    tipo_siniestro = request.form.get('tipo_siniestro')
    if tipo_siniestro not in ('Robo', 'Intento de robo', 'Accidente'):
        return redirect(url_for('index'))

    try:
        latitud = float(request.form.get('latitud'))
        longitud = float(request.form.get('longitud'))
        if not (19.0 <= latitud <= 19.8 and -99.5 <= longitud <= -98.7):
            return redirect(url_for('index'))
    except (ValueError, TypeError):
        return redirect(url_for('index'))

    alcaldia = (request.form.get('alcaldia') or '')[:100]
    colonia = (request.form.get('colonia') or '')[:100]
    modelo_bici = (request.form.get('modelo_bici') or '').strip()[:100]
    if not modelo_bici:
        return redirect(url_for('index'))

    fecha_hora = request.form.get('fecha_hora')
    fecha_hora = fecha_hora.replace('T', ' ')[:20] if fecha_hora else None
    comentarios = (request.form.get('comentarios') or '').strip()[:600]
    
    valor_raw = request.form.get('valor')
    try:
        valor = float(valor_raw) if valor_raw and valor_raw.strip() != '' else None
        if valor is not None and (valor < 0 or valor > 500000):
            valor = None
    except ValueError:
        valor = None

    es_robo = tipo_siniestro in ('Robo', 'Intento de robo')
    metodo_robo = request.form.get('metodo_robo') if es_robo else None
    tipo_candado = request.form.get('tipo_candado') if es_robo else None
    if tipo_candado == 'Otro':
        candado_otro = (request.form.get('tipo_candado_otro') or '').strip()[:80]
        if candado_otro:
            tipo_candado = f"Otro: {candado_otro}"
    metodo_aseguramiento = request.form.get('metodo_aseguramiento') if es_robo else None
    
    tipo_accidente = request.form.get('tipo_accidente') if tipo_siniestro == 'Accidente' else None
    gravedad = request.form.get('gravedad') if tipo_siniestro == 'Accidente' else None
    nombre_imagen = guardar_evidencias_multiples(request.files.getlist('evidencia'), max_fotos=3)

    fecha_publicacion = time.strftime('%Y-%m-%d %H:%M')

    conn = get_db_connection()
    asegurar_columna_publicacion(conn)
    conn.execute('''
        INSERT INTO siniestros_bici (
            tipo_siniestro, latitud, longitud, modelo_bici, fecha_hora, fecha_publicacion,
            metodo_robo, tipo_candado, metodo_aseguramiento,
            tipo_accidente, gravedad, alcaldia, colonia, valor, comentarios, imagen_evidencia
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (tipo_siniestro, latitud, longitud, modelo_bici, fecha_hora, fecha_publicacion,
          metodo_robo, tipo_candado, metodo_aseguramiento,
          tipo_accidente, gravedad, alcaldia, colonia, valor, comentarios, nombre_imagen))
    conn.commit() 
    conn.close()

    notificar_geocercas_telegram(
        tipo_siniestro=tipo_siniestro,
        lat=latitud,
        lng=longitud,
        alcaldia=alcaldia,
        colonia=colonia,
        modelo_bici=modelo_bici,
        comentarios=comentarios
    )

    return redirect(url_for('index', reportado=1, lat=round(latitud, 6), lng=round(longitud, 6)))

@app.route('/api/siniestros')
def api_siniestros():
    conn = get_db_connection()
    asegurar_columna_publicacion(conn)
    inicializar_tablas_sociales(conn)
    siniestros = conn.execute('''
        SELECT s.id, s.latitud, s.longitud, s.tipo_siniestro, s.modelo_bici, s.fecha_hora, s.fecha_publicacion,
               s.tipo_candado, s.metodo_aseguramiento, s.tipo_accidente, s.gravedad,
               s.alcaldia, s.colonia, s.valor, s.comentarios, s.imagen_evidencia,
               (SELECT COUNT(*) FROM likes_siniestros l WHERE l.siniestro_id = s.id) AS total_likes,
               (SELECT COUNT(*) FROM comentarios_hilo c WHERE c.siniestro_id = s.id) AS total_comentarios
        FROM siniestros_bici s
    ''').fetchall()
    conn.close()
    
    data = [{
        'id': row['id'],
        'lat': row['latitud'],
        'lng': row['longitud'],
        'tipo': row['tipo_siniestro'],
        'modelo': row['modelo_bici'],
        'fecha_hora': row['fecha_hora'],
        'fecha_publicacion': row['fecha_publicacion'],
        'candado': row['tipo_candado'],
        'aseguramiento': row['metodo_aseguramiento'],
        'tipo_accidente': row['tipo_accidente'],
        'gravedad': row['gravedad'],
        'alcaldia': row['alcaldia'],
        'colonia': row['colonia'],
        'valor': row['valor'],
        'total_likes': row['total_likes'] or 0,
        'total_comentarios': row['total_comentarios'] or 0,
        'comentarios': row['comentarios'],
        'imagen': obtener_urls_imagenes(row['imagen_evidencia'])[0] if obtener_urls_imagenes(row['imagen_evidencia']) else None,
        'imagenes': obtener_urls_imagenes(row['imagen_evidencia'])
    } for row in siniestros]
    return jsonify(data)

@app.route('/alertas')
def alertas():
    return render_template('alertas.html')

@app.route('/estadisticas')
def estadisticas():
    return render_template('estadisticas.html')

@app.route('/api/estadisticas_datos')
def api_estadisticas_datos():
    alcaldia_filtro = request.args.get('alcaldia', '').strip()
    tipo_filtro = request.args.get('tipo', '').strip()

    condiciones = []
    params = []

    if alcaldia_filtro:
        condiciones.append('alcaldia = ?')
        params.append(alcaldia_filtro)
    if tipo_filtro:
        condiciones.append('tipo_siniestro = ?')
        params.append(tipo_filtro)

    def construir_where(extra=None):
        todas = list(condiciones)
        if extra:
            todas.extend(extra)
        return ('WHERE ' + ' AND '.join(todas)) if todas else ''

    conn = get_db_connection()

    lista_alcaldias = conn.execute('''
        SELECT DISTINCT alcaldia 
        FROM siniestros_bici 
        WHERE alcaldia IS NOT NULL AND alcaldia != '' AND alcaldia != 'Desconocida'
        ORDER BY alcaldia ASC
    ''').fetchall()
    
    tipos = conn.execute(f'''
        SELECT tipo_siniestro, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where()}
        GROUP BY tipo_siniestro
    ''', params).fetchall()
    
    candados = conn.execute(f'''
        SELECT tipo_candado, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["tipo_siniestro IN ('Robo', 'Intento de robo')", "tipo_candado IS NOT NULL", "tipo_candado != ''"])}
        GROUP BY tipo_candado
    ''', params).fetchall()

    aseguramiento = conn.execute(f'''
        SELECT metodo_aseguramiento, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["tipo_siniestro IN ('Robo', 'Intento de robo')", "metodo_aseguramiento IS NOT NULL", "metodo_aseguramiento != ''"])}
        GROUP BY metodo_aseguramiento
    ''', params).fetchall()

    alcaldias = conn.execute(f'''
        SELECT alcaldia, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["alcaldia IS NOT NULL", "alcaldia != ''", "alcaldia != 'Desconocida'"])}
        GROUP BY alcaldia 
        ORDER BY total DESC 
        LIMIT 8
    ''', params).fetchall()
    
    horas = conn.execute(f'''
        SELECT strftime('%H', fecha_hora) as hora, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["fecha_hora IS NOT NULL"])}
        GROUP BY hora 
        ORDER BY hora
    ''', params).fetchall()

    filas_dias = conn.execute(f'''
        SELECT strftime('%w', fecha_hora) as dia_num, COUNT(*) as total
        FROM siniestros_bici
        {construir_where(["fecha_hora IS NOT NULL", "length(fecha_hora) >= 10"])}
        GROUP BY dia_num
    ''', params).fetchall()
    conteo_dias = {str(r['dia_num']): r['total'] for r in filas_dias if r['dia_num'] is not None}
    orden_dias = [
        ('1', 'Lun'), ('2', 'Mar'), ('3', 'Mié'),
        ('4', 'Jue'), ('5', 'Vie'), ('6', 'Sáb'), ('0', 'Dom')
    ]
    dias_semana = [{'label': nombre, 'value': conteo_dias.get(num, 0)} for num, nombre in orden_dias]

    # Tipos de accidente y gravedad
    tipos_accidente = conn.execute(f'''
        SELECT tipo_accidente, COUNT(*) as total
        FROM siniestros_bici
        {construir_where(["tipo_siniestro = 'Accidente'", "tipo_accidente IS NOT NULL", "tipo_accidente != ''"])}
        GROUP BY tipo_accidente
        ORDER BY total DESC
    ''', params).fetchall()

    gravedad_accidente = conn.execute(f'''
        SELECT gravedad, COUNT(*) as total
        FROM siniestros_bici
        {construir_where(["tipo_siniestro = 'Accidente'", "gravedad IS NOT NULL", "gravedad != ''"])}
        GROUP BY gravedad
        ORDER BY total DESC
    ''', params).fetchall()

    # Matriz semanal Día x Hora
    filas_matriz = conn.execute(f'''
        SELECT strftime('%w', fecha_hora) as dia_num, strftime('%H', fecha_hora) as hora, COUNT(*) as total
        FROM siniestros_bici
        {construir_where(["fecha_hora IS NOT NULL", "length(fecha_hora) >= 13"])}
        GROUP BY dia_num, hora
    ''', params).fetchall()
    matriz_dia_hora = [
        {'dia': str(r['dia_num']), 'hora': int(r['hora']), 'total': r['total']}
        for r in filas_matriz
        if r['dia_num'] is not None and r['hora'] is not None
    ]

    # Rango de valor de bicicletas robadas y mediana
    filas_valores = conn.execute(f'''
        SELECT valor
        FROM siniestros_bici
        {construir_where(["tipo_siniestro = 'Robo'", "valor IS NOT NULL", "valor > 0"])}
    ''', params).fetchall()
    lista_valores = sorted([float(r['valor']) for r in filas_valores])

    if lista_valores:
        n = len(lista_valores)
        mitad = n // 2
        mediana_valor = lista_valores[mitad] if n % 2 == 1 else (lista_valores[mitad - 1] + lista_valores[mitad]) / 2.0
    else:
        mediana_valor = 0.0

    rangos_valor = [
        {'label': '< $5,000', 'value': sum(1 for v in lista_valores if v < 5000)},
        {'label': '$5,000–$12,000', 'value': sum(1 for v in lista_valores if 5000 <= v < 12000)},
        {'label': '$12,000–$25,000', 'value': sum(1 for v in lista_valores if 12000 <= v < 25000)},
        {'label': '> $25,000', 'value': sum(1 for v in lista_valores if v >= 25000)}
    ]

    kpis = conn.execute(f'''
        SELECT 
            COUNT(*) as total_reportes,
            SUM(CASE WHEN tipo_siniestro = 'Robo' THEN valor ELSE 0 END) as perdida_total,
            AVG(valor) as costo_promedio
        FROM siniestros_bici
        {construir_where()}
    ''', params).fetchone()
    
    # Evolución mensual: Robos (incluye intentos) vs Accidentes
    filas_mensuales = conn.execute(f'''
        SELECT
            substr(fecha_hora, 1, 7) AS mes,
            SUM(CASE WHEN tipo_siniestro IN ('Robo', 'Intento de robo') THEN 1 ELSE 0 END) AS robos,
            SUM(CASE WHEN tipo_siniestro = 'Accidente' THEN 1 ELSE 0 END) AS accidentes,
            COUNT(*) AS total
        FROM siniestros_bici
        {construir_where(["fecha_hora IS NOT NULL", "length(fecha_hora) >= 7"])}
        GROUP BY mes
        ORDER BY mes ASC
    ''', params).fetchall()

    tendencia_mensual = [
        {
            "mes": row["mes"],
            "robos": row["robos"],
            "accidentes": row["accidentes"],
            "total": row["total"]
        }
        for row in filas_mensuales
    ]

    # Variación porcentual del último mes registrado respecto al penúltimo
    variacion_mensual = {
        "porcentaje": None,
        "mes_actual": None,
        "mes_anterior": None,
        "total_actual": 0,
        "total_anterior": 0
    }
    if len(tendencia_mensual) >= 2:
        actual = tendencia_mensual[-1]
        anterior = tendencia_mensual[-2]
        variacion_mensual["mes_actual"] = actual["mes"]
        variacion_mensual["mes_anterior"] = anterior["mes"]
        variacion_mensual["total_actual"] = actual["total"]
        variacion_mensual["total_anterior"] = anterior["total"]
        if anterior["total"] > 0:
            pct = ((actual["total"] - anterior["total"]) / anterior["total"]) * 100
            variacion_mensual["porcentaje"] = round(pct, 1)
    elif len(tendencia_mensual) == 1:
        variacion_mensual["mes_actual"] = tendencia_mensual[0]["mes"]
        variacion_mensual["total_actual"] = tendencia_mensual[0]["total"]
        
    conn.close()

    return jsonify({
        'alcaldias_disponibles': [row['alcaldia'] for row in lista_alcaldias],
        "tendencia_mensual": tendencia_mensual,
        "variacion_mensual": variacion_mensual,
        'tipos': [{'label': row['tipo_siniestro'], 'value': row['total']} for row in tipos],
        'candados': [{'label': row['tipo_candado'], 'value': row['total']} for row in candados],
        'aseguramiento': [{'label': row['metodo_aseguramiento'], 'value': row['total']} for row in aseguramiento],
        'alcaldias': [{'label': row['alcaldia'], 'value': row['total']} for row in alcaldias],
        'horas': [{'label': f"{row['hora']}:00", 'value': row['total']} for row in horas if row['hora']],
        'dias_semana': dias_semana,
        'tipos_accidente': [{'label': row['tipo_accidente'], 'value': row['total']} for row in tipos_accidente],
        'gravedad_accidente': [{'label': row['gravedad'], 'value': row['total']} for row in gravedad_accidente],
        'matriz_dia_hora': matriz_dia_hora,
        'rangos_valor': rangos_valor,
        'kpis': {
            'total_reportes': kpis['total_reportes'] or 0,
            'perdida_total': round(kpis['perdida_total'], 2) if kpis['perdida_total'] else 0,
            'costo_promedio': round(kpis['costo_promedio'], 2) if kpis['costo_promedio'] else 0,
            'mediana_valor': round(mediana_valor, 2)
        }
    })

@app.route('/api/comentarios_recientes')
def api_comentarios_recientes():
    conn = get_db_connection()
    asegurar_columna_publicacion(conn)
    inicializar_tablas_sociales(conn)
    registros = conn.execute('''
        SELECT s.id, s.latitud, s.longitud, s.tipo_siniestro, s.alcaldia, s.colonia,
               s.modelo_bici, s.valor, s.tipo_candado, s.metodo_aseguramiento,
               s.tipo_accidente, s.gravedad, s.fecha_hora, s.fecha_publicacion, s.comentarios, s.imagen_evidencia,
               (SELECT COUNT(*) FROM likes_siniestros l WHERE l.siniestro_id = s.id) AS total_likes,
               (SELECT COUNT(*) FROM comentarios_hilo c WHERE c.siniestro_id = s.id) AS total_comentarios
        FROM siniestros_bici s
        WHERE (s.comentarios IS NOT NULL AND TRIM(s.comentarios) != '')
           OR (s.imagen_evidencia IS NOT NULL AND TRIM(s.imagen_evidencia) != '')
        ORDER BY s.id DESC
        LIMIT 12
    ''').fetchall()
    conn.close()

    return jsonify([
        {
            'id': row['id'],
            'lat': row['latitud'],
            'lng': row['longitud'],
            'tipo': row['tipo_siniestro'],
            'alcaldia': row['alcaldia'] or 'CDMX',
            'colonia': row['colonia'] or 'Zona reportada',
            'modelo': row['modelo_bici'],
            'valor': row['valor'],
            'candado': row['tipo_candado'],
            'aseguramiento': row['metodo_aseguramiento'],
            'tipo_accidente': row['tipo_accidente'],
            'gravedad': row['gravedad'],
            'fecha_hora': row['fecha_hora'],
            'fecha_publicacion': row['fecha_publicacion'],
            'total_likes': row['total_likes'] or 0,
            'total_comentarios': row['total_comentarios'] or 0,
            'comentarios': row['comentarios'] or '',
            'imagen': obtener_urls_imagenes(row['imagen_evidencia'])[0] if obtener_urls_imagenes(row['imagen_evidencia']) else None,
            'imagenes': obtener_urls_imagenes(row['imagen_evidencia'])
        }
        for row in registros
    ])

# --- MÓDULO DE GEOCERCAS Y BOT DE TELEGRAM (HAVERSINE) ---

def distancia_haversine(lat1, lon1, lat2, lon2):
    radio_tierra_km = 6371.0
    phi1, phi2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = math.radians(float(lat2) - float(lat1))
    dlambda = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radio_tierra_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def inicializar_tabla_telegram(conn):
    conn.execute('''
        CREATE TABLE IF NOT EXISTS suscripciones_telegram (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            etiqueta TEXT,
            latitud REAL NOT NULL,
            longitud REAL NOT NULL,
            radio_km REAL DEFAULT 1.0,
            fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

def enviar_mensaje_telegram(chat_id, texto_html):
    if not TELEGRAM_BOT_TOKEN or 'PEGA_AQUI' in TELEGRAM_BOT_TOKEN:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = json.dumps({
        'chat_id': str(chat_id),
        'text': texto_html,
        'parse_mode': 'HTML',
        'disable_web_page_preview': True
    }).encode('utf-8')
    req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})
    try:
        urllib.request.urlopen(req, timeout=4)
    except Exception:
        pass

def notificar_geocercas_telegram(tipo_siniestro, lat, lng, alcaldia, colonia, modelo_bici, comentarios):
    if not TELEGRAM_BOT_TOKEN or 'PEGA_AQUI' in TELEGRAM_BOT_TOKEN:
        return
    conn = get_db_connection()
    inicializar_tabla_telegram(conn)
    suscripciones = conn.execute('SELECT chat_id, etiqueta, latitud, longitud, radio_km FROM suscripciones_telegram').fetchall()
    conn.close()

    chats_notificados = set()
    for sub in suscripciones:
        chat_id = sub['chat_id']
        if chat_id in chats_notificados:
            continue
        dist = distancia_haversine(lat, lng, sub['latitud'], sub['longitud'])
        radio = sub['radio_km'] or 1.0
        if dist <= radio:
            zona_txt = html.escape(f"{colonia}, {alcaldia}".strip(', '))
            etiqueta_txt = html.escape(sub['etiqueta'] or 'Tu zona guardada')
            tipo_txt = html.escape(tipo_siniestro)
            bici_txt = html.escape(modelo_bici)
            extra_com = f"\n💬 <i>\"{html.escape(comentarios)}\"</i>" if comentarios else ""

            mensaje = (
                f"🚨 <b>Alerta Cicloriesgo (a {dist:.2f} km de {etiqueta_txt})</b>\n\n"
                f"• <b>Incidente:</b> {tipo_txt}\n"
                f"• <b>Zona:</b> {zona_txt}\n"
                f"• <b>Bici:</b> {bici_txt}"
                f"{extra_com}\n\n"
                f"🗺️ <a href=\"http://cicloriesgo.dreamhosters.com/\">Ver en el mapa</a>"
            )
            enviar_mensaje_telegram(chat_id, mensaje)
            chats_notificados.add(chat_id)

@app.route('/api/suscribir_telegram', methods=['POST'])
def api_suscribir_telegram():
    datos = request.get_json(silent=True) or {}
    chat_id = str(datos.get('chat_id', '')).strip()
    etiqueta = str(datos.get('etiqueta', 'Ruta habitual')).strip()[:60]

    if not chat_id.lstrip('-').isdigit() or len(chat_id) > 20:
        return jsonify({'ok': False, 'error': 'El Chat ID debe ser numérico (pídelo enviando /start al bot).'}), 400

    try:
        lat = float(datos.get('latitud'))
        lng = float(datos.get('longitud'))
        if not (19.0 <= lat <= 19.8 and -99.5 <= lng <= -98.7):
            return jsonify({'ok': False, 'error': 'Selecciona un punto válido dentro de la CDMX.'}), 400
    except (ValueError, TypeError):
        return jsonify({'ok': False, 'error': 'Haz clic primero en el mapa para fijar el centro de tu geocerca.'}), 400

    conn = get_db_connection()
    inicializar_tabla_telegram(conn)
    total_usuario = conn.execute('SELECT COUNT(*) FROM suscripciones_telegram WHERE chat_id = ?', (chat_id,)).fetchone()[0]
    if total_usuario >= 5:
        conn.close()
        return jsonify({'ok': False, 'error': 'Límite alcanzado: máximo 5 geocercas activas por usuario.'}), 400

    conn.execute(
        'INSERT INTO suscripciones_telegram (chat_id, etiqueta, latitud, longitud, radio_km) VALUES (?, ?, ?, ?, 1.0)',
        (chat_id, etiqueta or 'Zona habitual', lat, lng)
    )
    conn.commit()
    conn.close()

    enviar_mensaje_telegram(
        chat_id,
        f"✅ <b>Suscripción activada</b>\nRecibirás alertas cuando ocurra un siniestro a menos de <b>1 km</b> de <b>{html.escape(etiqueta or 'tu zona')}</b>."
    )
    return jsonify({'ok': True})

@app.route('/telegram/webhook', methods=['POST'])
def telegram_webhook():
    update = request.get_json(silent=True) or {}
    mensaje = update.get('message') or {}
    chat = mensaje.get('chat') or {}
    chat_id = chat.get('id')
    if not chat_id:
        return jsonify({'ok': True})

    texto = (mensaje.get('text') or '').strip()
    ubicacion = mensaje.get('location')

    if texto.startswith('/start '):
        payload = texto.split(' ', 1)[1].strip()
        if '_' in payload:
            try:
                lat_str, lng_str = payload.split('_', 1)
                lat = int(lat_str) / 100000.0
                lng = int(lng_str) / 100000.0

                if 19.0 <= lat <= 19.8 and -99.5 <= lng <= -98.7:
                    conn = get_db_connection()
                    inicializar_tabla_telegram(conn)
                    total = conn.execute(
                        'SELECT COUNT(*) FROM suscripciones_telegram WHERE chat_id = ?',
                        (str(chat_id),)
                    ).fetchone()[0]

                    if total >= 5:
                        conn.close()
                        enviar_mensaje_telegram(chat_id, "⚠️ Ya tienes el máximo de <b>5 geocercas</b> activas. Envía /cancelar para reiniciarlas.")
                    else:
                        etiqueta = f"Zona #{total + 1} (desde mapa)"
                        conn.execute(
                            'INSERT INTO suscripciones_telegram (chat_id, etiqueta, latitud, longitud, radio_km) VALUES (?, ?, ?, ?, 1.0)',
                            (str(chat_id), etiqueta, lat, lng)
                        )
                        conn.commit()
                        conn.close()
                        enviar_mensaje_telegram(
                            chat_id,
                            f"✅ <b>¡Alerta activada!</b>\n"
                            f"Vigilaré un radio de <b>1 km</b> alrededor del punto que marcaste.\n\n"
                            f"• Envía /mis_alertas para ver tus zonas.\n"
                            f"• Envía /cancelar para desactivarlas."
                        )
                    return jsonify({'ok': True})
            except ValueError:
                pass

    if ubicacion:
        lat = float(ubicacion['latitude'])
        lng = float(ubicacion['longitude'])
        conn = get_db_connection()
        inicializar_tabla_telegram(conn)
        conn.execute(
            'INSERT INTO suscripciones_telegram (chat_id, etiqueta, latitud, longitud, radio_km) VALUES (?, ?, ?, ?, 1.0)',
            (str(chat_id), 'Pin enviado por Telegram', lat, lng)
        )
        conn.commit()
        conn.close()
        enviar_mensaje_telegram(chat_id, "📍 <b>Geocerca de 1 km activada</b> en la ubicación que enviaste.")
    elif texto.startswith('/mis_alertas'):
        conn = get_db_connection()
        inicializar_tabla_telegram(conn)
        zonas = conn.execute(
            'SELECT etiqueta, latitud, longitud FROM suscripciones_telegram WHERE chat_id = ?',
            (str(chat_id),)
        ).fetchall()
        conn.close()
        if not zonas:
            enviar_mensaje_telegram(chat_id, "No tienes geocercas activas. Marca un punto en la web o envíame tu ubicación 📍.")
        else:
            listado = "\n".join([f"• <b>{html.escape(z['etiqueta'])}</b> ({z['latitud']:.4f}, {z['longitud']:.4f})" for z in zonas])
            enviar_mensaje_telegram(chat_id, f"🛡️ <b>Tus geocercas activas (1 km):</b>\n\n{listado}\n\nEnvía /cancelar para borrarlas.")
    elif texto.startswith('/cancelar'):
        conn = get_db_connection()
        inicializar_tabla_telegram(conn)
        conn.execute('DELETE FROM suscripciones_telegram WHERE chat_id = ?', (str(chat_id),))
        conn.commit()
        conn.close()
        enviar_mensaje_telegram(chat_id, "🔕 Tus suscripciones de alerta han sido eliminadas.")
    else:
        enviar_mensaje_telegram(
            chat_id,
            f"🚲 <b>Bienvenido a Cicloriesgo Alertas</b>\n\n"
            f"• Elige tu zona en <a href=\"http://cicloriesgo.dreamhosters.com/alertas\">cicloriesgo.dreamhosters.com.mx/alertas</a>.\n"
            f"• O envíame directamente tu <b>Ubicación 📍</b> aquí mismo.\n\n"
            f"Comandos: /mis_alertas • /cancelar"
        )
    return jsonify({'ok': True})


# --- MÓDULO DE ÍNDICE DE RIESGO POR ZONA (SCORE 1-10) ---

def calcular_peso_incidente(tipo, gravedad):
    if tipo == 'Robo':
        return 3.0
    if tipo == 'Intento de robo':
        return 1.5
    base = 1.5
    if gravedad == 'Grave':
        return base + 2.5
    if gravedad == 'Lesiones médicas':
        return base + 1.5
    if gravedad == 'Solo daños materiales':
        return base + 0.5
    return base

def clasificar_score(puntos, referencia_max):
    score = 1.0 + 9.0 * (math.log1p(puntos) / math.log1p(referencia_max))
    score = round(min(10.0, max(1.0, score)), 1)
    if score >= 8.5:
        nivel, color = 'Crítico', '#E63946'
    elif score >= 7.0:
        nivel, color = 'Alto', '#E76F51'
    elif score >= 4.0:
        nivel, color = 'Moderado', '#D97706'
    else:
        nivel, color = 'Bajo', '#2A9D8F'
    return score, nivel, color

@app.route('/api/indice_riesgo')
def api_indice_riesgo():
    conn = get_db_connection()
    filas = conn.execute('''
        SELECT alcaldia, colonia, tipo_siniestro, gravedad
        FROM siniestros_bici
        WHERE alcaldia IS NOT NULL AND alcaldia != '' AND alcaldia != 'Desconocida'
    ''').fetchall()
    conn.close()

    acum_alcaldia = {}
    acum_colonia = {}

    for r in filas:
        alc = r['alcaldia'].strip()
        col = (r['colonia'] or '').strip()
        peso = calcular_peso_incidente(r['tipo_siniestro'], r['gravedad'])

        if alc not in acum_alcaldia:
            acum_alcaldia[alc] = {'zona': alc, 'puntos': 0.0, 'reportes': 0, 'robos': 0, 'accidentes': 0}
        acum_alcaldia[alc]['puntos'] += peso
        acum_alcaldia[alc]['reportes'] += 1
        if r['tipo_siniestro'] == 'Robo':
            acum_alcaldia[alc]['robos'] += 1
        elif r['tipo_siniestro'] == 'Accidente':
            acum_alcaldia[alc]['accidentes'] += 1

        if col and col != 'Desconocida':
            clave_col = f"{col}, {alc}"
            if clave_col not in acum_colonia:
                acum_colonia[clave_col] = {'zona': clave_col, 'colonia': col, 'alcaldia': alc, 'puntos': 0.0, 'reportes': 0, 'robos': 0, 'accidentes': 0}
            acum_colonia[clave_col]['puntos'] += peso
            acum_colonia[clave_col]['reportes'] += 1
            if r['tipo_siniestro'] == 'Robo':
                acum_colonia[clave_col]['robos'] += 1
            elif r['tipo_siniestro'] == 'Accidente':
                acum_colonia[clave_col]['accidentes'] += 1

    max_alc = max([v['puntos'] for v in acum_alcaldia.values()] + [35.0])
    max_col = max([v['puntos'] for v in acum_colonia.values()] + [15.0])

    ranking_alcaldias = []
    for item in sorted(acum_alcaldia.values(), key=lambda x: x['puntos'], reverse=True):
        score, nivel, color = clasificar_score(item['puntos'], max_alc)
        ranking_alcaldias.append({**item, 'score': score, 'nivel': nivel, 'color': color})

    ranking_colonias = []
    for item in sorted(acum_colonia.values(), key=lambda x: x['puntos'], reverse=True):
        score, nivel, color = clasificar_score(item['puntos'], max_col)
        ranking_colonias.append({**item, 'score': score, 'nivel': nivel, 'color': color})

    return jsonify({
        'alcaldias': ranking_alcaldias,
        'colonias': ranking_colonias[:15]
    })

# --- MÓDULO SOCIAL SIN LOGIN (LIKES E HILOS DE COMENTARIOS) ---

@app.route('/api/reportes/<int:siniestro_id>/like', methods=['POST'])
def toggle_like_reporte(siniestro_id):
    datos = request.get_json(silent=True) or {}
    client_id = str(datos.get('client_id', '')).strip()[:80]
    if not client_id:
        return jsonify({'ok': False, 'error': 'Identificador de navegador faltante.'}), 400

    conn = get_db_connection()
    inicializar_tablas_sociales(conn)

    existe_reporte = conn.execute('SELECT 1 FROM siniestros_bici WHERE id = ?', (siniestro_id,)).fetchone()
    if not existe_reporte:
        conn.close()
        return jsonify({'ok': False, 'error': 'Reporte no encontrado.'}), 404

    ya_dio_like = conn.execute(
        'SELECT 1 FROM likes_siniestros WHERE siniestro_id = ? AND client_id = ?',
        (siniestro_id, client_id)
    ).fetchone()

    if ya_dio_like:
        conn.execute(
            'DELETE FROM likes_siniestros WHERE siniestro_id = ? AND client_id = ?',
            (siniestro_id, client_id)
        )
        liked = False
    else:
        conn.execute(
            'INSERT INTO likes_siniestros (siniestro_id, client_id) VALUES (?, ?)',
            (siniestro_id, client_id)
        )
        liked = True

    conn.commit()
    total = conn.execute(
        'SELECT COUNT(*) FROM likes_siniestros WHERE siniestro_id = ?',
        (siniestro_id,)
    ).fetchone()[0]
    conn.close()

    return jsonify({'ok': True, 'liked': liked, 'total_likes': total})

@app.route('/api/reportes/<int:siniestro_id>/comentarios', methods=['GET'])
def obtener_hilo_comentarios(siniestro_id):
    conn = get_db_connection()
    inicializar_tablas_sociales(conn)
    filas = conn.execute('''
        SELECT id, siniestro_id, parent_id, alias, mensaje, fecha
        FROM comentarios_hilo
        WHERE siniestro_id = ?
        ORDER BY id ASC
    ''', (siniestro_id,)).fetchall()
    conn.close()

    return jsonify([
        {
            'id': r['id'],
            'parent_id': r['parent_id'],
            'alias': r['alias'],
            'mensaje': r['mensaje'],
            'fecha': r['fecha']
        }
        for r in filas
    ])

@app.route('/api/reportes/<int:siniestro_id>/comentarios', methods=['POST'])
def agregar_comentario_hilo(siniestro_id):
    datos = request.get_json(silent=True) or {}
    alias = str(datos.get('alias', '')).strip()[:32]
    mensaje = str(datos.get('mensaje', '')).strip()[:400]
    parent_id = datos.get('parent_id')

    if len(alias) < 2:
        return jsonify({'ok': False, 'error': 'Escribe un nombre de usuario (mín. 2 caracteres).'}), 400
    if len(mensaje) < 2:
        return jsonify({'ok': False, 'error': 'Escribe un comentario válido.'}), 400

    try:
        parent_id = int(parent_id) if parent_id is not None and str(parent_id).strip() != '' else None
    except (ValueError, TypeError):
        parent_id = None

    conn = get_db_connection()
    inicializar_tablas_sociales(conn)

    existe_reporte = conn.execute('SELECT 1 FROM siniestros_bici WHERE id = ?', (siniestro_id,)).fetchone()
    if not existe_reporte:
        conn.close()
        return jsonify({'ok': False, 'error': 'Reporte no encontrado.'}), 404

    cur = conn.execute(
        'INSERT INTO comentarios_hilo (siniestro_id, parent_id, alias, mensaje) VALUES (?, ?, ?, ?)',
        (siniestro_id, parent_id, alias, mensaje)
    )
    conn.commit()
    total = conn.execute(
        'SELECT COUNT(*) FROM comentarios_hilo WHERE siniestro_id = ?',
        (siniestro_id,)
    ).fetchone()[0]
    conn.close()

    return jsonify({'ok': True, 'id': cur.lastrowid, 'total_comentarios': total})

if __name__ == '__main__':
    app.run()