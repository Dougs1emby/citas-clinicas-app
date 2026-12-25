"""Arranca la app en esta computadora. Crea la base de datos local si no existe.
Las claves se escriben en pantalla cada vez y no se guardan en ningún archivo."""
import getpass, os, sys

import pymysql

BASE = "citas_clinicas_app"      # MySQL no admite bien espacios ni guiones en el nombre

usuario = os.environ.get("DB_USER", "root")
clave_db = getpass.getpass(f"Clave de MySQL del usuario {usuario}: ")
try:
    con = pymysql.connect(host="localhost", user=usuario, password=clave_db, autocommit=True)
except pymysql.err.OperationalError as error:
    sys.exit(f"No pude conectar con MySQL. ¿Está instalado y encendido?\n{error}")
con.cursor().execute(f"CREATE DATABASE IF NOT EXISTS {BASE} CHARACTER SET utf8mb4")
con.close()

clave_panel = getpass.getpass("Invente una clave para entrar al panel de la clínica: ")
if len(clave_panel) < 8:
    sys.exit("La clave del panel debe tener al menos 8 caracteres.")
os.environ.update(DB_USER=usuario, DB_PASS=clave_db, DB_NAME=BASE, HTTPS="0",
                  CLINICA_CLAVE=clave_panel)
os.environ.setdefault("CLINICA_NOMBRE", "Clínica Demo")

import crear_base                # crea las tablas y los médicos de ejemplo
from app import app

print("\nPanel de la clínica:  http://localhost:5000")
print("Página del paciente:  http://localhost:5000/mi-cita")
print("Para apagar: Ctrl + C\n")
app.run(port=5000)
