"""Crea las tablas y carga los médicos de ejemplo del Excel. Se ejecuta una sola vez."""
from datetime import time
from app import app, q

TABLAS = [
 """CREATE TABLE IF NOT EXISTS medicos (id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL, especialidad VARCHAR(80) NOT NULL, activo TINYINT NOT NULL DEFAULT 1)""",
 """CREATE TABLE IF NOT EXISTS disponibilidad (id INT AUTO_INCREMENT PRIMARY KEY, medico_id INT NOT NULL,
    dia TINYINT NOT NULL, turno VARCHAR(10) NOT NULL, hora_inicio TIME NOT NULL, hora_fin TIME NOT NULL,
    activo TINYINT NOT NULL DEFAULT 1, FOREIGN KEY (medico_id) REFERENCES medicos(id))""",
 # 'ocupa' impide dos citas activas del mismo médico a la misma hora
 """CREATE TABLE IF NOT EXISTS citas (id INT AUTO_INCREMENT PRIMARY KEY, medico_id INT NOT NULL,
    fecha DATE NOT NULL, hora TIME NOT NULL, paciente VARCHAR(120) NOT NULL, telefono VARCHAR(20) NOT NULL,
    estado VARCHAR(12) NOT NULL DEFAULT 'Programada', reprogramada TINYINT NOT NULL DEFAULT 0,
    token VARCHAR(40) NOT NULL UNIQUE, codigo CHAR(6) NOT NULL UNIQUE, creado TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, intentos TINYINT NOT NULL DEFAULT 0, bloqueada_hasta DATETIME NULL,
    ocupa TINYINT AS (IF(estado='Cancelada', NULL, 1)) STORED,
    UNIQUE KEY sin_duplicados (medico_id, fecha, hora, ocupa),
    FOREIGN KEY (medico_id) REFERENCES medicos(id))""",
 """CREATE TABLE IF NOT EXISTS avisos (id INT AUTO_INCREMENT PRIMARY KEY, cita_id INT NOT NULL,
    tipo VARCHAR(20) NOT NULL, texto VARCHAR(400) NOT NULL, creado DATETIME NOT NULL,
    visto TINYINT NOT NULL DEFAULT 0)""",
]
MEDICOS = [("Dra. Ana Torres", "Medicina General", 1), ("Dr. Carlos Ruiz", "Pediatría", 1),
           ("Dra. Laura Méndez", "Ginecología", 1), ("Dr. Miguel Herrera", "Cardiología", 0),
           ("Dra. Sofía Castro", "Dermatología", 0)]

with app.app_context():
    for sql in TABLAS:
        q(sql)
    if q("SELECT COUNT(*) AS n FROM medicos").fetchone()["n"] == 0:
        for nombre, esp, activo in MEDICOS:
            mid = q("INSERT INTO medicos (nombre, especialidad, activo) VALUES (%s,%s,%s)",
                    (nombre, esp, activo)).lastrowid
            for dia in range(1, 7):
                turnos = ([("Mañana", time(8), time(13))] if dia == 6 else          # sábado: 15 cupos
                          [("Mañana", time(8), time(12, 20)), ("Tarde", time(14), time(18))])  # 13 y 12
                for turno, ini, fin in turnos:
                    q("""INSERT INTO disponibilidad (medico_id, dia, turno, hora_inicio, hora_fin)
                         VALUES (%s,%s,%s,%s,%s)""", (mid, dia, turno, ini, fin))
    print("Base de datos lista.")
