# Citas médicas · creada por DOUGS APONTE (info@Qvantor.es)

## Cómo funciona
1. La clínica entra al panel, elige fecha y médico, y guarda la cita.
2. Al guardar, la app muestra un **código de 6 cifras**. La clínica se lo da al paciente.
3. El paciente entra en **su-dominio/mi-cita**, escribe teléfono y código, y confirma, cancela o cambia la hora.
   El panel se actualiza solo en unos segundos. El enlace por WhatsApp sigue como opción.
4. El panel muestra los pacientes en orden y avisa de cancelaciones y cambios.
5. Pasado el plazo (30 minutos antes), quien no respondió sale como "Sin confirmar, llamar".
   La cita no se borra sola: decide la clínica.

## Probarla en esta computadora (Windows)
1. Instale Python (python.org) y MySQL Server (dev.mysql.com/downloads/installer). Apunte la clave de root.
2. Descomprima la carpeta y haga doble clic en **iniciar_windows.bat**.
3. Escriba la clave de MySQL, invente la del panel y abra http://localhost:5000

La base de datos se llama **citas_clinicas_app** y se crea sola.

## Ponerla en marcha en un servidor (MySQL)
    pip install -r requirements.txt
    # variables obligatorias
    export DB_HOST=... DB_USER=... DB_PASS=... DB_NAME=...
    export CLINICA_CLAVE="una clave larga" CLAVE_SECRETA="texto largo al azar"
    export CLINICA_NOMBRE="Mi Clínica" URL_PUBLICA="https://su-dominio"
    python3 crear_base.py          # una sola vez
    gunicorn app:app               # en el servidor, siempre con HTTPS

En Railway u otro servicio con intermediario, ponga DETRAS_DE_PROXY=1.

Opcionales: ZONA_HORARIA (por defecto Europe/Madrid) y, para recibir los avisos por correo,
CLINICA_CORREO, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS.

El hosting web compartido normal no suele ejecutar apps Python: hace falta un servidor o
plataforma que sí lo haga, con MySQL, en la Unión Europea.

## Antes de usar pacientes reales
- Contrato de encargado del tratamiento con la clínica y aviso de privacidad para el paciente.
- Copias de seguridad de la base de datos.
- Revisión por un especialista en protección de datos.
