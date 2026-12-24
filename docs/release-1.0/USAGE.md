# Uso y personalización

## Atajos de referencia

Estos atajos corresponden a la plantilla y a la configuración de referencia. En tu equipo pueden variar, porque EnvSettings y Hyprland permiten personalizarlos. Conservá mainMod (normalmente SUPER) y no dupliques binds.

| Atajo | Acción |
| --- | --- |
| Super + Espacio | EnvLight |
| Super + Tab / Super + Shift + Tab | Alternar ventanas mediante Hymission / sentido inverso |
| Super + G | Abrir overview (si se integró el bind de EnvSpace) |
| Super + X | Centro de control |
| Super + A | Centro de notificaciones |
| Super + V | Historial del portapapeles |
| Super + punto | Emojis |
| Super + Shift + W | Fondos |
| Print / Super + Print | Captura de región / completa |
| Super + Shift + R | Alternar grabación |
| Super + Alt + C | Energía y sesión |
| Super + Z / Super + L | EnvSettings / bloqueo, si se integraron los comandos con rutas locales |

EnvSpace utiliza el plugin Hymission; mantiene la selección y confirmación al soltar Super en el compositor. No es el renderer OpenGL antiguo. Si el plugin no está disponible, revisá su compatibilidad antes de modificar el launcher.

## EnvSettings

Desde envshell/:

    ../.venv/bin/python utils/envsettings.py

- Ajustá opacidad, tipografía, acento y microtransiciones sin reemplazar el wallpaper ni colorear todas las superficies de cian.
- Administrá los elementos de Panel/Dock, hora, pantalla de bloqueo, pantalla y fondos.
- Configurá EnvCapture, night light, atajos permitidos y EnvGame.
- Revisá una modificación de atajo después de guardarla. El editor solo gestiona binds directos que reconoce y comprueba conflictos antes de recargar.

Las preferencias se validan antes de guardarse; no edites simultáneamente el mismo archivo desde varias ventanas. Los ajustes guardados se conservan al reiniciar Panel y Dock.

## Ubicación de preferencias y datos

Las rutas de referencia usan los directorios XDG por defecto. Parte del código upstream conserva rutas bajo ~/.config; no se garantiza una reubicación XDG completa.

| Ruta | Contenido |
| --- | --- |
| ~/.config/envshell/config.toml | Configuración general original |
| ~/.config/envshell/envctl.toml | Reglas complementarias |
| ~/.config/envshell/style.css | CSS local |
| ~/.config/envshell/settings-overrides.json | Preferencias de EnvSettings |
| ~/.config/envshell/appearance.json | Material, fuentes y movimiento |
| ~/.config/envshell/personalization.json | Opciones de fondos y utilidades |
| ~/.config/envshell/wallpaper.json | Fondo recordado |
| ~/.config/envshell/game.json | Política de EnvGame |
| ~/.config/envshell/mangohud/ | Perfiles generados para el overlay |
| ~/.local/state/envshell/benchmarks/ | CSV de sesiones de logging de MangoHud por preset |
| $XDG_RUNTIME_DIR/envshell-clipboard-* | Historial temporal y privado mientras corre Panel |
| envshell/config/latest_compiled_config.json | Configuración derivada en tiempo de ejecución; no versionar |

No compartas configuraciones personales, contenido del portapapeles, logs de juegos, fondos privados o respaldos por accidente. Reiniciar Panel puede descartar el historial temporal.

## Audio, brillo y pantalla

Abrí el centro de control para elegir salidas de audio y ajustar volumen. DDC/CI depende del monitor, conexión, permisos y firmware. En algunas pantallas la lectura posterior al ajuste no confirma el valor solicitado; el control no puede garantizar soporte universal.

EnvDisplay permite probar un cambio de pantalla con una ventana de confirmación; la vista previa tiene un plazo de 20 segundos. Si el monitor no muestra la imagen esperada, no confirmes. Para luz nocturna se necesita hyprsunset.

## EnvGame y rendimiento

EnvGame detecta juegos Steam mediante su clase de ventana y admite clases adicionales configuradas por el usuario. Sus opciones de silencio de notificaciones, ocultamiento del Dock y reducción de movimiento se aplican mientras corresponda el modo. No cambia por defecto el gobernador de CPU, límites térmicos, voltaje ni perfiles de energía del sistema.

En EnvSettings > Rendimiento, generá un perfil MangoHud y copiá la opción de lanzamiento del juego a Steam. El texto %command% es un marcador que Steam sustituye: no se usa literalmente en una terminal.

La tecla Shift derecho + F12 alterna el overlay y Shift izquierdo + F2 alterna el logging en el perfil generado, si esa versión de MangoHud reconoce las teclas. El CSV se genera al registrar datos; no se garantiza un resultado automáticamente por cerrar un juego sin logging. EnvGame analiza archivos de benchmark locales y no sube resultados por sí mismo.

No confundas una lectura puntual de FPS con una mejora garantizada del juego. Compará el mismo escenario y condiciones.
