from flask import Flask, render_template, request, redirect, url_for, jsonify
import os
import sqlite3

base_dir = os.path.dirname(os.path.abspath(__file__))
public_dir = os.path.join(base_dir, 'public')

app = Flask(__name__, 
            template_folder=os.path.join(public_dir, 'templates'),
            static_folder=os.path.join(public_dir, 'static'))

DB_PATH = '/home/dh_xgqwz8/cicloriesgo.dreamhosters.com.mx/siniestros.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/')
def index():
    return render_template('index.html')

from flask import Flask, render_template, request, redirect, url_for, jsonify
import os
import sqlite3
import time
import hashlib

base_dir = os.path.dirname(os.path.abspath(__file__))
public_dir = os.path.join(base_dir, 'public')

app = Flask(__name__, 
            template_folder=os.path.join(public_dir, 'templates'),
            static_folder=os.path.join(public_dir, 'static'))

DB_PATH = '/home/dh_xgqwz8/cicloriesgo.dreamhosters.com.mx/siniestros.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def es_spam_o_limite(ip_cliente, form_ts):
    # 1. Filtro Honeypot: si el campo trampa tiene texto, es un bot
    if request.form.get('website_url', '').strip() != '':
        return True

    # 2. Filtro de velocidad: un humano tarda mas de 3s en marcar el mapa y llenar datos
    try:
        transcurrido = time.time() - float(form_ts)
        if transcurrido < 3.0 or transcurrido > 86400:
            return True
    except (ValueError, TypeError):
        return True

    # 3. Rate Limit en SQLite: maximo 3 reportes cada 10 minutos por IP (hasheada)
    ip_hash = hashlib.sha256(ip_cliente.encode('utf-8')).hexdigest()
    ahora = int(time.time())
    ventana = 600  # 10 minutos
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

    # 4. Validacion geografica (CDMX y Zona Metropolitana)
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
    metodo_aseguramiento = request.form.get('metodo_aseguramiento') if es_robo else None
    
    tipo_accidente = request.form.get('tipo_accidente') if tipo_siniestro == 'Accidente' else None
    gravedad = request.form.get('gravedad') if tipo_siniestro == 'Accidente' else None

    conn = get_db_connection()
    conn.execute('''
        INSERT INTO siniestros_bici (
            tipo_siniestro, latitud, longitud, modelo_bici, fecha_hora,
            metodo_robo, tipo_candado, metodo_aseguramiento,
            tipo_accidente, gravedad, alcaldia, colonia, valor, comentarios
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (tipo_siniestro, latitud, longitud, modelo_bici, fecha_hora, 
          metodo_robo, tipo_candado, metodo_aseguramiento,
          tipo_accidente, gravedad, alcaldia, colonia, valor, comentarios))
    conn.commit() 
    conn.close()

    return redirect(url_for('index'))

@app.route('/api/siniestros')
def api_siniestros():
    conn = get_db_connection()
    siniestros = conn.execute('''
        SELECT latitud, longitud, tipo_siniestro, modelo_bici, fecha_hora,
               tipo_candado, metodo_aseguramiento, tipo_accidente, gravedad,
               alcaldia, colonia, valor, comentarios
        FROM siniestros_bici
    ''').fetchall()
    conn.close()
    
    data = [{
        'lat': row['latitud'],
        'lng': row['longitud'],
        'tipo': row['tipo_siniestro'],
        'modelo': row['modelo_bici'],
        'fecha_hora': row['fecha_hora'],
        'candado': row['tipo_candado'],
        'aseguramiento': row['metodo_aseguramiento'],
        'tipo_accidente': row['tipo_accidente'],
        'gravedad': row['gravedad'],
        'alcaldia': row['alcaldia'],
        'colonia': row['colonia'],
        'valor': row['valor'],
        'comentarios': row['comentarios']
    } for row in siniestros]
    return jsonify(data)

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

    # Lista completa de alcaldías para poblar el selector
    lista_alcaldias = conn.execute('''
        SELECT DISTINCT alcaldia 
        FROM siniestros_bici 
        WHERE alcaldia IS NOT NULL AND alcaldia != '' AND alcaldia != 'Desconocida'
        ORDER BY alcaldia ASC
    ''').fetchall()
    
    # 1. Proporción por tipo de incidente
    tipos = conn.execute(f'''
        SELECT tipo_siniestro, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where()}
        GROUP BY tipo_siniestro
    ''', params).fetchall()
    
    # 2. Candados más vulnerados (Robos e intentos)
    candados = conn.execute(f'''
        SELECT tipo_candado, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["tipo_siniestro IN ('Robo', 'Intento de robo')", "tipo_candado IS NOT NULL", "tipo_candado != ''"])}
        GROUP BY tipo_candado
    ''', params).fetchall()

    # 3. Método de aseguramiento
    aseguramiento = conn.execute(f'''
        SELECT metodo_aseguramiento, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["tipo_siniestro IN ('Robo', 'Intento de robo')", "metodo_aseguramiento IS NOT NULL", "metodo_aseguramiento != ''"])}
        GROUP BY metodo_aseguramiento
    ''', params).fetchall()

    # 4. Top 8 Alcaldías con más reportes
    alcaldias = conn.execute(f'''
        SELECT alcaldia, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["alcaldia IS NOT NULL", "alcaldia != ''", "alcaldia != 'Desconocida'"])}
        GROUP BY alcaldia 
        ORDER BY total DESC 
        LIMIT 8
    ''', params).fetchall()
    
    # 5. Siniestros por Hora
    horas = conn.execute(f'''
        SELECT strftime('%H', fecha_hora) as hora, COUNT(*) as total 
        FROM siniestros_bici 
        {construir_where(["fecha_hora IS NOT NULL"])}
        GROUP BY hora 
        ORDER BY hora
    ''', params).fetchall()

    # 6. KPIs Económicos y Conteo
    kpis = conn.execute(f'''
        SELECT 
            COUNT(*) as total_reportes,
            SUM(CASE WHEN tipo_siniestro = 'Robo' THEN valor ELSE 0 END) as perdida_total,
            AVG(valor) as costo_promedio
        FROM siniestros_bici
        {construir_where()}
    ''', params).fetchone()
    
    conn.close()

    return jsonify({
        'alcaldias_disponibles': [row['alcaldia'] for row in lista_alcaldias],
        'tipos': [{'label': row['tipo_siniestro'], 'value': row['total']} for row in tipos],
        'candados': [{'label': row['tipo_candado'], 'value': row['total']} for row in candados],
        'aseguramiento': [{'label': row['metodo_aseguramiento'], 'value': row['total']} for row in aseguramiento],
        'alcaldias': [{'label': row['alcaldia'], 'value': row['total']} for row in alcaldias],
        'horas': [{'label': f"{row['hora']}:00", 'value': row['total']} for row in horas if row['hora']],
        'kpis': {
            'total_reportes': kpis['total_reportes'] or 0,
            'perdida_total': round(kpis['perdida_total'], 2) if kpis['perdida_total'] else 0,
            'costo_promedio': round(kpis['costo_promedio'], 2) if kpis['costo_promedio'] else 0
        }
    })

@app.route('/api/comentarios_recientes')
def api_comentarios_recientes():
    conn = get_db_connection()
    registros = conn.execute('''
        SELECT tipo_siniestro, alcaldia, colonia, modelo_bici, fecha_hora, comentarios
        FROM siniestros_bici
        WHERE comentarios IS NOT NULL AND TRIM(comentarios) != ''
        ORDER BY id DESC
        LIMIT 12
    ''').fetchall()
    conn.close()

    return jsonify([
        {
            'tipo': row['tipo_siniestro'],
            'alcaldia': row['alcaldia'] or 'CDMX',
            'colonia': row['colonia'] or 'Zona reportada',
            'modelo': row['modelo_bici'],
            'fecha_hora': row['fecha_hora'],
            'comentarios': row['comentarios']
        }
        for row in registros
    ])

if __name__ == '__main__':
    app.run()