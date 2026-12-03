"""Versión de CorreoIA (versionado semántico: MAYOR.MENOR.PARCHE).

Para publicar una versión nueva: cambia __version__, agrega la entrada en
CHANGELOG.md, haz commit y crea la etiqueta vMAYOR.MENOR.PARCHE (ver README).
"""
__version__ = "1.4.1"

# Repositorio de GitHub donde se publican las versiones (Releases)
GITHUB_REPO = "midjeremy/correoIA"

# Identificador del instalador de Windows (installer/CorreoIA.iss). No cambiar nunca.
INSTALLER_APP_ID = "2BD747B2-D7FD-41DC-94BF-063B38F00E24"
INSTALLER_UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{{{INSTALLER_APP_ID}}}_is1"
