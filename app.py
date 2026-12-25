"""Citas médicas: enlace para el paciente y panel para la clínica.
Base de datos MySQL. Creada por DOUGS APONTE (info@Qvantor.es)."""
import csv, hashlib, hmac, io, os, secrets, smtplib
from datetime import date, datetime, time, timedelta
from email.message import EmailMessage
from functools import wraps
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pymysql
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)

from logica import (cupos_del_turno, limite_respuesta, mismo_telefono,
                    puede_responder, solo_digitos)

app = Flask(__name__, template_folder="plantillas")
if os.environ.get("DETRAS_DE_PROXY") == "1":     # en Railway y similares, para ver la IP real
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# ---------- Ajustes (se cambian con variables de entorno, sin tocar el código) ----------
app.secret_key = os.environ.get("CLAVE_SECRETA") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.environ.get("HTTPS", "1") == "1",
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=10))
CLAVE_CLINICA = os.environ.get("CLINICA_CLAVE", "")
NOMBRE_CLINICA = os.environ.get("CLINICA_NOMBRE", "Clínica")
ZONA = ZoneInfo(os.environ.get("ZONA_HORARIA", "Europe/Madrid"))
URL_PUBLICA = os.environ.get("URL_PUBLICA", "").rstrip("/")
DIAS = ["", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def ahora() -> datetime:
    """Hora local de la clínica."""
    return datetime.now(ZONA).replace(tzinfo=None)


# ---------- Base de datos ----------
def conectar():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"), port=int(os.environ.get("DB_PORT", 3306)),
        user=os.environ.get("DB_USER", "citas"), password=os.environ.get("DB_PASS", ""),
        database=os.environ.get("DB_NAME", "citas"), charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor, autocommit=True)


def q(sql, datos=()):
    """Ejecuta una consulta. Los datos van aparte para evitar inyección SQL."""
    if "db" not in g:
        g.db = conectar()
    cur = g.db.cursor()
    cur.execute(sql, datos)
    return cur


@app.teardown_appcontext
def cerrar(_):
    if "db" in g:
        g.db.close()


def a_hora(valor) -> time:
    """MySQL entrega las horas como 'duración'; aquí se convierten a hora normal."""
    if isinstance(valor, time):
        return valor
    s = int(valor.total_seconds())
    return time(s // 3600, s % 3600 // 60)


# ---------- Protección de formularios ----------
@app.before_request
def proteger_formularios():
    if request.method == "POST":
        enviado = request.form.get("csrf", "")
        if not enviado or not hmac.compare_digest(enviado, session.get("csrf", "")):
            abort(400)


@app.context_processor
def comunes():
    session.setdefault("csrf", secrets.token_hex(16))
    return dict(csrf=session["csrf"], clinica=NOMBRE_CLINICA, DIAS=DIAS)


@app.after_request
def cabeceras(r):
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


# ---------- Horarios ----------
def huecos_libres(medico_id: int, fecha: date):
    """Horas disponibles de un médico activo en una fecha, sin las ya ocupadas."""
    if fecha.isoweekday() == 7:
        return []
    turnos = q("""SELECT d.hora_inicio, d.hora_fin FROM disponibilidad d
                  JOIN medicos m ON m.id=d.medico_id
                  WHERE d.medico_id=%s AND d.dia=%s AND d.activo=1 AND m.activo=1
                  ORDER BY d.hora_inicio""", (medico_id, fecha.isoweekday())).fetchall()
    ocupadas = {a_hora(f["hora"]) for f in q(
        "SELECT hora FROM citas WHERE medico_id=%s AND fecha=%s AND estado<>'Cancelada'",
        (medico_id, fecha)).fetchall()}
    momento = ahora()
    return [h for t in turnos for h in cupos_del_turno(a_hora(t["hora_inicio"]), a_hora(t["hora_fin"]))
            if h not in ocupadas and datetime.combine(fecha, h) > momento]


# ---------- Avisos a la clínica ----------
def avisar(cita_id, tipo, texto):
    """Guarda el aviso en el panel y, si hay correo configurado, lo envía."""
    q("INSERT INTO avisos (cita_id, tipo, texto, creado) VALUES (%s,%s,%s,%s)",
      (cita_id, tipo, texto, ahora()))
    servidor, destino = os.environ.get("SMTP_HOST"), os.environ.get("CLINICA_CORREO")
    if not (servidor and destino):
        return
    try:
        m = EmailMessage()
        m["Subject"], m["From"], m["To"] = f"Cita {tipo}", os.environ.get("SMTP_USER", destino), destino
        m.set_content(texto)
        with smtplib.SMTP_SSL(servidor, int(os.environ.get("SMTP_PORT", 465)), timeout=10) as s:
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
            s.send_message(m)
    except Exception:
        app.logger.exception("No se pudo enviar el correo (el aviso sí quedó en el panel)")


def describir(c):
    return (f"{c['paciente']} · {c['fecha']:%d/%m/%Y} {a_hora(c['hora']):%H:%M} · {c['medico']}")


def buscar_cita(campo, valor):
    assert campo in ("token", "id")
    return q(f"""SELECT c.*, m.nombre AS medico FROM citas c JOIN medicos m ON m.id=c.medico_id
                 WHERE c.{campo}=%s""", (valor,)).fetchone()


# ================= PACIENTE =================
@app.route("/c/<token>", methods=["GET", "POST"])
def paciente(token):
    c = buscar_cita("token", token) or abort(404)
    verificadas = session.get("verificadas", [])
    if token not in verificadas:
        if request.method == "POST":
            bloqueada = c["bloqueada_hasta"] and c["bloqueada_hasta"] > ahora()
            if bloqueada:
                flash("Demasiados intentos. Espere 15 minutos o llame a la clínica.")
            elif mismo_telefono(request.form.get("telefono"), c["telefono"]):
                q("UPDATE citas SET intentos=0, bloqueada_hasta=NULL WHERE id=%s", (c["id"],))
                session["verificadas"] = (verificadas + [token])[-5:]
                return redirect(url_for("paciente", token=token))
            else:
                fallos = c["intentos"] + 1
                q("UPDATE citas SET intentos=%s, bloqueada_hasta=%s WHERE id=%s",
                  (0 if fallos >= 5 else fallos,
                   ahora() + timedelta(minutes=15) if fallos >= 5 else None, c["id"]))
                flash("Ese número no coincide con la cita.")
        return render_template("paciente_telefono.html")

    hora = a_hora(c["hora"])
    abierta = c["estado"] in ("Programada", "Confirmada") and puede_responder(c["fecha"], hora, ahora())
    opciones = []
    if abierta:                      # huecos para reprogramar: los próximos 14 días
        for n in range(15):
            dia = ahora().date() + timedelta(days=n)
            libres = [h for h in huecos_libres(c["medico_id"], dia)
                      if puede_responder(dia, h, ahora())]
            if libres:
                opciones.append((dia, libres))
    return render_template("paciente_cita.html", c=c, hora=hora, abierta=abierta,
                           opciones=opciones, limite=limite_respuesta(c["fecha"], hora))


@app.post("/c/<token>/responder")
def responder(token):
    c = buscar_cita("token", token) or abort(404)
    if token not in session.get("verificadas", []):
        abort(403)
    volver = redirect(url_for("paciente", token=token))
    if c["estado"] not in ("Programada", "Confirmada") or not puede_responder(c["fecha"], a_hora(c["hora"]), ahora()):
        flash("El plazo para responder ya terminó. Llame a la clínica.")
        return volver
    accion = request.form.get("accion")
    if accion == "confirmar":
        q("UPDATE citas SET estado='Confirmada' WHERE id=%s", (c["id"],))
        flash("Asistencia confirmada. Gracias.")
    elif accion == "cancelar":
        q("UPDATE citas SET estado='Cancelada' WHERE id=%s", (c["id"],))
        avisar(c["id"], "cancelada", "CANCELADA por el paciente: " + describir(c))
        flash("Su cita quedó cancelada.")
    elif accion == "reprogramar":
        try:
            nueva = datetime.strptime(request.form.get("nueva", ""), "%Y-%m-%d %H:%M")
        except ValueError:
            flash("Elija un horario de la lista.")
            return volver
        dia, hora = nueva.date(), nueva.time()
        if (dia > ahora().date() + timedelta(days=14) or not puede_responder(dia, hora, ahora())
                or hora not in huecos_libres(c["medico_id"], dia)):
            flash("Ese horario ya no está libre. Elija otro.")
            return volver
        antes = describir(c)
        try:
            q("UPDATE citas SET fecha=%s, hora=%s, estado='Programada', reprogramada=1 WHERE id=%s",
              (dia, hora, c["id"]))
        except pymysql.err.IntegrityError:      # otra persona tomó el cupo a la vez
            flash("Ese horario acaba de ocuparse. Elija otro.")
            return volver
        avisar(c["id"], "reprogramada", f"REPROGRAMADA: {antes}  →  {dia:%d/%m/%Y} {hora:%H:%M}")
        flash("Cita cambiada. Confirme su asistencia al nuevo horario.")
    else:
        abort(400)
    return volver


@app.route("/mi-cita", methods=["GET", "POST"])
def mi_cita():
    """El paciente entra con su teléfono y el código que le dio la clínica."""
    if request.method == "POST":
        ip = "paciente:" + (request.remote_addr or "")
        recientes = [t for t in _fallos.get(ip, []) if t > ahora() - timedelta(minutes=15)]
        if len(recientes) >= 8:
            flash("Demasiados intentos. Espere 15 minutos o llame a la clínica.")
        else:
            c = q("SELECT * FROM citas WHERE codigo=%s",
                  (solo_digitos(request.form.get("codigo")),)).fetchone()
            libre = c and not (c["bloqueada_hasta"] and c["bloqueada_hasta"] > ahora())
            if libre and mismo_telefono(request.form.get("telefono"), c["telefono"]):
                session["verificadas"] = (session.get("verificadas", []) + [c["token"]])[-5:]
                return redirect(url_for("paciente", token=c["token"]))
            _fallos[ip] = recientes + [ahora()]
            if libre:
                fallos = c["intentos"] + 1
                q("UPDATE citas SET intentos=%s, bloqueada_hasta=%s WHERE id=%s",
                  (0 if fallos >= 5 else fallos,
                   ahora() + timedelta(minutes=15) if fallos >= 5 else None, c["id"]))
            flash("Los datos no coinciden. Revise el teléfono y el código.")
    return render_template("paciente_entrada.html")


@app.get("/c/<token>/estado")
def estado_paciente(token):
    """Para que la pantalla del paciente se actualice si la clínica cambia algo."""
    if token not in session.get("verificadas", []):
        abort(403)
    c = buscar_cita("token", token) or abort(404)
    return jsonify(v=f"{c['estado']}|{c['fecha']}|{a_hora(c['hora'])}")


# ================= CLÍNICA =================
def solo_clinica(f):
    @wraps(f)
    def interior(*a, **k):
        if not session.get("clinica"):
            return redirect(url_for("entrar"))
        return f(*a, **k)
    return interior


_fallos = {}          # intentos fallidos de entrada, por dirección IP


@app.route("/entrar", methods=["GET", "POST"])
def entrar():
    if request.method == "POST":
        ip = request.remote_addr
        recientes = [t for t in _fallos.get(ip, []) if t > ahora() - timedelta(minutes=15)]
        if len(recientes) >= 5:
            flash("Demasiados intentos. Espere 15 minutos.")
        elif CLAVE_CLINICA and hmac.compare_digest(request.form.get("clave", "").encode(), CLAVE_CLINICA.encode()):
            session.clear()
            session["clinica"], session.permanent = True, True
            return redirect(url_for("panel"))
        else:
            _fallos[ip] = recientes + [ahora()]
            flash("Clave incorrecta.")
    return render_template("entrar.html")


@app.post("/salir")
def salir():
    session.clear()
    return redirect(url_for("entrar"))


def fecha_pedida(valor):
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        return ahora().date()


@app.route("/")
@solo_clinica
def panel():
    dia = fecha_pedida(request.args.get("fecha"))
    citas = q("""SELECT c.*, m.nombre AS medico FROM citas c JOIN medicos m ON m.id=c.medico_id
                 WHERE c.fecha=%s ORDER BY c.hora, m.nombre""", (dia,)).fetchall()
    for c in citas:
        c["h"] = a_hora(c["hora"])
        c["vencida"] = c["estado"] == "Programada" and not puede_responder(c["fecha"], c["h"], ahora())
        base = URL_PUBLICA or request.url_root.rstrip("/")
        c["enlace"] = base + url_for("paciente", token=c["token"])
        mensaje = (f"{NOMBRE_CLINICA}: tiene cita el {c['fecha']:%d/%m} a las {c['h']:%H:%M}. "
                   f"Confirme, cambie o cancele hasta 30 minutos antes: {c['enlace']}")
        c["whatsapp"] = f"https://wa.me/{solo_digitos(c['telefono'])}?text={quote(mensaje)}"
    medicos = q("SELECT * FROM medicos WHERE activo=1 ORDER BY nombre").fetchall()
    medico = request.args.get("medico", type=int)
    libres = huecos_libres(medico, dia) if medico else []
    avisos = q("SELECT * FROM avisos WHERE visto=0 ORDER BY id DESC").fetchall()
    return render_template("panel.html", dia=dia, citas=citas, medicos=medicos, medico=medico,
                           libres=libres, avisos=avisos,
                           ultimo=max([a["id"] for a in avisos], default=0))


def texto_seguro(valor):
    """Evita que Excel ejecute como fórmula un texto que empiece por = + - @."""
    s = str(valor)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


@app.get("/agenda.csv")
@solo_clinica
def descargar_agenda():
    """Todas las citas en un archivo que abre Excel, con los nombres de la hoja Agenda."""
    filas = q("""SELECT c.*, m.nombre AS medico, m.especialidad FROM citas c
                 JOIN medicos m ON m.id=c.medico_id ORDER BY c.fecha, c.hora, m.nombre""").fetchall()
    salida = io.StringIO()
    hoja = csv.writer(salida, delimiter=";")
    hoja.writerow(["ID Cita", "Fecha agendamiento", "Fecha cita", "Día", "Turno", "Hora",
                   "Especialidad", "Médico", "Paciente", "Teléfono", "Estado"])
    for c in filas:
        h = a_hora(c["hora"])
        hoja.writerow([c["id"], f"{c['creado']:%d/%m/%Y}", f"{c['fecha']:%d/%m/%Y}",
                       DIAS[c["fecha"].isoweekday()], "Mañana" if h.hour < 14 else "Tarde", f"{h:%H:%M}",
                       c["especialidad"], c["medico"], texto_seguro(c["paciente"]),
                       c["telefono"], c["estado"]])
    return Response("\ufeff" + salida.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=agenda.csv"})


@app.post("/citas")
@solo_clinica
def nueva_cita():
    f = request.form
    dia, medico = fecha_pedida(f.get("fecha")), f.get("medico", type=int)
    nombre, telefono = f.get("paciente", "").strip()[:120], solo_digitos(f.get("telefono"))[:20]
    try:
        hora = datetime.strptime(f.get("hora", ""), "%H:%M").time()
    except ValueError:
        hora = None
    if not nombre or len(telefono) < 8 or hora not in huecos_libres(medico, dia):
        flash("Revise los datos: nombre, teléfono (con prefijo del país) y un horario libre.")
    else:
        codigo = f"{secrets.randbelow(10**6):06d}"
        while q("SELECT 1 FROM citas WHERE codigo=%s", (codigo,)).fetchone():
            codigo = f"{secrets.randbelow(10**6):06d}"
        try:
            q("""INSERT INTO citas (medico_id, fecha, hora, paciente, telefono, token, codigo)
                 VALUES (%s,%s,%s,%s,%s,%s,%s)""",
              (medico, dia, hora, nombre, telefono, secrets.token_urlsafe(18), codigo))
            base = URL_PUBLICA or request.url_root.rstrip("/")
            flash(f"Cita creada. Dé al paciente el código {codigo} y la dirección {base}{url_for('mi_cita')}")
        except pymysql.err.IntegrityError:
            flash("Ese horario ya está ocupado.")
    return redirect(url_for("panel", fecha=dia.isoformat(), medico=medico))


@app.post("/citas/<int:cita_id>/estado")
@solo_clinica
def cambiar_estado(cita_id):
    c = buscar_cita("id", cita_id) or abort(404)
    estado = request.form.get("estado")
    if estado not in ("Confirmada", "Atendida", "Cancelada", "No asistió") or c["estado"] == "Cancelada":
        abort(400)
    q("UPDATE citas SET estado=%s WHERE id=%s", (estado, cita_id))
    return redirect(url_for("panel", fecha=c["fecha"].isoformat()))


@app.post("/avisos/visto")
@solo_clinica
def avisos_vistos():
    q("UPDATE avisos SET visto=1 WHERE id<=%s", (request.form.get("hasta", 0, type=int),))
    return redirect(url_for("panel"))


@app.get("/panel/huella")
@solo_clinica
def huella_panel():
    dia = fecha_pedida(request.args.get("fecha"))
    citas = q("SELECT id, estado, hora, fecha, reprogramada FROM citas WHERE fecha=%s ORDER BY id", (dia,)).fetchall()
    for c in citas:      # también cambia cuando vence el plazo de confirmación
        c["abierta"] = puede_responder(c["fecha"], a_hora(c["hora"]), ahora())
    avisos = q("SELECT id FROM avisos WHERE visto=0 ORDER BY id").fetchall()
    return jsonify(v=hashlib.sha256(str((citas, avisos)).encode()).hexdigest())


@app.route("/medicos", methods=["GET", "POST"])
@solo_clinica
def medicos():
    """Activar o desactivar médicos y turnos, antes de comenzar y cuando cambie."""
    if request.method == "POST":
        if request.form.get("medico"):
            q("UPDATE medicos SET activo=1-activo WHERE id=%s", (request.form.get("medico", type=int),))
        else:
            q("UPDATE disponibilidad SET activo=1-activo WHERE id=%s", (request.form.get("turno", type=int),))
        return redirect(url_for("medicos"))
    lista = q("SELECT * FROM medicos ORDER BY id").fetchall()
    for m in lista:
        m["turnos"] = q("SELECT * FROM disponibilidad WHERE medico_id=%s ORDER BY dia, hora_inicio",
                        (m["id"],)).fetchall()
        for t in m["turnos"]:
            t["ini"], t["fin"] = a_hora(t["hora_inicio"]), a_hora(t["hora_fin"])
    return render_template("medicos.html", lista=lista)


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
