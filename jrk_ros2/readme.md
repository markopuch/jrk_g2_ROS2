# `jrk_ros2`

Paquete ROS 2 para controlar un driver Pololu Jrk G2 por USB usando la utilidad
oficial `jrk2cmd`.

Este paquete resuelve dos tareas principales:

1. Recibir targets desde ROS 2 y reenviarlos al Jrk.
2. Leer y publicar la telemetría principal del controlador.
3. Probar el controlador desde una interfaz de escritorio con slider.

## Dependencias

Las dependencias declaradas en `package.xml` (rclpy, std_msgs, PyYAML, tkinter) se instalan
con rosdep desde la raíz del workspace:

```bash
rosdep install --from-paths src --ignore-src -y
```

## Dependencia externa

La comunicación USB se hace a través de las herramientas oficiales de Pololu. rosdep no las
instala, así que hay que hacerlo a mano.

Descarga el paquete para Linux desde:

```text
https://www.pololu.com/file/0J1500/pololu-jrk-g2-1.4.0-linux-x86.tar.xz
```

Luego instala:

```bash
cd ~/Downloads
tar -xvf pololu-jrk-g2-*.tar.xz
sudo pololu-jrk-g2-*/install.sh
```

Verifica que el controlador esté visible:

```bash
jrk2cmd --list
```

Si necesitas configurar el modo de entrada o el lazo de control del Jrk, usa la
GUI oficial:

```bash
jrk2gui
```

## Qué hace cada archivo

### Nodos ROS 2

`jrk_ros2/nodes/jrk_node.py`

- Es el nodo principal de control del Jrk G2.
- Se suscribe a `jrk/target` (`std_msgs/msg/Int32`).
- Reenvía el target al controlador por USB usando `jrk2cmd --target`.
- Publica telemetría:
  - `jrk/feedback` (`std_msgs/msg/Int32`)
  - `jrk/scaled_feedback` (`std_msgs/msg/Int32`)
  - `jrk/target_echo` (`std_msgs/msg/Int32`)
  - `jrk/error` (`std_msgs/msg/Int32`)
  - `jrk/duty_cycle_target` (`std_msgs/msg/Int32`)
  - `jrk/duty_cycle` (`std_msgs/msg/Int32`)
  - `jrk/current_ma` (`std_msgs/msg/Float32`)
  - `jrk/vin_voltage` (`std_msgs/msg/Float32`)
  - `jrk/status_text` (`std_msgs/msg/String`)
  - `jrk/errors_stopping_motor` (`std_msgs/msg/String`)
- Puede limpiar errores al arrancar y al recibir comandos.
- Puede mandar `stop` al cerrar el nodo.

### Librería del paquete

`jrk_ros2/jrk_g2_lib/jrk_usb.py`

- Envuelve la utilidad `jrk2cmd`.
- Detecta controladores conectados por USB.
- Resuelve el serial del dispositivo.
- Lee el estado completo del Jrk y lo normaliza a tipos numéricos.
- Expone helpers para mandar `target` y `speed`.

### Scripts de escritorio

`jrk_ros2/scripts/jrk_dashboard.py`

- Es una interfaz Tkinter para pruebas manuales.
- No usa ROS 2.
- Se conecta al Jrk por USB usando `JrkUsb`.
- Muestra telemetría en vivo:
  - conexión
  - modelo detectado
  - command port
  - TTL port
  - target
  - speed command
  - feedback
  - scaled feedback
  - error
  - duty cycle target
  - duty cycle
  - corriente
  - VIN
  - errores que detienen el motor
  - estado general
- Permite mandar un comando de velocidad con un slider centrado.
- Incluye botones para centrar el comando, hacer hard stop y limpiar errores.

### Configuración

`config/params.yaml`

- Contiene los parámetros por defecto del nodo `jrk_node`.

### Launch files

`launch/jrk_node.launch.py`

- Lanza el nodo `jrk_node`.
- Usa por defecto el archivo `config/params.yaml`.

### Otros archivos

`setup.py`

- Registra el ejecutable ROS 2:
  - `jrk_node`
- Registra también el dashboard de escritorio:
  - `jrk_dashboard`
- Instala también `config/params.yaml` y el launch file.

`package.xml`

- Declara las dependencias ROS 2 del paquete.

`test/test_jrk_usb.py`

- Prueba el parseo de dispositivos y de estado sin requerir hardware.

## Parámetros principales

### `jrk_node`

- `device_serial`: serial USB del Jrk; si se deja vacío y solo hay uno conectado,
  se selecciona automáticamente.
- `poll_hz`: frecuencia de lectura de telemetría.
- `send_target_on_start`: si es `true`, envía `target_on_start` al arrancar.
- `target_on_start`: target inicial a enviar si `send_target_on_start` está activo.
- `clear_errors_on_start`: si es `true`, limpia errores al iniciar.
- `clear_errors_on_target`: si es `true`, limpia errores antes de cada target.
- `stop_on_shutdown`: si es `true`, envía `--stop` al cerrar el nodo.

## Cómo usar el paquete

### 1. Compilar

```bash
cd ~/tesis_ws
source /opt/ros/$ROS_DISTRO/setup.bash
colcon build --packages-select jrk_ros2
source install/setup.bash
```

### 2. Ejecutar con `ros2 run`

```bash
ros2 run jrk_ros2 jrk_node
```

Usando un serial específico:

```bash
ros2 run jrk_ros2 jrk_node --ros-args -p device_serial:="'00387010'"
```

### 3. Ejecutar con launch

```bash
ros2 launch jrk_ros2 jrk_node.launch.py
```

### 4. Enviar un target manual

```bash
ros2 topic pub --once /jrk/target std_msgs/msg/Int32 "{data: 0}"
```

### 5. Verificar la telemetría

```bash
ros2 topic echo /jrk/status_text
ros2 topic echo /jrk/feedback
ros2 topic echo /jrk/vin_voltage
```

### 6. Abrir el dashboard de escritorio

Si hace falta instalar Tkinter en Ubuntu:

```bash
sudo apt install python3-tk
```

Luego puedes ejecutar:

```bash
ros2 run jrk_ros2 jrk_dashboard
```

O pasando el serial explícitamente:

```bash
ros2 run jrk_ros2 jrk_dashboard --device-serial 00387010
```

## Verificación rápida de hardware

Antes de lanzar ROS 2, conviene verificar el controlador con la herramienta
oficial:

```bash
jrk2cmd --list
jrk2cmd -d 00387010 --status --full
```

## Notas

- Los topics se publican con nombres relativos, así que respetan el namespace del
  nodo si luego lo lanzas bajo un namespace ROS 2.
- El nodo no envía ningún target al iniciar a menos que actives
  `send_target_on_start`.
- Si pasas `device_serial` por CLI, usa comillas; si no, ROS 2 interpreta un
  serial numérico como `double` en lugar de `string`.
- Si el Jrk reporta errores como `Awaiting command` o `No power`, esos errores se
  reflejan en `jrk/errors_stopping_motor` y en `jrk/status_text`.
