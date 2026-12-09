# Historial de versiones

Este proyecto usa [versionado semántico](https://semver.org/lang/es/): **MAYOR.MENOR.PARCHE**.
- **PARCHE** (1.0.**1**): correcciones de errores.
- **MENOR** (1.**1**.0): funciones nuevas que no rompen nada.
- **MAYOR** (**2**.0.0): cambios importantes o incompatibles.

## [1.9.2] - 2026-12-10
### Mejorado (rendimiento)
- **Arranque más rápido**: las pantallas se preparan la primera vez que las abres (y, con la app en reposo,
  de a una en segundo plano), y las librerías pesadas como la de Excel se cargan solo al usarlas. Con 3000
  correos guardados, abrir la ventana pasó de unos 2,1 s a unos 0,8 s.
- **Sin redibujar en vano**: Panel, Bandeja, Gastos, Resumen diario y Uso de IA no se vuelven a dibujar si
  nada cambió. Volver al Panel pasó de unos 390 ms a unos 20 ms, y a Uso de IA de 130 ms a 17 ms.
- **Bandeja más ágil** con muchos correos: la lista se llena casi el doble de rápido y la búsqueda filtra
  cuando dejas de escribir, no en cada tecla.
- **Menos CPU en reposo**: la app revisa con menos frecuencia cuando no hay trabajo pendiente.
- **Al día**: compilado con Python 3.13 y las últimas versiones de sus librerías (Claude, cifrado, Outlook,
  PDF, gráficos), y sin módulos que no usa.

## [1.9.1] - 2026-12-09
Gran actualización: siete funciones nuevas.
### Agregado
- **Panel de estadísticas renovado**: periodo de 7 días, 30 días, 90 días o 1 año; correos por día, por
  categoría, por hora y por día de la semana; quién te escribe más (clic para ver sus correos); enviados y
  cuánto tardas en responder; y una frase con lo más útil.
- **Respaldo automático** diario o semanal en la carpeta que elijas (OneDrive, Google Drive, pendrive…),
  guardando las últimas copias. Sin contraseñas, por seguridad. Botón «Respaldar ahora».
- **Apariencia**: tema Oscuro / Claro / Sistema, tamaño de letra (Pequeña a Muy grande) y color de acento.
- **Búsqueda avanzada** en la Bandeja: por remitente, rango de fechas, con adjuntos, sin abrir y dentro del
  texto del correo. **Búsquedas guardadas**. Los correos sin abrir se ven en negrita.
- **Reglas automáticas propias**: «si el remitente/asunto/texto contiene… o tiene adjunto → categoría, avisar,
  marcar leído, archivar o posponer». Se crean desde Automatizaciones o desde un correo.
- **Respuestas rápidas**: lista de respuestas frecuentes editable y sugerencias de la IA para cada correo; se
  abren en Redactar para revisarlas antes de enviar.
- **Recordatorio de vencimientos**: la IA detecta la fecha límite de pago de facturas y cuentas (también se
  puede escribir a mano); aviso 1, 3 o 7 días antes y el mismo día, columna «Vence» en Gastos y en el Resumen diario.

## [1.7.1] - 2026-12-07
### Corregido
- **Barras de desplazamiento**: ya no deforman la vista.
  - En los cuadros de texto (mensaje del correo, Redactar…) la barra queda fija: antes aparecía y desaparecía
    sola, el texto se angostaba y saltaba, y a veces parpadeaba sin parar.
  - El botón de la barra solo se muestra cuando hay algo que desplazar.
  - En los paneles largos (Configuración, Envío masivo, Uso de IA, Resumen diario) la rueda del mouse avanza en
    pasos parejos, sin pasarse de los bordes y redibujando todo de una vez (sin imagen cortada).
  - Si el contenido de un panel se achica, vuelve arriba en vez de quedar desplazado con un espacio vacío.

## [1.7.0] - 2026-12-06
### Agregado
- **Mejorar con IA** en Redactar y en el Envío masivo: corregir ortografía, hacerlo más formal, más cordial,
  más corto, más claro, traducirlo al inglés o seguir una indicación propia («agrega que pagaré el viernes»).
  Muestra la versión nueva para revisarla o editarla antes de usarla, y se pueden encadenar mejoras.
- Si seleccionas una parte del mensaje, solo mejora esa parte. En una respuesta no toca el correo citado.
- Conserva las variables como `{nombre}` (avisa si la IA quitó alguna). Ctrl+Z deshace el cambio.
- Usa la IA configurada (Claude u Ollama), respeta el presupuesto mensual y queda en «Uso de IA».

## [1.6.1] - 2026-12-06
### Corregido
- **Enlaces en los correos**: ahora se pueden abrir con un clic, también los que van en una palabra o frase
  («haz clic aquí», «el informe»), que antes se perdían. Se ven subrayados en azul y, al pasar el mouse, abajo
  aparece la dirección real. El botón **🔗 Enlaces** los lista todos.
- Si el enlace muestra un sitio y lleva a otro, o el correo tiene señales de estafa, se pide confirmación antes de abrirlo.
- Los enlaces de correo (mailto) abren Redactar con el destinatario listo.
- En los correos ya recibidos, los enlaces se buscan una vez en Gmail/Outlook al abrirlos.
- El texto de los correos en HTML ya no deja espacios sueltos al inicio de las líneas ni antes de los puntos.

## [1.6.0] - 2026-12-04
### Agregado
- **Plantillas de correo**: guarda tus mensajes frecuentes y úsalos desde Redactar o el Envío masivo
  (botón «📄 Plantillas»). Con variables como `{nombre}` o `{monto}`: en Redactar se te pide su valor; en el
  envío masivo salen del Excel.
- **Firma por cuenta**, en texto simple o con formato (nombre en negrita y color, enlaces), con vista previa.
  Se agrega al enviar (también en programados y envío masivo) y se puede desmarcar en cada correo.

## [1.5.1] - 2026-12-04
### Corregido
- **Aviso "sin respuesta"**: la copia de tu propio correo (al enviártelo a ti mismo o con copia) ya no lo marca
  como «Respondió». Tus otros correos solo cuentan si de verdad son una respuesta. Los avisos que la 1.5.0 cerró
  por error vuelven a «Esperando respuesta».
- **Detector de estafas**: tus propias cuentas cuentan como remitentes de confianza, y una duda «media» de la IA
  sin ninguna señal concreta ya no muestra el aviso (un riesgo «alto» de la IA sí). Los avisos falsos de este
  tipo que ya estaban guardados se quitan solos al abrir la app.
- El recuadro rojo de aviso ya no corta el texto: el botón «No es estafa» quedó debajo.

## [1.5.0] - 2026-12-04
### Novedades
- **Gastos y facturas** (nueva sección *💳 Gastos y envíos*): la IA anota empresa, monto, moneda, fecha y si está por pagar o pagado en cada factura, boleta, cobro o compra. Total por mes, lo por pagar, gráfico por empresa, edición a mano y **exportación a Excel**. El botón *Buscar en correos anteriores* revisa los últimos 4 meses, con el costo estimado antes de empezar.
- **Lectura de PDF adjuntos**: el texto de las facturas y boletas en PDF se usa para el resumen, los montos y las tareas (también en correos anteriores con *✦ Leer*).
- **Seguimiento de envíos**: tus compras con tienda, transporte, número de seguimiento y estado, que se actualiza con cada aviso. Te avisa cuando va en reparto, se entregó o tiene un problema. Botón *Rastrear*.
- **Detector de estafas**: marca con ⚠ los correos que suplantan bancos o tiendas, con enlaces engañosos, adjuntos disfrazados o fallos de verificación del remitente, y explica por qué. Funciona sin IA y la IA suma su opinión. Botón *No es estafa*.
- **Limpieza de suscripciones** (nueva sección *🧹 Limpieza*): quién te escribe más; darte de baja (automática cuando el remitente lo permite), archivar todos sus correos o mandarlos siempre a "No importante".
- **Posponer correos**: vuelven a la bandeja a la hora que elijas, con aviso. Filtro *⏰ Pospuestos*.
- **Conversaciones agrupadas** en la Bandeja (se puede desactivar).
- **Aviso de correos sin respuesta**: al enviar, "avisarme si no responden en N días". Lista en *Tareas → Esperando respuesta*, con un botón para escribir el recordatorio.

### Mejoras
- Re-analizar conserva las categorías que pusiste a mano.
- Los botones del detalle del correo ya no se superponen, y Redactar aprovecha mejor el espacio.

### Notas
- El análisis con Claude pide algo más por correo (gastos, envíos y riesgo): con Haiku, el costo estimado pasa de unos $0.15 a unos $0.21 dólares cada 1000 correos. Sigue apareciendo en *Uso de IA*.
- Los correos que ya tenías no tienen gastos ni envíos detectados hasta que los revises con *Buscar en correos anteriores*; la revisión de estafas sin IA se aplica sola a todos al abrir esta versión.
- 25 pruebas nuevas (182 en total).

## [1.4.2] - 2026-12-04
### Novedades
- **Ver los adjuntos de los correos recibidos** en la Bandeja: los correos con archivos llevan un 📎 en el asunto, y en el detalle aparece cada adjunto con su tamaño y los botones **Abrir** y **Guardar**.
  - Solo se descargan cuando los abres o guardas (al revisar el correo se guarda solo el nombre y el tamaño).
  - Funciona también con los correos que ya tenías: la primera vez que abres uno se consultan sus adjuntos a Gmail/Outlook.
  - En Gmail encuentra también los correos que archivaste.
  - Los archivos que pueden ejecutar programas (`.exe`, `.bat`, `.js`, `.msi`, documentos con macros…) se marcan con ⚠ y no se abren desde la app; solo se pueden guardar tras un aviso.
  - La búsqueda de la Bandeja también encuentra correos por el nombre de sus adjuntos, y la IA ve esos nombres (no su contenido) al resumir y detectar tareas.

## [1.4.1] - 2026-12-04
### Correcciones
- **Al actualizar desde la app aparecía el error** *"'UpdateDialog' object has no attribute 'info'"* justo después de instalar. La versión nueva sí quedaba instalada, pero la app no se reiniciaba sola.
- **CorreoIA no abría en una instalación nueva** (sin cuentas agregadas): la pantalla de Configuración consultaba el PIN antes de prepararlo.

### Calidad
- Prueba nueva que revisa todas las ventanas y detecta atributos usados pero nunca definidos (el tipo de error de arriba).
- Prueba nueva que abre la ventana principal y recorre todas las pantallas, con y sin cuentas.

> Si actualizas desde la 1.3.2 o la 1.4.0, ese aviso puede aparecer una última vez al terminar: ciérralo, sal de CorreoIA desde la bandeja (clic derecho → Salir) y vuelve a abrirla. Ya tendrás la versión nueva.

## [1.4.0] - 2026-12-04
### Novedades
- **PIN para abrir CorreoIA** (*Configuración → Seguridad*): de 4 a 8 dígitos. Se pide al abrir la app y, si quieres, tras N minutos sin uso o al ocultarla en la bandeja. Tras 3 intentos fallidos impone esperas crecientes. Mientras está bloqueada, los avisos no muestran asuntos ni contenido. Solo se guarda una huella del PIN (scrypt), nunca el PIN.
- **Respaldo y restauración** (*Configuración → Datos*): un archivo `.correoia` con tus cuentas, correos, resúmenes, reglas, tareas, programados y ajustes; opcionalmente también tus contraseñas y API key, cifradas con una contraseña de respaldo. Sirve para pasar CorreoIA a otro PC. Antes de restaurar se guarda automáticamente una copia del estado actual.
- **Adjuntar archivos en Redactar** (📎), también en envíos programados (la app guarda su propia copia). Límite: 25 MB en Gmail y 3 MB en Outlook.
- **Tareas y fechas límite** (nueva sección *Tareas*): la IA detecta en cada correo lo que tienes que hacer (pagar, reuniones, responder, entregar) y su fecha límite. Te avisa el día antes, el mismo día y si está vencida, y aparecen en tu resumen diario. También puedes crear tareas a mano, marcarlas como hechas o cambiarles la fecha.
- **Preguntar a tus correos** (nueva sección *Preguntar*): preguntas en lenguaje normal ("¿cuánto pagué este mes?"). La app busca los correos relevantes (entiende "hoy", "esta semana", "en noviembre"…), solo esos van a la IA, y la respuesta cita de qué correo sale cada dato; clic para abrirlo.

### Notas
- La detección de tareas va en la misma petición que el resumen: el costo por correo sube muy poco (~30 tokens de salida).
- 22 pruebas nuevas (120 en total).

## [1.3.2] - 2026-12-03
### Correcciones
- **Actualizar desde la app podía fallar con "Acceso denegado"** al reemplazar el programa. Pasaba cuando quedaba un `CorreoIA.old.exe` de una actualización anterior que Windows no dejaba borrar (una versión vieja que no terminó de cerrarse, o el antivirus revisándolo). Ahora:
  - si esa copia está bloqueada, se usa otro nombre libre;
  - se reintenta varias veces si el archivo está tomado un instante;
  - si Windows aun así no deja reemplazar el programa abierto, CorreoIA se cierra, un proceso aparte coloca la versión nueva en cuanto se libera el archivo y la vuelve a abrir sola;
  - al arrancar se borran todas las copias viejas sobrantes.
- Al cerrar la ventana, el proceso de CorreoIA termina por completo (después de guardar todo), para no dejar el programa tomado.

> Si la actualización a la 1.3.1 te falló con "Acceso denegado", instala esta versión con `CorreoIA-Setup.exe`: cierra todas las copias de CorreoIA y conserva tus datos. Desde la 1.3.2 las actualizaciones vuelven a hacerse solas desde la app.

## [1.3.1] - 2026-12-03
### Rendimiento
- **La app ya no se congela** ("No responde") al cambiar categorías u otras acciones. La causa era que cada cambio reescribía el archivo de datos completo (25 MB con 3000 correos), varias veces seguidas, en el mismo hilo que dibuja la ventana. Ahora:
  - los cambios se aplican al instante en memoria y se guardan en segundo plano, juntando en una sola escritura todos los cambios de medio segundo;
  - el texto de los correos (95 % del tamaño) se guarda aparte en `cuerpos.jsonl`, donde los correos nuevos solo se agregan al final. `data.json` pasó de 25 MB a ~1 MB y cada guardado tarda unos 10 ms en lugar de 170 ms;
  - mover correos a otra categoría se procesa en segundo plano;
  - los hilos secundarios ya no tocan la ventana directamente: todo pasa por una cola que atiende la interfaz.
- Medido con 3000 correos: la pausa máxima de la ventana al corregir categorías bajó de ~620 ms a ~40 ms, incluso con guardados en segundo plano.
- Tus datos se convierten solos al nuevo formato la primera vez que abras esta versión. Al cerrar o actualizar la app se guarda todo lo pendiente.

## [1.3.0] - 2026-12-03
### Novedades
- **Acciones en tu bandeja de Gmail / Outlook** (opcionales, desactivadas por defecto; *Configuración → Acciones en tu bandeja*):
  - Etiquetar cada correo en Gmail según su categoría (`CorreoIA/Importante`, `CorreoIA/Poco importante`, `CorreoIA/No importante`) o, en Outlook, con una categoría. Si corriges la categoría en la app, la etiqueta se actualiza.
  - Marcar como leídos y/o archivar los "No importante". Archivar solo los quita de Recibidos: **nunca se borra ningún correo**.
  - Se aplica sola a los correos nuevos tras analizarlos, y con **Aplicar ahora** a los que ya tienes. En la Bandeja hay botones **🗄 Archivar** y **✓ Leído**.
  - Por seguridad, si Gmail renumeró la bandeja no se toca ningún correo.
- **Instalador de Windows** (`CorreoIA-Setup.exe`): sin permisos de administrador, con acceso directo en el menú Inicio (y opcionalmente en el escritorio), opción de iniciar con Windows y entrada en **Agregar o quitar programas**. Al desinstalar desde ahí pregunta si borrar también tus datos. Las actualizaciones automáticas mantienen al día la versión que muestra Windows, y "Desinstalar" desde la app usa el desinstalador oficial.
- GitHub instala y desinstala el instalador de prueba en Windows antes de publicar cada versión.

### Notas
- Las cuentas de Outlook agregadas antes de esta versión necesitan volver a agregarse para conceder el permiso de modificar la bandeja (Mail.ReadWrite). Leer y enviar siguen funcionando sin cambios.

## [1.2.0] - 2026-12-02
### Novedades
- **Envío masivo desde Excel o CSV** (nueva sección *Envío masivo*):
  - Importa `.xlsx` o `.csv`, incluidos los CSV con `;` y acentos que guarda Excel en español. Detecta sola la columna de correo y marca los correos inválidos, repetidos o vacíos.
  - Plantilla con variables a partir de las columnas (`{nombre}`, `{monto}`…) más `{fecha}`, `{hora}`, etc., con botones para insertarlas. Avisa si usas una variable que no existe.
  - Vista previa del correo de cada destinatario y botón **Enviarme una prueba**.
  - Un correo individual por destinatario, con pausa configurable entre envíos y aviso del límite diario aproximado de Gmail y Outlook.
  - Progreso en vivo, con **pausar, reanudar, cancelar** y **reintentar errores**. Se pausa solo tras 3 errores seguidos (por ejemplo, si el proveedor bloquea por límite diario).
  - Si la app se cierra a mitad de un envío, queda en pausa y se reanuda donde quedó, sin repetir a nadie.
  - Historial de los envíos y **exportación de resultados a CSV** (se abre con Excel).

## [1.1.1] - 2026-12-02
### Correcciones
- Al actualizar desde la versión 1.0.1, la versión nueva podía no abrir y mostrar el error *"No module named '_tkinter'"*. Pasaba porque arrancaba usando la carpeta temporal de la versión anterior, que esta borraba al cerrarse. Ahora, si falta un componente por esa causa, CorreoIA se vuelve a abrir sola con un arranque limpio (una única vez, para evitar bucles).
- Si te pasó, basta con abrir CorreoIA desde el menú Inicio: la actualización ya estaba instalada.

## [1.1.0] - 2026-12-02
### Novedades
- **Responder con IA:** desde el detalle de un correo, la IA redacta un borrador de respuesta con el tono que elijas (cordial, formal o breve) y lo que quieras decir. Lo revisas y lo pasas a *Redactar* con un clic. Si el correo parece sospechoso, avisa en lugar de responder.
- **Aprende de tus correcciones:** al mover un correo a otra categoría, CorreoIA crea una regla para ese remitente y usa tus correcciones como ejemplos para la IA. También ofrece aplicarla a los demás correos de ese remitente. Las reglas se ven y se pueden olvidar en *Configuración → Aprendizaje*.
- **Resumen diario:** cada día a la hora que elijas (08:00 por defecto) se genera un resumen con los correos importantes, lo más urgente redactado por la IA y el conteo por categoría. Llega como aviso de Windows y, si quieres, también por correo. Está en la nueva sección *Resumen diario*, con historial de los últimos 30 días.

### Calidad
- Pruebas automáticas (`tests/`) que GitHub ejecuta en cada cambio y antes de compilar el `.exe`.
- Corregidos nombres internos que chocaban con los de la librería de la interfaz.

## [1.0.2] - 2026-12-02
### Correcciones
- Al terminar una actualización automática podía aparecer una ventana de error de Windows ("Failed to remove temporary directory…"). Pasaba porque la versión nueva arrancaba usando la carpeta temporal de la versión anterior. Ahora la versión nueva arranca como un programa independiente.
- Lo mismo se aplica a la autoprueba que se ejecuta antes de instalar una versión nueva.

> Nota: esta corrección actúa en las actualizaciones *a partir de* la 1.0.2. Al actualizar desde la 1.0.1 todavía puede aparecer ese aviso una última vez; es inofensivo y se puede cerrar.

## [1.0.1] - 2026-12-02
Primera actualización de mantenimiento: sirve también para probar el sistema de actualizaciones automáticas.

### Cambios
- La compilación en GitHub usa las versiones actuales de sus herramientas (checkout, setup-python y upload-artifact v7, con Node.js 24), en lugar de las obsoletas basadas en Node.js 20.
- Sin cambios en el uso de la app: tus cuentas, correos y configuración se conservan.

## [1.0.0] - 2026-12-01
Primera versión estable.

### Funciones
- Cuentas de Gmail (contraseña de aplicación) y Outlook (inicio de sesión de Microsoft).
- Bandeja con categorías (Importante, Poco importante, No importante) y resúmenes.
- IA con Claude (API), Ollama (local y gratis) o reglas básicas.
- Redactar, enviar y programar envíos con repetición diaria, en días laborables, semanal o mensual.
- Panel con gráficos y pantalla **Uso de IA** con tokens, costos, presupuesto mensual, avisos y simulador.
- Bandeja del sistema, inicio con Windows y avisos de correos importantes.
- Desinstalación desde la propia app (solo CorreoIA o también Ollama).
- **Aviso de versiones nuevas** con instalación verificada (SHA-256 + autoprueba).

### Mejoras de esta versión
- Botón **Re-analizar todo con IA**, con el costo estimado antes de empezar.
- *Re-analizar* también muestra el costo estimado cuando supera el límite de confirmación.
- El motivo de la categoría ya no se corta en el panel de detalle.
- Los resúmenes respetan el formato original de montos y fechas (por ejemplo, "$5.95").
