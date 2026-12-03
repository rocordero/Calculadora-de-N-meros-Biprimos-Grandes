# Calculadora de Biprimos — App Web

Aplicación web en Python (Flask) que ejecuta la generación de semiprimos `NP = F1 * F2` con `multiprocessing`, `gmpy2` y `sympy`, mostrando `F1`, `F2`, `NP` y el tiempo de cálculo.

## Ejecutar en tu computadora

```bash
pip install -r requirements.txt
python app.py
```

Luego abre `http://127.0.0.1:5000` en tu navegador.

## Publicar en internet

1. Sube la carpeta `app-biprimos-web` a un repositorio de **GitHub**.
2. Conecta el repositorio a un servicio de hosting con soporte Python (como **Render**, **Railway** o un **VPS**).
3. Comando de inicio: `gunicorn app:app --timeout 180`.
