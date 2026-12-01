# Historial de versiones

Este proyecto usa [versionado semántico](https://semver.org/lang/es/): **MAYOR.MENOR.PARCHE**.
- **PARCHE** (1.0.**1**): correcciones de errores.
- **MENOR** (1.**1**.0): funciones nuevas que no rompen nada.
- **MAYOR** (**2**.0.0): cambios importantes o incompatibles.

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
