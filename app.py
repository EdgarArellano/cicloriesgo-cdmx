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

@app.route('/reportar', methods=['POST'])
def reportar():
    tipo_siniestro = request.form.get('tipo_siniestro')
    latitud = request.form.get('latitud')
    longitud = request.form.get('longitud')
    alcaldia = request.form.get('alcaldia')
    colonia = request.form.get('colonia')
    modelo_bici = request.form.get('modelo_bici')
    fecha_hora = request.form.get('fecha_hora')
    comentarios = request.form.get('comentarios')
    
    valor_raw = request.form.get('valor')
    valor = float(valor_raw) if valor_raw and valor_raw.strip() != '' else None
    
    fecha_hora = fecha_hora.replace('T', ' ') if fecha_hora else None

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
    conn = get_db_connection()
    
    # 1. Proporción por tipo de incidente
    tipos = conn.execute('''
        SELECT tipo_siniestro, COUNT(*) as total 
        FROM siniestros_bici 
        GROUP BY tipo_siniestro
    ''').fetchall()
    
    # 2. Candados más vulnerados (Robos e intentos)
    candados = conn.execute('''
        SELECT tipo_candado, COUNT(*) as total 
        FROM siniestros_bici 
        WHERE tipo_siniestro IN ('Robo', 'Intento de robo') 
          AND tipo_candado IS NOT NULL AND tipo_candado != '' 
        GROUP BY tipo_candado
    ''').fetchall()

    # 3. Método de aseguramiento
    aseguramiento = conn.execute('''
        SELECT metodo_aseguramiento, COUNT(*) as total 
        FROM siniestros_bici 
        WHERE tipo_siniestro IN ('Robo', 'Intento de robo') 
          AND metodo_aseguramiento IS NOT NULL AND metodo_aseguramiento != '' 
        GROUP BY metodo_aseguramiento
    ''').fetchall()

    # 4. Top 8 Alcaldías con más reportes
    alcaldias = conn.execute('''
        SELECT alcaldia, COUNT(*) as total 
        FROM siniestros_bici 
        WHERE alcaldia IS NOT NULL AND alcaldia != '' AND alcaldia != 'Desconocida'
        GROUP BY alcaldia 
        ORDER BY total DESC 
        LIMIT 8
    ''').fetchall()
    
    # 5. Siniestros por Hora
    horas = conn.execute('''
        SELECT strftime('%H', fecha_hora) as hora, COUNT(*) as total 
        FROM siniestros_bici 
        WHERE fecha_hora IS NOT NULL 
        GROUP BY hora 
        ORDER BY hora
    ''').fetchall()

    # 6. KPIs Económicos
    kpis = conn.execute('''
        SELECT 
            SUM(CASE WHEN tipo_siniestro = 'Robo' THEN valor ELSE 0 END) as perdida_total,
            AVG(valor) as costo_promedio
        FROM siniestros_bici
    ''').fetchone()
    
    conn.close()

    return jsonify({
        'tipos': [{'label': row['tipo_siniestro'], 'value': row['total']} for row in tipos],
        'candados': [{'label': row['tipo_candado'], 'value': row['total']} for row in candados],
        'aseguramiento': [{'label': row['metodo_aseguramiento'], 'value': row['total']} for row in aseguramiento],
        'alcaldias': [{'label': row['alcaldia'], 'value': row['total']} for row in alcaldias],
        'horas': [{'label': f"{row['hora']}:00", 'value': row['total']} for row in horas if row['hora']],
        'kpis': {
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