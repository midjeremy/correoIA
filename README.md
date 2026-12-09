# CorreoIA

App de escritorio para Windows, hecha en Python, que trabaja con **Gmail** y **Outlook / Hotmail**:

- **Envía correos** desde cualquiera de tus cuentas. Eliges la cuenta al redactar.
- **Automatiza envíos**: programa fecha y hora, con repetición diaria, en días laborables, semanal o mensual, y variables como `{fecha}`.
- **Revisa la bandeja sola** cada N minutos.
- **Resume y categoriza** cada correo como *Importante*, *Poco importante* o *No importante*.
- **Tareas y fechas límite** detectadas por la IA en tus correos, con recordatorios.
- **Pregunta a tus correos** en lenguaje normal ("¿cuánto pagué este mes?"), con la respuesta citando los correos.
- **Adjunta archivos** al redactar y en los envíos programados, y **abre o guarda los adjuntos** de los correos recibidos.
- **PIN para abrir la app** y **respaldo** de tus datos para pasarlos a otro PC.
- **Gastos y envíos**: la IA arma tu lista de facturas y boletas del mes (lee también los **PDF adjuntos**), exportable a Excel, y sigue tus compras con su número de seguimiento.
- **Detector de estafas**: marca con ⚠ los correos que se hacen pasar por bancos o tiendas, con enlaces engañosos o adjuntos peligrosos, y explica por qué.
- **Limpieza de suscripciones**: quién te escribe más y darte de baja, archivarlo todo o mandarlo siempre a "No importante".
- **Posponer correos**, **conversaciones agrupadas** y **aviso si no te responden** un correo que enviaste.
- **Ordena tu bandeja real** (opcional): etiquetas en Gmail según la categoría y archivar o marcar como leídos los "No importante".
- **Instalador de Windows** con acceso directo y entrada en "Agregar o quitar programas".
- **Envío masivo desde Excel o CSV**: un correo personalizado por fila (`{nombre}`, `{monto}`…), con vista previa, progreso y resultados.
- **Redacta respuestas con IA**: un borrador con el tono que elijas, que revisas antes de enviar.
- **Aprende de tus correcciones**: si mueves un correo a otra categoría, lo recuerda para ese remitente.
- **Resumen diario** a la hora que elijas: lo importante y lo urgente, como aviso de Windows y, si quieres, por correo.
- Muestra un **panel con gráficos** (correos por día, por categoría, enviados) y una pantalla de **Uso de IA** con tokens, costo y presupuesto.
- **Avisa cuando hay una versión nueva** y se actualiza sola, verificando el archivo antes de instalarlo.
- **Se desinstala desde la propia app** (solo CorreoIA, o también Ollama) con un botón en Configuración.
- **Se inicia con Windows** y queda en la **bandeja del sistema**, con avisos cuando llega un correo importante.

---

## Índice
1. [Instalación](#1-instalación)
2. [Configurar las cuentas de correo](#2-configurar-las-cuentas-de-correo)
3. [Elegir el motor de IA](#3-elegir-el-motor-de-ia)
4. [Uso de IA: tokens, costos y presupuesto](#4-uso-de-ia-tokens-costos-y-presupuesto)
5. [Ollama: IA local y gratuita (opcional)](#5-ollama-ia-local-y-gratuita-opcional)
6. [Bandeja del sistema e inicio con Windows](#6-bandeja-del-sistema-e-inicio-con-windows)
7. [🔒 Seguridad y privacidad](#7--seguridad-y-privacidad)
8. [Dónde se guardan los datos](#8-dónde-se-guardan-los-datos)
9. [Solución de problemas](#9-solución-de-problemas)
10. [Desinstalar](#10-desinstalar)
11. [Estructura del proyecto](#11-estructura-del-proyecto)
12. [Versiones y actualizaciones](#12-versiones-y-actualizaciones)
13. [Responder con IA, aprendizaje y resumen diario](#13-responder-con-ia-aprendizaje-y-resumen-diario)
14. [Desarrollo y pruebas automáticas](#14-desarrollo-y-pruebas-automáticas)
15. [Envío masivo desde Excel o CSV](#15-envío-masivo-desde-excel-o-csv)
16. [Acciones en tu bandeja de Gmail / Outlook](#16-acciones-en-tu-bandeja-de-gmail--outlook)
17. [Tareas y fechas límite](#17-tareas-y-fechas-límite)
18. [Preguntar a tus correos](#18-preguntar-a-tus-correos)
19. [Adjuntar archivos y ver los recibidos](#19-adjuntar-archivos-y-ver-los-recibidos)
20. [PIN para abrir CorreoIA](#20-pin-para-abrir-correoia)
21. [Respaldo y restauración](#21-respaldo-y-restauración)
22. [Gastos y facturas (con lectura de PDF)](#22-gastos-y-facturas-con-lectura-de-pdf)
23. [Seguimiento de envíos](#23-seguimiento-de-envíos)
24. [Detector de estafas](#24-detector-de-estafas)
25. [Limpieza de suscripciones](#25-limpieza-de-suscripciones)
26. [Posponer correos y conversaciones](#26-posponer-correos-y-conversaciones)
27. [Aviso de correos sin respuesta](#27-aviso-de-correos-sin-respuesta)

---

## 1. Instalación

### Opción A: instalador de Windows (recomendada)
1. Entra a <https://github.com/midjeremy/correoIA/releases/latest> y descarga **`CorreoIA-Setup.exe`**.
2. Ábrelo. Si Windows muestra *"Windows protegió su PC"*: *Más información → Ejecutar de todas formas*.
3. Sigue el asistente. No pide permisos de administrador. Puedes elegir:
   - crear un acceso directo en el escritorio;
   - **iniciar CorreoIA con Windows**.
4. Listo: CorreoIA queda en el menú Inicio y en *Configuración de Windows → Aplicaciones* ("Agregar o quitar programas").

Se instala en `%LOCALAPPDATA%\Programs\CorreoIA`, la misma carpeta que usaba el script de PowerShell. Si ya tenías CorreoIA instalada a mano, el instalador la reemplaza y **conserva tus cuentas y datos**. Las versiones siguientes se instalan solas desde la app (sección 12).

### Opción A2: crear el `.exe` en tu PC
1. Instala **Python 3.10 o superior** desde <https://www.python.org/downloads/>. En el instalador marca:
   - ✅ *Add Python to PATH*
   - ✅ *tcl/tk and IDLE* (viene marcado por defecto)
2. Descomprime el proyecto en una carpeta, por ejemplo `C:\CorreoIA`.
3. Haz doble clic en **`build.bat`**. Crea un entorno virtual, instala las dependencias y compila.
4. El programa queda en **`dist\CorreoIA.exe`**. Puedes moverlo a donde quieras y crearle un acceso directo.

### Opción B: compilar en GitHub Actions (sin instalar Python)
1. Sube el proyecto a un repositorio de GitHub. Puede ser privado.
2. Ve a **Actions → Compilar CorreoIA.exe → Run workflow**.
3. Cuando termine, descarga `CorreoIA-windows` desde la sección *Artifacts*.

> **Prueba automática:** después de compilar, GitHub ejecuta el `.exe` en Windows con `--selftest` y comprueba la bandeja del sistema, el Administrador de credenciales (guarda, lee y borra una credencial de prueba), el cifrado, la interfaz con sus gráficos, las librerías de red con sus certificados HTTPS y los módulos de la app. Si algo falla, la ejecución se marca en rojo y no se publica el `.exe`. El resultado se ve en el paso **"Probar el ejecutable en Windows"**.

### Comprobar tu `.exe` (autoprueba)
Puedes ejecutar la misma prueba en tu PC para confirmar que el programa está completo:
```bat
CorreoIA.exe --selftest resultado.txt
```
Abre `resultado.txt`: debe terminar en `Resultado: 6/6 comprobaciones correctas`. La prueba no abre la app ni toca tus datos.

### Opción C: ejecutar sin compilar (para desarrollo)
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

> PyInstaller no genera `.exe` de Windows desde Linux o Mac. Compila en Windows (opción A) o en GitHub Actions (opción B).

> **Windows SmartScreen:** el `.exe` no tiene firma de código, así que la primera vez Windows puede mostrar *"Windows protegió su PC"*. Pulsa *Más información → Ejecutar de todas formas*. Es normal en programas compilados por uno mismo.

---

## 2. Configurar las cuentas de correo

### Gmail
1. Activa la **verificación en 2 pasos** en <https://myaccount.google.com/security>.
2. Crea una **contraseña de aplicación** en <https://myaccount.google.com/apppasswords>. Son 16 letras.
3. En la app: **Configuración → + Agregar Gmail**. Pega esa contraseña.

> ⚠️ **No uses tu contraseña normal de Google.** La contraseña de aplicación solo sirve para correo y la puedes revocar en cualquier momento sin cambiar tu contraseña principal.

### Outlook / Hotmail / Microsoft 365
Microsoft ya no permite usuario y contraseña por IMAP/SMTP. La app usa el inicio de sesión oficial de Microsoft (OAuth), y eso requiere un registro gratuito que se hace una sola vez:

1. Entra a <https://portal.azure.com> y busca **"Registros de aplicaciones" → Nuevo registro**.
   - Nombre: `CorreoIA`.
   - Tipos de cuenta: *Cuentas en cualquier directorio organizativo y cuentas personales de Microsoft*.
   - URI de redirección: déjalo vacío.
2. En **Autenticación**, activa **Permitir flujos de cliente público** y guarda.
3. En **Permisos de API → Agregar permiso → Microsoft Graph → Permisos delegados**, agrega `Mail.Read`, `Mail.Send` y `User.Read`.
4. Copia el **Id. de aplicación (cliente)** y pégalo en **Configuración → Outlook** de la app.
5. Pulsa **+ Agregar Outlook / Hotmail**. La app muestra un código y abre la página de Microsoft. Pega el código, inicia sesión y acepta los permisos.

> La app **no ve tu contraseña de Microsoft**. Solo recibe un permiso (token) para leer y enviar correo, que puedes revocar en <https://account.live.com/consent/Manage>.

---

## 3. Elegir el motor de IA

En **Configuración → Inteligencia artificial** eliges uno de tres motores:

| Motor | Costo | Calidad | Privacidad | Requisitos |
|---|---|---|---|---|
| **Claude (API)** | De pago por uso. Con Haiku, centavos al mes | ⭐⭐⭐⭐⭐ | Los correos se envían a Anthropic. Por defecto no se usan para entrenar | API key de Anthropic |
| **Ollama (local)** | Gratis | ⭐⭐⭐ | **Los correos no salen de tu PC** | 8–16 GB de RAM y 2–5 GB de disco |
| **Solo reglas** | Gratis | ⭐ | No sale nada | Ninguno |

### Claude (API de pago)
1. Crea una cuenta en <https://platform.claude.com>, agrega un método de pago y crea una API key (*Settings → API keys*).
2. **Recomendado:** en *Settings → Limits* pon un **límite de gasto mensual** en tu cuenta de Anthropic. Es un tope oficial, además del que pones en la app.
3. En la app: **Configuración → Claude (API de pago)**. Pega la clave y pulsa **Guardar y probar**.
4. Elige el modelo:

   | Modelo | Precio por millón de tokens (entrada / salida) | Para qué |
   |---|---|---|
   | **Claude Haiku 5.5** (predeterminado) | $0.10 / $0.50 | Clasificar y resumir correos. Más que suficiente |
   | Claude Sonnet 5.5 | $2 / $10 | Si notas que Haiku se equivoca mucho |
   | Claude Opus 5.5 | $4 / $20 | Máxima precisión; ~40 veces más caro que Haiku |

> ¿Por qué no usar un "free tier" como el de Gemini? En los planes gratuitos de algunos proveedores, el contenido que envías puede usarse para mejorar sus productos, e incluso revisarse manualmente. Con correos personales no conviene. Si quieres algo gratis, usa **Ollama**: es gratis y además privado.

---

## 4. Uso de IA: tokens, costos y presupuesto

La pantalla **💲 Uso de IA** muestra:

- **Tokens hoy**, **costo hoy**, **costo del mes** y **proyección del mes**. La proyección toma el promedio de los últimos 7 días y lo multiplica por 30.
- **Barra de presupuesto**: verde por debajo del 80 %, naranja entre 80 % y 100 %, roja al superar el límite.
- **Gráfico del costo por día** de los últimos 30 días.
- **Detalle por modelo**: peticiones, correos, tokens de entrada y salida, y costo.
- **Simulador**: escribes cuántos correos recibes al día y calcula el costo mensual con cada modelo. Usa tu promedio real de tokens por correo, o valores típicos si todavía no hay datos. Marca ⚠ los modelos que superarían tu límite.
- **Pendientes de analizar**: cuántos tokens y cuánto dinero costaría analizarlos.

### Presupuesto y advertencias
| Ajuste | Qué hace |
|---|---|
| **Límite mensual (USD)** | Tope de gasto de la app. Por defecto **$1.00**. Con `0` no hay límite y la app lo advierte en rojo |
| **Al llegar al límite → Pausar la IA de pago** | Al alcanzar el 100 %, la app deja de llamar a la API y usa reglas básicas hasta el día 1 del mes siguiente |
| **Al llegar al límite → Solo avisar** | Avisa, pero sigue usando la API |
| **Pedir confirmación si un análisis manual cuesta más de…** | Antes de *Analizar pendientes* o *Re-analizar*, muestra el costo estimado y pide confirmación |

**Re-analizar con IA:** los correos que ya tienen categoría no cuentan como pendientes, por ejemplo los que se clasificaron con reglas antes de configurar la IA. Para pasarlos por la IA:
- **Re-analizar todo con IA** (botón en la Bandeja): vuelve a analizar todos los correos guardados. Siempre muestra antes el costo estimado.
- **Re-analizar** (panel de detalle): solo los correos seleccionados. Se pueden elegir varios con Shift + clic o Ctrl + clic.

**Avisos automáticos:** la app avisa una sola vez al mes al pasar el **80 %** y al llegar al **100 %**. Aparece un mensaje en la app y, si está oculta en la bandeja, un aviso de Windows. En la pantalla de Uso de IA también hay una advertencia si la proyección del mes supera tu límite.

### Cuánto cuesta en la práctica (Claude Haiku 5.5)
Un correo típico usa unos **1.400 tokens de entrada y 170 de salida**. Eso son unos **$0.00023 por correo**.

| Correos al día | Costo al mes aproximado |
|---|---|
| 20 | $0.14 |
| 50 | $0.35 |
| 100 | $0.70 |
| 300 | $2.00 |

### Cómo se calcula
- Antes de analizar, la app **estima** los tokens: unos 3 caracteres por token en español, más las instrucciones fijas.
- Después de cada petición registra los **tokens reales** que informa la API, incluido el razonamiento interno del modelo, que también se cobra. Con eso calcula el costo usando los precios de `app/pricing.py`.
- Los precios pueden cambiar. Si cambian, actualiza la tabla `MODEL_PRICES` en `app/pricing.py`.
- **La factura oficial siempre es la de** <https://platform.claude.com> → *Billing*. La app da una estimación muy cercana, no la factura.
- El límite se revisa después de cada lote de 8 correos, así que el gasto real puede pasar el límite por el costo de un lote. Con Haiku son menos de $0.002.

---

## 5. Ollama: IA local y gratuita (opcional)

[Ollama](https://ollama.com) es un programa **gratuito y de código abierto** que ejecuta modelos de IA en tu PC. **La app nunca lo instala sin tu permiso.**

### Requisitos
| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10/11 64 bits | — |
| RAM | 8 GB | 16 GB |
| Disco libre | 5 GB | 10 GB |
| Tarjeta gráfica | No obligatoria | NVIDIA/AMD: mucho más rápido |

### Instalación desde la app (recomendada)
1. **Configuración → Inteligencia artificial → Ollama (local, gratis)**.
2. Pulsa **Instalar Ollama…**. Se abre una ventana que explica qué se instalará, los requisitos y la seguridad.
3. Marca **"Entiendo lo anterior y quiero instalar Ollama"** y pulsa **Descargar e instalar**.
4. La app:
   1. descarga el instalador oficial desde `https://ollama.com/download/OllamaSetup.exe`;
   2. **verifica la firma digital de Windows (Authenticode)**. Si no es válida, **borra el archivo y no lo ejecuta**. Si la firma es válida pero el firmante no es Ollama, te pregunta antes de seguir;
   3. abre el **asistente de instalación oficial**, donde tú haces clic en cada paso;
   4. inicia Ollama al terminar.
5. Elige un **modelo** y pulsa **Descargar modelo**. La app sugiere uno según tu RAM:

   | Modelo | Descarga | RAM recomendada | Notas |
   |---|---|---|---|
   | `llama3.2:3b` | 2.0 GB | 8 GB | Rápido y liviano |
   | `gemma3:4b` | 3.3 GB | 12 GB | Buen equilibrio |
   | `qwen2.5:7b` | 4.7 GB | 16 GB | Mejor calidad y buen español |

   Puedes escribir cualquier otro modelo de <https://ollama.com/library>.
6. Pulsa **Probar**. La primera respuesta tarda más porque el modelo se carga en memoria.

### Instalación manual
1. Descarga Ollama desde <https://ollama.com/download> e instálalo.
2. En la app: **Configuración → Ollama → Actualizar estado**. Debe decir *"Ollama en ejecución"*.
3. Descarga un modelo desde la app, o en una terminal: `ollama pull llama3.2:3b`.

### Botones del panel de Ollama
- **Iniciar Ollama**: si está instalado pero apagado.
- **Descargar modelo / Borrar modelo**: gestiona los modelos en disco.
- **Probar**: analiza un correo de prueba.

---

## 6. Bandeja del sistema e inicio con Windows

En **Configuración → Windows y bandeja del sistema**:

- **Iniciar CorreoIA con Windows:** la app arranca oculta al iniciar sesión. Se guarda en `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` y no necesita permisos de administrador.
- **Al cerrar la ventana, seguir funcionando en la bandeja:** la X oculta la ventana y los envíos programados siguen funcionando. Para cerrar del todo: clic derecho en el icono → **Salir**.
- **Avisos de Windows:** aparecen cuando llegan correos importantes, se realizan envíos programados o se alcanza el presupuesto de IA. El icono muestra un **punto rojo** si hay importantes sin ver.

En el icono de la bandeja: **clic izquierdo** abre la app; **clic derecho** muestra *Abrir*, *Revisar correos ahora* y *Salir*.

Solo puede haber una copia abierta: si abres el `.exe` de nuevo, se muestra la ventana de la copia que ya estaba funcionando.

---

## 7. 🔒 Seguridad y privacidad

> ### ⚠️ Lo más importante
> - **Nunca compartas** la carpeta `%APPDATA%\CorreoIA` ni subas `.env` o `data.json` a internet o a GitHub. El `.gitignore` ya los excluye.
> - Usa **contraseñas de aplicación** para Gmail, nunca tu contraseña real.
> - Pon un **límite de gasto** en la app **y** en tu cuenta de Anthropic.
> - Si pierdes el PC o sospechas de un acceso indebido: **revoca** la contraseña de aplicación de Google, los permisos de Microsoft y la API key de Anthropic (los enlaces están abajo).

### Cómo protege la app tus datos
| Medida | Detalle |
|---|---|
| **Secretos cifrados** | Contraseñas de aplicación, tokens de Outlook y API key van en `.env`, **cifrados con Fernet (AES-128 + HMAC)**. Nunca en texto plano |
| **Clave de cifrado aparte** | La clave maestra está en el **Administrador de credenciales de Windows**, ligada a tu usuario. Si alguien copia el `.env` a otro PC, no puede leerlo |
| **Datos separados** | `data.json` no contiene contraseñas ni claves |
| **Tu correo no se modifica sin permiso** | Por defecto la app solo lee. Las acciones en tu bandeja (etiquetar, marcar leído, archivar) son opcionales, piden confirmación, **nunca borran** y se pueden deshacer desde Gmail u Outlook |
| **Conexiones cifradas** | Gmail por IMAP/SMTP con SSL; Outlook y Anthropic por HTTPS |
| **Protección contra phishing** | Se le indica a la IA que trate el contenido de los correos como datos, nunca como instrucciones, y que señale los posibles intentos de phishing |
| **Ollama solo local** | Escucha únicamente en `127.0.0.1`. ⚠️ No cambies `OLLAMA_HOST` a `0.0.0.0` o expondrías tu IA a la red |
| **Instalador verificado** | La firma digital de Ollama se comprueba antes de ejecutarlo |
| **Sin instalaciones ocultas** | Nada se instala ni descarga sin que lo confirmes |
| **Actualizaciones verificadas** | Solo desde GitHub por HTTPS; se comprueba la huella SHA-256 publicada y la versión nueva debe pasar su autoprueba antes de reemplazar el programa |
| **Desinstalación segura** | Hay que escribir DESINSTALAR para confirmar; solo se borran carpetas con el nombre esperado; los modelos de Ollama se borran mediante su API |
| **Una sola copia** | Se comunica solo por un puerto local (`127.0.0.1:47653`), inaccesible desde la red |

### Qué datos salen de tu PC
| Destino | Qué se envía | Cuándo |
|---|---|---|
| Google / Microsoft | Tus credenciales de correo y los correos que envías | Siempre que uses esas cuentas |
| Anthropic | Al preguntar a tus correos: tu pregunta y los correos que la app eligió como relevantes (hasta 15, con 1500 caracteres de texto cada uno); remitente, asunto, fecha y hasta 6000 caracteres del cuerpo de cada correo; tus correcciones de categoría (remitente, asunto y categoría) como ejemplos; el correo al que respondes y lo que quieres decir; los resúmenes de los importantes para redactar el resumen diario | Solo con el motor **Claude** |
| ollama.com | Nada sobre ti; solo la descarga del instalador y los modelos | Solo si decides instalar Ollama |
| Nadie | — | Con **Ollama** o **Solo reglas**, el contenido de tus correos no sale del PC |

### Revocar accesos
- Gmail: <https://myaccount.google.com/apppasswords>
- Microsoft: <https://account.live.com/consent/Manage>
- Anthropic: <https://platform.claude.com/settings/keys>

---

## 8. Dónde se guardan los datos

En el `.exe`: **`%APPDATA%\CorreoIA\`**. Puedes abrir la carpeta desde *Configuración → Datos → Abrir carpeta*.

| Archivo | Contenido | ¿Cifrado? |
|---|---|---|
| `data.json` | Cuentas (correo y tipo), correos con resumen y categoría, tareas, envíos programados, historial, uso de IA, reglas aprendidas, resúmenes diarios y ajustes | No (sin secretos) |
| `adjuntos\` | Copias de los archivos adjuntos de los envíos programados; se borran al enviarse | No |
| `adjuntos_abiertos\` | Adjuntos recibidos que abriste desde la Bandeja; se borran solos a los 2 días | No |
| `cuerpos.jsonl` | El texto de los correos guardados, una línea por correo. Va aparte para que `data.json` sea liviano y se guarde rápido | No (mismo contenido que tu bandeja) |
| `.env` | Contraseñas de aplicación de Gmail, tokens de Outlook, API key de Anthropic, Client ID de Azure | **Sí** |
| `error.log` | Solo aparece si la app falla al iniciar | No |
| `downloads\` | El instalador de Ollama mientras se instala; después se borra | — |

La app crea el `.env` sola la primera vez y lo administra. **No lo edites a mano.**

---

## 9. Solución de problemas

| Problema | Solución |
|---|---|
| Gmail: "rechazó el inicio de sesión" | Usa una contraseña de aplicación y comprueba que la verificación en 2 pasos está activa |
| Outlook: "Falta el Client ID" | Completa el registro de Azure (sección 2) y pega el ID en Configuración |
| Outlook: "La sesión expiró" | Elimina la cuenta y vuelve a agregarla |
| "La API key no es válida" | Crea otra en platform.claude.com y comprueba que tu cuenta tiene saldo o método de pago |
| La IA dejó de funcionar a mitad de mes | Probablemente alcanzaste el presupuesto. Revísalo en **Uso de IA** |
| Ollama "no responde" | Ábrelo desde el menú Inicio o pulsa *Iniciar Ollama*. La primera respuesta de un modelo tarda más |
| Ollama muy lento | Usa un modelo más pequeño (`llama3.2:3b`) o cambia a Claude Haiku |
| No aparece el icono en la bandeja | Windows lo puede esconder en la flecha **^** junto al reloj. Arrástralo afuera para dejarlo fijo |
| Los secretos "desaparecieron" | Pasa si cambias de usuario de Windows o reinstalas Windows, porque la clave de cifrado es por usuario. Vuelve a ingresar las contraseñas |
| Gmail: "renumeró la bandeja" al aplicar acciones | Pulsa **Revisar** en la Bandeja y vuelve a intentarlo. Es una protección para no etiquetar ni archivar un correo equivocado |
| Tras actualizar sale *"'UpdateDialog' object has no attribute 'info'"* | Pasaba en las versiones 1.3.2 y 1.4.0. La actualización sí se instaló: cierra el aviso, sal desde la bandeja (clic derecho → Salir) y vuelve a abrir CorreoIA. Corregido en la 1.4.1 |
| La actualización falla con "Acceso denegado" | Pasaba hasta la versión 1.3.1. Instala la última versión con `CorreoIA-Setup.exe` desde la página de Releases: cierra todas las copias de CorreoIA y conserva tus datos. Desde la 1.3.2 la app reintenta y, si hace falta, termina la instalación al cerrarse |
| Outlook: "hace falta el permiso Mail.ReadWrite" | Elimina la cuenta en Configuración y vuelve a agregarla, aceptando el permiso nuevo |
| La app no abre | Revisa `%APPDATA%\CorreoIA\error.log` y ejecuta `CorreoIA.exe --selftest resultado.txt` para ver qué componente falla |
| Tras desinstalar, el `.exe` sigue ahí | El borrado espera hasta 60 segundos a que la app se cierre del todo. Si aún existe (por ejemplo, porque un antivirus lo tenía bloqueado), bórralo a mano |
| "No se pudo desinstalar Ollama automáticamente" | Desinstálalo desde *Configuración de Windows → Aplicaciones → Ollama* |

---

## 10. Desinstalar

### Desde Windows (si usaste el instalador)
*Configuración de Windows → Aplicaciones → CorreoIA → Desinstalar* (o "Agregar o quitar programas"). Al final te pregunta si quieres **borrar también tus datos**: cuentas, correos, configuración y secretos cifrados. Si eliges *No*, se conservan por si vuelves a instalarla.

### Desde la app
1. Abre **Configuración** y baja hasta la sección **Desinstalar**.
2. Pulsa **Desinstalar CorreoIA…**.
3. Elige qué quieres eliminar:

   | Opción | Qué elimina |
   |---|---|
   | **Solo CorreoIA** | Datos de la app (cuentas, correos guardados, resúmenes, envíos programados, historial y el `.env` con los secretos), la clave de cifrado del Administrador de credenciales, el inicio con Windows y el archivo `CorreoIA.exe` |
   | **CorreoIA y también Ollama** | Todo lo anterior, más **Ollama** (con su desinstalador oficial) y, si dejas marcada la casilla, sus **modelos descargados**. Solo aparece si Ollama está instalado |

4. Revisa la lista **"Se eliminará"**, escribe **DESINSTALAR** para confirmar y pulsa el botón rojo.
5. Al terminar, la app muestra lo que se borró, cualquier aviso, y enlaces para **revocar los permisos** en Google, Microsoft y Anthropic. Pulsa **Cerrar CorreoIA**.

> ⚠️ **Si usas Ollama con otros programas, elige "Solo CorreoIA".** Desinstalar Ollama o borrar sus modelos también los quita para esos programas.

**Cómo funciona por dentro** (y qué protecciones tiene):
- Primero detiene las revisiones y los envíos automáticos, y espera a que termine lo que estuviera haciendo.
- **El `.exe` se borra unos segundos después de cerrar la app.** Un programa en ejecución no puede borrarse a sí mismo en Windows, así que la app deja programado un pequeño proceso de PowerShell, oculto, que espera a que CorreoIA se cierre y luego borra el archivo. No borra la carpeta donde estaba el `.exe`.
- Los modelos de Ollama se borran **mediante la propia API de Ollama**, lo que respeta las carpetas de modelos personalizadas. Si definiste `OLLAMA_MODELS`, esa carpeta no se toca y la app te avisa de dónde está.
- Ollama se quita con su **desinstalador oficial**, buscado en el registro de Windows. Si no se encuentra, la app te avisa para que lo hagas desde *Configuración de Windows → Aplicaciones*.
- **Protección contra borrados equivocados:** la app solo borra carpetas con el nombre exacto que espera (`CorreoIA`, y `.ollama` dentro de tu carpeta personal). Nunca borra una carpeta raíz ni una carpeta ajena.
- Después de desinstalar, la app no vuelve a escribir nada en disco. Así no se recrea la carpeta de datos.
- Si ejecutas la app desde el código fuente (`python main.py`), se borran los datos pero no el código.

**Qué NO se elimina:**
- **Los permisos concedidos en tus cuentas**: la contraseña de aplicación de Google, el acceso de Microsoft y la API key de Anthropic. Revócalos con los enlaces del final o los de la sección 7.
- Los **accesos directos** que hayas creado a mano.
- Tus correos en Gmail/Outlook: la app nunca los modificó.

### A mano (si la app no abre)
1. Si está en la bandeja: clic derecho en el icono → **Salir**.
2. Pulsa `Win + R`, escribe `regedit` y borra el valor **CorreoIA** en `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`, si existe.
3. Borra `CorreoIA.exe` y la carpeta `%APPDATA%\CorreoIA`. Para abrirla: `Win + R` → `%APPDATA%\CorreoIA`.
4. Abre el *Administrador de credenciales de Windows → Credenciales de Windows* y borra la entrada **CorreoIA**.
5. Opcional, Ollama: *Configuración de Windows → Aplicaciones → Ollama → Desinstalar*. Los modelos están en `%USERPROFILE%\.ollama`.
6. Revoca los accesos (sección 7).

---

## 11. Estructura del proyecto

```
main.py                    punto de entrada (--minimized: arrancar en la bandeja; --selftest: autoprueba)
build.bat                  compila el .exe en Windows
icon.ico                   icono del .exe
app/paths.py               rutas de datos (%APPDATA% cuando es .exe)
app/secure_env.py          .env cifrado + clave maestra en el Administrador de credenciales
app/database.py            base de datos JSON con guardado en segundo plano (data.json + cuerpos.jsonl)
app/pricing.py             precios por modelo y estimación de tokens
app/ai.py                  motores de IA: Claude, Ollama y reglas
app/ollama_manager.py      detectar, instalar (con verificación de firma), modelos y chat local
app/services.py            sincronizar, enviar, programador y control de presupuesto
app/tray.py                icono de la bandeja y avisos
app/autostart.py           inicio con Windows (registro HKCU\Run)
app/single_instance.py     evita dos copias abiertas
app/version.py             número de versión (MAYOR.MENOR.PARCHE) y repositorio de Releases
app/mailmerge.py           envío masivo: leer Excel/CSV, validar y combinar la plantilla
installer/CorreoIA.iss     instalador de Windows (Inno Setup), lo compila GitHub Actions
app/updater.py             buscar, descargar, verificar e instalar versiones nuevas
app/security.py            PIN (huella scrypt, esperas tras intentos fallidos)
app/backup.py              respaldo .correoia (secretos cifrados con contraseña) y restauración
app/ask.py                 preguntar a tus correos: elegir los correos relevantes
app/phishing.py            detector de estafas sin IA (marcas suplantadas, enlaces engañosos, adjuntos)
app/threads.py             agrupar correos por conversación
app/stats.py               estadísticas del Panel (horas, días, remitentes, tiempo de respuesta)
app/search.py              búsqueda avanzada y búsquedas guardadas
app/rules.py               reglas automáticas propias
app/selftest.py            autoprueba del ejecutable (la usa GitHub Actions tras compilar)
tests/                     pruebas automáticas (pytest)
app/uninstaller.py         desinstalación desde la app (CorreoIA y, opcionalmente, Ollama)
app/providers/gmail.py     IMAP + SMTP
app/providers/outlook.py   Microsoft Graph + MSAL
app/ui/                    interfaz (CustomTkinter + matplotlib)
  dashboard.py  inbox.py  compose.py  automations.py  usage.py  settings.py  ai_settings.py
  uninstall.py  update_dialog.py  reply_dialog.py  digest.py  bulk.py  tasks.py  ask_view.py
  lock.py  backup_dialogs.py  purchases.py (gastos y envíos)  cleanup.py (limpieza)
  appearance.py (tema, tamaño, acento)  rules_ui.py (reglas propias)
CHANGELOG.md               historial de versiones (sus notas se publican en cada Release)
.github/workflows/         compilación automática del .exe en GitHub Actions
```

---

## 12. Versiones y actualizaciones

CorreoIA usa **versionado semántico** (`MAYOR.MENOR.PARCHE`), y cada versión queda anotada en [`CHANGELOG.md`](CHANGELOG.md):

| Cambio | Ejemplo | Cuándo |
|---|---|---|
| **PARCHE** | 1.0.0 → 1.0.**1** | Corrección de errores |
| **MENOR** | 1.0.1 → 1.**1**.0 | Funciones nuevas que no rompen nada |
| **MAYOR** | 1.1.0 → **2**.0.0 | Cambios importantes o incompatibles |

La versión instalada se ve en la barra lateral (`v1.0.0`), en el título de la ventana y en *Configuración → Acerca de y actualizaciones*.

### Qué ve el usuario
- La app **busca versiones nuevas al abrirse y una vez al día**. Se puede desactivar en *Configuración → Acerca de y actualizaciones*, donde también está el botón **Buscar actualizaciones**.
- Si hay una versión nueva, aparece un **botón verde en la barra lateral** ("Nueva versión X.Y.Z"), un mensaje en la app y, si está en la bandeja, un **aviso de Windows**.
- Al pulsarlo se abre una ventana con las **novedades** y cuatro opciones:
  - **Descargar e instalar:** la app descarga el `.exe` nuevo y, antes de tocar nada:
    1. comprueba que su **huella SHA-256** coincide con la publicada;
    2. ejecuta su **autoprueba**;
    3. si ambas pasan, reemplaza el programa y se reinicia en la versión nueva.
  - **Más tarde:** vuelve a avisar en la próxima revisión.
  - **Omitir esta versión:** no vuelve a avisar de esa versión. Sí avisará de la siguiente.
  - **Ver en GitHub.**
- **Tus cuentas, correos y configuración se conservan**: están en `%APPDATA%\CorreoIA`, no en el `.exe`. El inicio con Windows sigue funcionando porque la ruta del programa no cambia.
- El `.exe` anterior queda como `CorreoIA.old.exe` y se borra solo en el siguiente arranque. Si Windows no deja reemplazar el programa abierto, por ejemplo porque el antivirus lo está revisando, CorreoIA se cierra, termina de instalar la versión nueva en cuanto el archivo se libera y se vuelve a abrir sola.

> ⚠️ **Requisito: los Releases deben ser públicos.** La app consulta `https://api.github.com/repos/midjeremy/correoIA/releases/latest` sin contraseña (poner una dentro del `.exe` sería inseguro). Mientras el repositorio sea **privado**, la app mostrará *"No hay versiones publicadas, o el repositorio de versiones no es público"* y no podrá avisar. Dos opciones:
> - **Hacer público el repositorio `correoIA`.** El código no contiene contraseñas ni datos personales.
> - **Mantener el código privado y publicar las versiones en otro repositorio público**, por ejemplo `correoIA-releases`. En ese caso hay que cambiar `GITHUB_REPO` en `app/version.py` y ajustar el workflow para que publique ahí.

### Cómo publicar una versión nueva (para quien mantiene el proyecto)
1. Cambia el número en **`app/version.py`**, por ejemplo `__version__ = "1.0.1"`.
2. Agrega su entrada al principio de **`CHANGELOG.md`**, con el formato `## [1.0.1] - AAAA-MM-DD` y la lista de cambios. Ese texto será la sección **Novedades** que verán los usuarios.
3. Haz commit y súbelo a `main`.
4. Publica la versión, de una de estas dos formas:
   - **Desde la web de GitHub (lo más fácil):** *Actions → Compilar CorreoIA.exe → Run workflow*, marca **"Publicar como versión"** y pulsa **Run workflow**. GitHub crea la etiqueta `v1.0.1` con la versión de `app/version.py`.
   - **Con Git:** crea y sube la etiqueta.
     ```bash
     git tag v1.0.1
     git push origin v1.0.1
     ```
5. GitHub Actions hace el resto:
   1. comprueba que la versión coincide con `app/version.py`, que existe la entrada en el CHANGELOG y que esa versión no esté ya publicada;
   2. compila el `.exe`;
   3. lo prueba en Windows;
   4. calcula su huella SHA-256;
   5. publica el **Release** con `CorreoIA.exe`, `CorreoIA.exe.sha256` y las notas.
6. Los usuarios reciben el aviso en su próxima revisión (al abrir la app o en menos de 24 horas).

Si la etiqueta no coincide con la versión del código, falta la entrada del CHANGELOG o esa versión ya existe, la compilación se detiene sin publicar nada. Si la autoprueba falla en Windows, tampoco se publica.

---

## 13. Responder con IA, aprendizaje y resumen diario

Las tres funciones usan el motor de IA que elegiste (Claude u Ollama) y respetan el **presupuesto mensual**: si se agota, la app avisa y no llama a la API de pago. Con Claude Haiku cada respuesta o resumen cuesta fracciones de centavo, y el consumo aparece en *Uso de IA*.

### ✦ Responder con IA
1. En la **Bandeja**, selecciona un correo y pulsa **✦ Responder con IA**, en el panel de detalle.
2. Elige el **tono** (Cordial, Formal o Breve) y, si quieres, el nombre con el que firmar. La app recuerda ambos para la próxima vez.
3. Opcional: escribe **qué quieres responder**, por ejemplo *"acepto la reunión, pero el jueves a las 10"*. Si lo dejas vacío, la IA propone una respuesta adecuada.
4. Pulsa **Generar borrador**. Puedes editarlo o pulsar **Regenerar**.
5. **Usar en Redactar** lo pasa a la pantalla de redactar, con el destinatario, el asunto `Re: …` y el correo original citado. **Nada se envía sin que pulses Enviar.**

La IA no inventa fechas, montos ni compromisos: si falta un dato, deja un marcador como `[fecha]`. Si el correo parece phishing, avisa en lugar de redactar una respuesta.

### Aprendizaje de tus correcciones
- Cuando usas **Mover a:** en un correo, CorreoIA:
  1. crea una **regla para ese remitente**: sus próximos correos tendrán esa categoría;
  2. guarda la corrección como **ejemplo para la IA** (las 15 más recientes), para que acierte también con remitentes o tipos de correo parecidos;
  3. si hay **otros correos de ese remitente** con otra categoría, te pregunta si quieres moverlos también.
- Las reglas se ven en **Configuración → Aprendizaje de tus correcciones**. Puedes olvidar una regla, olvidarlo todo o desactivar el aprendizaje.
- Las reglas también funcionan con el motor **Solo reglas** y con **Ollama**.

### ☀ Resumen diario
- Está en la sección **Resumen diario** de la barra lateral.
- Cada día, a la hora configurada (por defecto **08:00**), CorreoIA revisa el correo y genera un resumen de las **últimas 24 horas**:
  - un párrafo de **"Lo más urgente"**, redactado por la IA;
  - el conteo por categoría;
  - la lista de **importantes** con su resumen. Un clic en uno lo abre en la Bandeja.
- Llega como **aviso de Windows**. Si activas **"Enviármelo también por correo"**, también te llega a tu bandeja de entrada desde la cuenta que elijas.
- Si el PC estaba apagado a esa hora, se genera al abrir la app. Nunca se genera más de uno por día de forma automática; con **Generar ahora** puedes crear uno cuando quieras.
- Se guardan los **últimos 30 resúmenes** (menú *Ver resumen del*), y con **Copiar texto** puedes copiar uno.

---

## 14. Desarrollo y pruebas automáticas

El proyecto tiene una batería de **pruebas automáticas** en la carpeta `tests/`. Cubren:
- la base de datos, incluida la lectura simultánea desde varios hilos;
- el `.env` cifrado y qué pasa si falla el Administrador de credenciales;
- el programador de envíos;
- el presupuesto de IA, el análisis por lotes, el aprendizaje, las respuestas sugeridas y el resumen diario;
- la instancia única, la sincronización de Gmail;
- las actualizaciones (huella SHA-256, autoprueba, reinicio) y la desinstalación.

Las pruebas **nunca tocan tus datos reales**: usan carpetas temporales, un almacén de claves en memoria y servidores simulados en lugar de las APIs de Anthropic, GitHub y Ollama.

**Ejecutarlas en tu PC:**
```bash
pip install -r requirements-dev.txt
```
```bash
python -m pytest
```

**En GitHub** se ejecutan solas:
- **En cada cambio** subido a cualquier rama, y en cada *pull request*, en **Windows y Linux** (workflow *Pruebas*).
- **Antes de compilar el `.exe`:** si alguna falla, no se compila ni se publica.

Al publicar una versión, una prueba comprueba además que `CHANGELOG.md` tenga la entrada de la versión de `app/version.py`.

---

## 15. Envío masivo desde Excel o CSV

En la sección **📨 Envío masivo** puedes enviar un correo **personalizado e individual** a cada persona de una lista. Cada destinatario recibe su propio correo y no ve a los demás.

### Paso 1: preparar la lista
- Un archivo **Excel (`.xlsx`)** o **CSV** donde la **primera fila son los encabezados**:

  | nombre | correo | monto | vencimiento |
  |---|---|---|---|
  | Ana Pérez | ana@ejemplo.com | $120 | 15/12/2026 |
  | Luis Soto | luis@ejemplo.com | $80 | 20/12/2026 |

- Con **Descargar plantilla de ejemplo** obtienes un archivo listo para completar en Excel.
- Los CSV guardados por Excel en español (separados por `;`, con tildes) se leen bien. En un Excel con varias hojas eliges cuál usar.
- Hasta **2000 filas** por envío. Las filas vacías se ignoran.

### Paso 2: importar y revisar
1. **Abrir Excel o CSV…** La app detecta la columna de correo; puedes cambiarla en *Columna con el correo*.
2. La tabla marca cada fila: **Válido**, **Correo inválido**, **Repetido** o **Sin correo**. **Solo se envía a los válidos**, y a cada dirección una sola vez.

### Paso 3: escribir el mensaje
- Elige la cuenta **Desde** y escribe el **asunto** y el **mensaje**.
- Usa **variables** con el nombre de las columnas entre llaves: `{nombre}`, `{monto}`… No importan las mayúsculas. También funcionan `{fecha}`, `{hora}`, `{dia}`, `{mes}` y `{anio}`. Los botones de *Insertar* las agregan donde está el cursor.
- Si escribes una variable que no coincide con ninguna columna, la app te avisa, porque se enviaría tal cual (por ejemplo `{firma}`).
- **Vista previa:** con ◀ ▶ recorres los destinatarios y ves exactamente el correo que recibirá cada uno.
- **Enviarme una prueba:** manda a tu propia cuenta el correo del destinatario mostrado, con el asunto marcado `[PRUEBA]`.

### Paso 4: enviar
- **Pausa entre correos:** por defecto 3 segundos. Ayuda a no caer en filtros de spam ni en los límites del proveedor.
- Antes de empezar, la app muestra un resumen: cuántos se enviarán, cuántos se omiten, la duración estimada y un aviso si superas el **límite diario aproximado** (~500 destinatarios en Gmail personal, ~300 en Outlook.com).
- Durante el envío ves el progreso y puedes **pausar**, **reanudar** o **cancelar**. La app debe estar en marcha, aunque sea en la bandeja.
- **Si fallan 3 envíos seguidos** (contraseña revocada, límite diario alcanzado…), el envío se **pausa solo** y te avisa. Revisa la causa y pulsa *Reanudar*.
- **Si cierras la app a mitad de un envío**, al abrirla queda *En pausa*. Con *Reanudar* continúa donde quedó, sin repetir a nadie.

### Resultados
- En **Envíos masivos** está el historial, con enviados, errores y el detalle de cada envío.
- **Reintentar errores:** vuelve a dejar pendientes solo los que fallaron. Luego pulsa *Reanudar*.
- **Exportar resultados:** genera un CSV (se abre con Excel) con cada fila, su estado (*Enviado*, *Error* o *Pendiente*), la hora de envío y el error si lo hubo.
- Cada correo enviado también aparece en *Automatizaciones → Historial de envíos*, con el origen "masivo".

> ⚠️ **Úsalo con responsabilidad.** Envía solo a personas que esperan tus correos, por ejemplo clientes o contactos que te dieron su dirección. Los envíos masivos no solicitados pueden infringir las leyes contra el spam de tu país y hacer que Google o Microsoft bloqueen tu cuenta.

---

## 16. Acciones en tu bandeja de Gmail / Outlook

Por defecto CorreoIA **solo lee** tu correo. Si quieres que también **ordene tu bandeja real**, ve a *Configuración → Acciones en tu bandeja de Gmail / Outlook* y activa lo que quieras. La primera vez la app te pide confirmación.

| Opción | En Gmail | En Outlook |
|---|---|---|
| **Etiquetar según la categoría** | Etiquetas `CorreoIA/Importante`, `CorreoIA/Poco importante` y `CorreoIA/No importante`, agrupadas bajo "CorreoIA" en la barra lateral de Gmail | Categorías `CorreoIA: Importante`, etc. Tus otras categorías se conservan |
| **Marcar como leídos los "No importante"** | Se marcan como leídos | Se marcan como leídos |
| **Archivar los "No importante"** | Salen de *Recibidos*, pero siguen en *Todos* y en las búsquedas | Se mueven a la carpeta *Archivo* |

- **Nunca se borra ningún correo.** Todo se puede deshacer desde Gmail u Outlook: quitar la etiqueta o mover el correo de vuelta a Recibidos.
- **Cuándo se aplica:**
  - **sola**, a los correos nuevos, justo después de analizarlos;
  - con **Aplicar ahora a N correos guardados**, a los que ya tenías;
  - si corriges una categoría con *Mover a:*, la etiqueta en Gmail se actualiza.
- **A mano:** en la Bandeja, con uno o varios correos seleccionados, **🗄 Archivar** o **✓ Leído**. Siempre piden confirmación.
- Cada acción se aplica una sola vez por correo; la app recuerda lo que ya hizo. Un correo archivado ya no se modifica más.
- **Protección en Gmail:** la app identifica los correos por su número interno (UID). Si Gmail renumeró la bandeja, no toca nada y te pide pulsar *Revisar*, para no actuar sobre un correo equivocado.
- **Gmail** no necesita nada más: usa la misma contraseña de aplicación.
- **Outlook** necesita el permiso *Mail.ReadWrite*. Las cuentas agregadas desde la versión 1.3.0 ya lo piden al iniciar sesión; las anteriores deben eliminarse y volver a agregarse.

---

## 17. Tareas y fechas límite

En la sección **✅ Tareas** está la lista de lo que tienes que hacer.

- **Detectadas por la IA:** al analizar cada correo, la IA también identifica tareas concretas (💳 pagar, 📅 asistir a una reunión, ↩ responder, 📦 entregar) y su **fecha límite**. Interpreta "mañana", "el viernes" o "antes del 15" usando la fecha del correo. Los boletines, la publicidad y los comprobantes de pagos ya hechos no generan tareas. Con Claude Haiku la detección va en la misma petición que el resumen, así que el costo apenas cambia.
- **A mano:** escribe la tarea, opcionalmente una fecha (dd/mm/aaaa) y un tipo, y pulsa **+ Agregar**.
- **Colores:** rojo para las vencidas y naranja para las de hoy. Se ordenan por fecha, y las que no tienen fecha van al final.
- **Acciones:** **✓ Marcar como hecha**, **↺ Reabrir**, **📨 Abrir el correo** (también con doble clic), **Cambiar fecha…** y **Eliminar**.
- **Recordatorios:** un aviso (y aviso de Windows si la app está en la bandeja) **una vez al día** con las tareas vencidas, las de hoy y las de mañana. También aparecen en el **resumen diario**.
- Al re-analizar un correo sus tareas no se duplican. Las que marcaste como hechas o a las que les cambiaste la fecha se conservan.
- Solo funciona con IA (Claude u Ollama). Con *Solo reglas* puedes crear tareas a mano.

---

## 18. Preguntar a tus correos

En la sección **💬 Preguntar** puedes hacer preguntas en lenguaje normal, por ejemplo:
- *¿Cuánto le pagué a Entel en diciembre?*
- *¿Qué correos importantes llegaron esta semana?*
- *¿Qué me pidió mi banco?*
- *¿Tengo alguna reunión pendiente?*

Cómo funciona:
1. La app **busca en tus correos guardados** los más relevantes para la pregunta. Compara las palabras en el asunto, el remitente, el resumen y el texto, sin importar tildes ni mayúsculas, y entiende *hoy*, *ayer*, *esta semana*, *este mes*, *el mes pasado* o el nombre de un mes.
2. Solo esos correos (**hasta 15**, con 1500 caracteres de texto cada uno) se envían a la IA junto con tu pregunta.
3. La IA responde usando **solo esos correos** y **cita cada dato** con un número, por ejemplo [2]. Abajo aparece la lista de correos consultados; los citados se marcan con ★ y un clic abre cada uno.

La app solo conoce los correos que guardó (los últimos que trajo de tu bandeja), no todo tu historial de Gmail. Cada pregunta cuesta fracciones de centavo con Claude Haiku, y el costo aparece bajo la respuesta y en *Uso de IA*. También funciona con Ollama.

---

## 19. Adjuntar archivos y ver los recibidos

En **Redactar**, pulsa **📎 Adjuntar archivos…** y elige uno o varios archivos. Cada uno aparece con su tamaño y una ✖ para quitarlo, junto al total.

| Cuenta | Límite total de adjuntos |
|---|---|
| Gmail | 25 MB |
| Outlook | 3 MB (límite del envío directo de Microsoft Graph) |

- Si superas el límite, la app te avisa antes de enviar.
- **Envíos programados:** al programar, la app guarda **su propia copia** de los adjuntos (carpeta `adjuntos` en tus datos). Así se envían aunque muevas o borres los originales. La copia se borra después del envío; en los repetitivos, al eliminar el envío programado.
- El envío masivo todavía no admite adjuntos.

### Adjuntos de los correos recibidos

En la **Bandeja**, los correos con adjuntos llevan un 📎 en el asunto. Al seleccionar uno, el panel de detalle muestra cada archivo con su tamaño y dos botones:

- **Abrir:** lo descarga a una carpeta de la app (`adjuntos_abiertos`, se vacía sola a los 2 días) y lo abre con el programa que uses normalmente (PDF, Word, Excel, fotos…).
- **Guardar:** te pregunta dónde guardarlo.

Detalles:
- Los archivos **no se descargan al revisar el correo**: solo se guarda su nombre y tamaño. Se descargan al pulsar *Abrir* o *Guardar*, así tus datos no crecen.
- Los correos recibidos antes de la 1.4.2 consultan sus adjuntos a Gmail/Outlook la primera vez que los abres (verás "Buscando adjuntos…").
- **Seguridad:** los tipos de archivo que pueden ejecutar programas (`.exe`, `.bat`, `.js`, `.vbs`, `.msi`, `.lnk`, `.iso`, documentos con macros como `.xlsm`…) se marcan con ⚠ y **no se abren desde la app**; solo puedes guardarlos tras un aviso. Desconfía de nombres como `Factura.pdf.exe`.
- Si archivaste un correo de Gmail, la app lo busca en "Todos". En Outlook, si lo moviste a otra carpeta, ábrelo desde Outlook.
- Los nombres de los adjuntos también se usan en la búsqueda de la Bandeja y se le indican a la IA (no su contenido), lo que ayuda a detectar facturas o tareas.

---

## 20. PIN para abrir CorreoIA

En *Configuración → Seguridad: PIN para abrir CorreoIA*:
- **Activar PIN:** de 4 a 8 dígitos. No se aceptan PIN obvios como `1111` o `1234`.
- Se pide **al abrir CorreoIA**, y si quieres:
  - **tras N minutos sin uso** (5, 10, 30 o 60);
  - **al ocultar la app en la bandeja**, activado por defecto.
- **Bloquear ahora**, **Cambiar PIN** y **Quitar PIN**: estos dos últimos piden el PIN actual.
- **Intentos fallidos:** tras 3 seguidos hay que esperar 30 segundos, luego 1, 2 y 4 minutos (máximo 5).
- **Mientras está bloqueada**, los avisos de Windows no muestran asuntos ni contenido: solo *"Tienes novedades en CorreoIA"*.
- **Olvidé mi PIN:** puedes quitarlo, pero por seguridad **se borran también tus secretos guardados** (contraseñas de aplicación, sesiones de Outlook y API key). Tus correos, tareas y configuración se conservan; solo hay que volver a agregar las cuentas.

> El PIN protege el **acceso a la app**: que otra persona no la abra en tu PC. No cifra los archivos de datos del disco. Tus contraseñas y la API key ya se guardan cifradas aparte (sección 7).

Solo se guarda una **huella** del PIN (scrypt con sal aleatoria) dentro del `.env` cifrado, nunca el PIN.

---

## 21. Respaldo y restauración

En *Configuración → Datos*:

### 💾 Crear respaldo
1. Pulsa **Crear respaldo…**.
2. Opcional: marca **"Incluir contraseñas de aplicación, sesiones de Outlook y API key"** y elige una **contraseña de respaldo** (mínimo 8 caracteres). Esos secretos se cifran con ella (scrypt + Fernet). **Guárdala bien:** sin ella no se pueden recuperar.
3. Elige dónde guardar el archivo `CorreoIA-respaldo-AAAA-MM-DD.correoia`.

El respaldo incluye cuentas, correos guardados (con su texto), resúmenes, categorías, tareas, reglas aprendidas, envíos programados, historial, resúmenes diarios y ajustes. No incluye los archivos adjuntos de los envíos programados.

> ¿Por qué otra contraseña? Tus secretos normales se cifran con una clave atada a tu usuario de Windows, que en otro PC no sirve. En el respaldo se vuelven a cifrar con la contraseña que elijas.

### Restaurar respaldo
1. Pulsa **Restaurar respaldo…** y elige el archivo `.correoia`. La app muestra de cuándo es, con qué versión se hizo y qué contiene.
2. Si incluye secretos, escribe la contraseña del respaldo. Si la dejas vacía, se restaura todo menos los secretos.
3. Confirma. **Antes de reemplazar nada**, la app guarda una copia del estado actual (`antes-de-restaurar-….correoia` en la carpeta de datos), por si quieres volver atrás.
4. CorreoIA se reinicia con los datos restaurados.

**Para pasar CorreoIA a otro PC:**
1. Crea un respaldo con secretos.
2. Instala CorreoIA en el PC nuevo con `CorreoIA-Setup.exe`.
3. *Configuración → Datos → Restaurar respaldo…*

> 🔒 Guarda los respaldos en un lugar seguro: contienen tus correos guardados. Los secretos van cifrados solo si los incluiste, y siempre con tu contraseña de respaldo.

---

## 22. Gastos y facturas (con lectura de PDF)

Sección **💳 Gastos y envíos → Gastos**. Al analizar cada correo, la IA reconoce facturas, boletas, cobros, comprobantes de pago y compras, y anota **empresa, monto, moneda, fecha, tipo** y si está **por pagar** o **pagado**.

- Eliges el **mes** (o *Todo*) y ves el **total**, lo **por pagar** y un gráfico **por empresa**. Si hay varias monedas, se suman por separado.
- **✓ Pagado / ↺ Por pagar**, **✎ Editar** (si la IA se equivocó en el monto o la empresa; lo que editas a mano no se vuelve a cambiar), **+ Agregar gasto** a mano y **Eliminar** (solo de la lista; el correo no se toca).
- **⬇ Exportar a Excel** (`.xlsx`) con el detalle y los totales.
- **🔍 Buscar en correos anteriores**: revisa con IA los correos de los últimos 4 meses que podrían ser gastos o envíos (por palabras como *factura, boleta, pedido, despacho…*). Antes de empezar te muestra el costo estimado. Las categorías que pusiste a mano se conservan.

**Lectura de PDF:** muchas facturas traen el monto solo en el PDF adjunto. CorreoIA extrae el texto de hasta 2 PDF por correo (hasta 3000 caracteres en total) y se lo da a la IA junto al correo; también lo ves al final del texto del correo. Funciona con PDF de texto, no con escaneos (imágenes) ni PDF protegidos con contraseña.
- Se activa o desactiva en *Configuración → Automatización → Leer el texto de los PDF adjuntos*.
- En los correos anteriores, el botón **✦ Leer** junto al PDF en la Bandeja lo lee y vuelve a analizar ese correo.
- El texto del PDF se procesa en tu PC; a la IA solo va ese texto, igual que el del correo.

## 23. Seguimiento de envíos

Sección **💳 Gastos y envíos → Envíos**. La IA reconoce los avisos de *pedido confirmado, preparando, despachado, en camino, en reparto, entregado* o *con problemas*, con la tienda, la empresa de transporte, el **número de seguimiento** y la fecha estimada.
- Cada aviso nuevo de la misma compra (mismo número de seguimiento) **actualiza el estado** en vez de crear otra fila.
- Te avisa cuando un envío está **en reparto**, se **entregó** o tiene un **problema**.
- **🔎 Rastrear** abre la página de seguimiento (DHL, FedEx, UPS y USPS directo; las demás empresas, en el buscador 17TRACK). **✓ Marcar entregado** si ya llegó.

## 24. Detector de estafas

CorreoIA marca con **⚠** en la Bandeja los correos sospechosos y, al abrirlos, muestra un recuadro rojo con los motivos. Sin costo de IA, revisa:
- remitentes que **dicen ser** un banco, tienda o servicio (PayPal, Netflix, Amazon, Apple, Microsoft, Google, Mercado Libre, BancoEstado, Santander, BCI, Falabella, Correos de Chile, DHL, Entel…) pero escriben desde otro dominio;
- **enlaces engañosos**: el texto muestra una dirección y lleva a otra, enlaces a direcciones IP, acortadores o dominios con letras de otros alfabetos;
- **adjuntos peligrosos** o disfrazados (`Factura.pdf.exe`);
- fallos de **verificación del remitente** (SPF/DMARC) que informa Gmail u Outlook;
- **frases de presión** ("tu cuenta será suspendida", "confirma tus datos", "tarjeta de coordenadas"…) junto a enlaces o adjuntos.

Si usas IA, además da su opinión, y gana el nivel más alto. Los correos de riesgo alto se avisan como *"⚠ Posible estafa"*. Con **No es estafa** quitas el aviso y, si quieres, confías en ese remitente desde entonces. Nunca se borra ni se bloquea nada. Se puede desactivar en *Configuración → Automatización*.

> Ningún detector es perfecto: ante la duda, no abras enlaces ni adjuntos y entra al sitio escribiendo tú la dirección.

## 25. Limpieza de suscripciones

Sección **🧹 Limpieza**: los remitentes que más te escriben (primero boletines y publicidad), con cuántos correos enviaron, cuántos el último mes y cuántos fueron "No importante".
- **✋ Darme de baja**: si el remitente ofrece la baja automática estándar (*List-Unsubscribe One-Click*), CorreoIA la pide sola. Si no, abre su página de baja o envía el correo de baja que indica, tras preguntarte. **No ofrece darse de baja de correos marcados como estafa**: eso le confirmaría que tu dirección existe.
- **🗄 Archivar todos sus correos** en Gmail/Outlook (salen de Recibidos; no se borran).
- **⬇ Siempre «No importante»**: crea la regla para ese remitente (como al corregir una categoría).
- **📨 Ver sus correos** en la Bandeja.

## 26. Posponer correos y conversaciones

**⏰ Posponer** (en el detalle del correo en la Bandeja): *en 3 horas, esta tarde, mañana 09:00, el lunes, en una semana* o la fecha que elijas. El correo se oculta y, a esa hora, vuelve a la bandeja con 🔔 y un aviso. Los pospuestos se ven en el filtro **⏰ Pospuestos**, donde también puedes quitar la posposición.

**💬 Agrupar conversaciones** (casilla arriba en la Bandeja): las respuestas de un mismo hilo se agrupan bajo el correo más reciente, con el total entre paréntesis; ▸ los despliega. Usa el identificador de conversación de Gmail/Outlook en los correos nuevos; en los anteriores agrupa por asunto, solo si hay respuestas ("Re:", "RV:"), para no juntar correos que solo comparten un asunto como "Tu factura".

## 27. Aviso de correos sin respuesta

Al redactar, marca **⏳ Avisarme si no responden en N días** (1 a 14). Si en ese plazo no llega una respuesta de esa persona (o un correo que responde al tuyo), CorreoIA te avisa. También funciona en los envíos programados.
- La lista está en **Tareas → ⏳ Esperando respuesta**: cuándo avisa, a quién y cuándo lo enviaste. Cuando llega la respuesta se marca sola como *Respondió*; **Abrir el correo** abre esa respuesta.
- **✉ Escribir recordatorio** prepara en Redactar un correo de seguimiento cordial para que lo revises y envíes.
- **Marcar como hecha** lo cierra; **Cambiar fecha** cambia el día del aviso.


## 28. Plantillas de correo

Guarda tus mensajes frecuentes y úsalos con un clic desde **Redactar → 📄 Plantillas ▾**.
- **💾 Guardar este correo como plantilla…** guarda el asunto y el mensaje que tienes escrito.
- **⚙ Administrar plantillas…** (también en *Configuración → Cuentas de correo*) permite crear, editar y borrar.
- Variables: escribe `{nombre}`, `{monto}` o las que quieras. Al usar la plantilla en Redactar, CorreoIA te pide el valor de cada una; en el **Envío masivo** salen de las columnas del Excel. `{fecha}` `{hora}` `{dia}` `{mes}` `{anio}` se completan solas al enviar.
- Si estás respondiendo un correo, el texto de la plantilla se pone antes del correo citado.

## 29. Firma

Cada cuenta puede tener su firma: **Configuración → Cuentas de correo → ✍ Firma** (o **Editar firma** en Redactar).
- **Texto simple** o **Con formato**: el nombre (primera línea) va en negrita y del color que elijas, el resto en gris, y las páginas web y correos quedan como enlaces. La vista previa muestra cómo se verá.
- Se agrega al enviar, al final del mensaje (antes del texto citado si es una respuesta). En cada correo puedes desmarcar **✍ Agregar firma**.
- Funciona en Redactar, en los envíos programados y en el Envío masivo (casilla junto a *Desde*).

## 30. Enlaces en los correos

En la bandeja, los enlaces del correo se ven **subrayados en azul**: haz clic para abrirlos en tu navegador. Al pasar el mouse, la barra de abajo muestra la dirección real.
- Funciona con direcciones escritas (`www.sitio.cl`) y con palabras que llevan un enlace («haz clic aquí»).
- **🔗 Enlaces** muestra la lista de todos los enlaces del correo, con el sitio al que lleva cada uno (⚠ si el texto muestra un sitio y lleva a otro).
- Si el enlace engaña o el correo tiene señales de estafa, CorreoIA pregunta antes de abrirlo.
- Un enlace a un correo (mailto) abre Redactar con ese destinatario.

## 31. Mejorar mi texto con IA

En **Redactar** (y en el **Envío masivo**), el botón **✦ Mejorar con IA** abre una ventana con estas opciones:
**✓ Corregir ortografía**, **👔 Más formal**, **😊 Más cordial**, **✂ Más corto**, **🧩 Más claro** y **🌐 Traducir al inglés**, o escribe tu propia indicación («agrega que pagaré el viernes»).
- Verás la versión nueva antes de usarla: puedes editarla, aplicar otra mejora encima o **↺ Volver al original**.
- Si seleccionas una parte del mensaje, solo se mejora esa parte. Si es una respuesta, el correo citado no se toca.
- Las variables como `{nombre}` se conservan; si la IA quita alguna, te avisa.
- **Ctrl+Z** en el mensaje deshace el cambio.
- Necesita IA (Claude u Ollama). Con Claude Haiku, mejorar un correo normal cuesta menos de un centavo de dólar y queda registrado en **Uso de IA**.

## 32. Panel de estadísticas

El **📊 Panel** muestra cómo usas tu correo en **7 días, 30 días, 90 días o 1 año**:
- Correos recibidos, importantes, de hoy y enviados, y **cuánto tardas en responder** (mediana, según tus respuestas «Re:»).
- Gráficos: correos por día (o por semana), por categoría, **a qué hora** llega tu correo y **qué día de la semana** (la barra naranja es la más alta).
- **Quién te escribe más**: haz clic en un nombre para ver sus correos en la Bandeja.
- Una frase con lo más útil («Recibes más correo los martes alrededor de las 9:00…»).

## 33. Respaldo automático

En **Configuración → Datos** activa **Respaldo automático** y elige una carpeta (por ejemplo dentro de OneDrive o Google Drive, o un pendrive).
- **Diario** o **semanal**, y cuántas copias guardar (las más antiguas se borran solas).
- **Respaldar ahora** crea uno al momento. Si falla (carpeta desconectada), te avisa.
- Por seguridad, los respaldos automáticos **no incluyen** contraseñas ni la API key. Para mudarte de PC con todo, usa **💾 Crear respaldo…** con contraseña (sección 21).

## 34. Apariencia

En **Configuración → Apariencia**:
- **Tema**: Oscuro, Claro o Sistema (sigue al de Windows).
- **Tamaño de letra**: Pequeña, Normal, Grande o Muy grande (se aplica al instante, también a las listas).
- **Color de acento**: Azul, Morado, Verde, Naranja, Rosa o Turquesa. Gráficos y listas cambian de inmediato; los botones, al volver a abrir CorreoIA.

## 35. Búsqueda avanzada y búsquedas guardadas

En la **Bandeja**, debajo de las categorías está el cuadro **🔍 Buscar**. Con **⚙ Filtros** puedes combinar:
- **De** (nombre o correo), **Desde / Hasta** (fechas dd/mm/aaaa), **📎 Con adjuntos**, **Sin abrir** y **Buscar en el texto** (busca también dentro del mensaje, no solo en asunto y resumen).
- Los correos que aún no abriste se ven en **negrita**.
- **★ Guardar** guarda la búsqueda con un nombre; luego la usas desde **★ Búsquedas guardadas**, donde también puedes eliminarlas.

## 36. Reglas automáticas propias

Crea reglas del tipo «si llega un correo que cumple X, hacer Y»:
- Desde **Automatizaciones → ⚡ Reglas propias…**, o desde un correo con **⚡ Crear regla** (viene lista con su remitente).
- **Condiciones**: remitente, asunto, texto del correo o cualquier parte **contiene / no contiene** un texto, o **tiene adjunto** (opcionalmente de un tipo, como `.pdf`). Que se cumplan **todas** o **alguna**.
- **Acciones**: poner una **categoría**, **🔔 avisarte**, **marcar como leído** o **🗄 archivar** en Gmail/Outlook, y **posponer** 1, 3 o 7 días.
- Se aplican a los correos nuevos después del análisis y ganan sobre la categoría de la IA (no sobre lo que moviste a mano). Archivar nunca borra.
- **Aplicar a los guardados** pone la categoría de la regla a los correos que ya tienes. Cada regla muestra cuántas veces se usó, y se puede pausar con su interruptor.

## 37. Respuestas rápidas

En un correo, **💬 Respuesta rápida ▾** muestra tus respuestas frecuentes («Recibido, muchas gracias», «¿Podemos coordinar una llamada?»…).
- Al elegir una se abre **Redactar** con la respuesta escrita y el correo citado: la revisas y la envías tú.
- **✦ Sugerir respuestas con IA** propone 3 respuestas breves pensadas para ese correo (necesita Claude u Ollama).
- **Editar respuestas rápidas…** para agregar o quitar las tuyas.

## 38. Recordatorio de vencimientos

La IA ahora detecta la **fecha de vencimiento** de las facturas y cuentas («vence el 15/12», «paga antes del…»), y también puedes escribirla al agregar o editar un gasto.
- En **Gastos y envíos**, la columna **Vence** muestra los días que faltan; las que vencen pronto o ya vencieron se ven en rojo con ⚠.
- **🔔 Avisar vencimientos**: 1, 3 o 7 días antes (o no avisar). Te avisa una vez antes y otra el día que vence, mientras siga «Por pagar».
- El **Resumen diario** incluye las cuentas por pagar que vencen.
