import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from base64 import b64encode
from flask import Flask, jsonify, request, send_from_directory
from calculadora_biprimos import ejecutar_calculo_biprimo

app = Flask(__name__, static_folder=".")

INTERVALO_SEGUNDOS = 180  # Cambia automáticamente cada 3 minutos
PATRON_CODIGO = re.compile(r"^BIPRIMO-1USD-\d{4}$")

ROTATION_SECRET = os.environ.get(
    "BIPRIME_ROTATION_SECRET",
    os.environ.get("BIPRIME_ACCESS_CODE", "BIPRIMO-1USD-2026-CLAVE-SEGURA"),
).encode("utf-8")

ADMIN_CODE_KEY = os.environ.get("ADMIN_CODE_KEY", "").strip()
PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID", "").strip()
PAYPAL_CLIENT_SECRET = os.environ.get("PAYPAL_CLIENT_SECRET", "").strip()
PAYPAL_API_BASE = os.environ.get("PAYPAL_API_BASE", "https://api-m.paypal.com").rstrip("/")
PAYPAL_ALLOW_UNVERIFIED = os.environ.get("PAYPAL_ALLOW_UNVERIFIED_ORDER", "").strip().lower() in {
    "1",
    "true",
    "yes",
}


def obtener_ventana_actual(ahora: float | None = None) -> int:
    ts = time.time() if ahora is None else ahora
    return int(ts) // INTERVALO_SEGUNDOS


def generar_codigo_ventana(ventana: int) -> str:
    digest = hmac.new(
        ROTATION_SECRET,
        str(ventana).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    uvxy = int(digest[:8], 16) % 10000
    return f"BIPRIMO-1USD-{uvxy:04d}"


def codigo_acceso_valido(codigo: str) -> bool:
    codigo_limpio = (codigo or "").strip().upper()
    if not PATRON_CODIGO.match(codigo_limpio):
        return False

    ventana_actual = obtener_ventana_actual()
    codigos_vigentes = {
        generar_codigo_ventana(ventana_actual),
        generar_codigo_ventana(ventana_actual - 1),
    }
    return codigo_limpio in codigos_vigentes


def obtener_token_paypal() -> str:
    credenciales = b64encode(f"{PAYPAL_CLIENT_ID}:{PAYPAL_CLIENT_SECRET}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        f"{PAYPAL_API_BASE}/v1/oauth2/token",
        data=b"grant_type=client_credentials",
        headers={
            "Authorization": f"Basic {credenciales}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    token = (payload.get("access_token") or "").strip()
    if not token:
        raise RuntimeError("PayPal no devolvió access_token.")
    return token


def verificar_orden_paypal(order_id: str) -> tuple[bool, str]:
    order_limpio = (order_id or "").strip()
    if not order_limpio:
        return False, "Falta el identificador de orden de PayPal (orderID)."

    if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
        if PAYPAL_ALLOW_UNVERIFIED:
            return True, ""
        return False, "Faltan PAYPAL_CLIENT_ID y PAYPAL_CLIENT_SECRET en las variables de entorno del servidor."

    try:
        token = obtener_token_paypal()
        req = urllib.request.Request(
            f"{PAYPAL_API_BASE}/v2/checkout/orders/{urllib.parse.quote(order_limpio)}",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            orden = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detalle = exc.read().decode("utf-8", errors="replace")
        return False, f"Error de PayPal al consultar la orden ({exc.code}): {detalle}"
    except Exception as exc:
        return False, f"No se pudo verificar la orden con PayPal: {exc}"

    estado = (orden.get("status") or "").strip().upper()
    if estado != "COMPLETED":
        return False, f"La orden de PayPal no está completada (estado actual: {estado or 'desconocido'})."

    unidades = orden.get("purchase_units") or []
    pago_valido = False
    for unidad in unidades:
        monto = unidad.get("amount") or {}
        moneda = (monto.get("currency_code") or "").strip().upper()
        valor = (monto.get("value") or "").strip()
        if moneda == "USD" and valor == "1.00":
            pago_valido = True
            break

        for captura in (unidad.get("payments") or {}).get("captures") or []:
            c_monto = captura.get("amount") or {}
            if (
                (captura.get("status") or "").strip().upper() == "COMPLETED"
                and (c_monto.get("currency_code") or "").strip().upper() == "USD"
                and (c_monto.get("value") or "").strip() == "1.00"
            ):
                pago_valido = True
                break

    if not pago_valido:
        return False, "El monto o la moneda de la orden no corresponde a $1.00 USD."

    return True, ""


@app.route("/")
def inicio():
    return send_from_directory(".", "index.html")


@app.route("/<path:archivo>")
def archivos_estaticos(archivo):
    return send_from_directory(".", archivo)


@app.route("/api/codigo-vigente", methods=["GET"])
def api_codigo_vigente():
    if not ADMIN_CODE_KEY:
        return jsonify({"error": "Endpoint no habilitado."}), 404

    clave = (request.args.get("key") or request.headers.get("X-Admin-Key") or "").strip()
    if not hmac.compare_digest(clave, ADMIN_CODE_KEY):
        return jsonify({"error": "No autorizado."}), 403

    ahora = time.time()
    ventana = obtener_ventana_actual(ahora)
    segundos_restantes = INTERVALO_SEGUNDOS - (int(ahora) % INTERVALO_SEGUNDOS)

    return jsonify({
        "codigo_actual": generar_codigo_ventana(ventana),
        "codigo_anterior": generar_codigo_ventana(ventana - 1),
        "intervalo_segundos": INTERVALO_SEGUNDOS,
        "segundos_restantes": segundos_restantes,
    })


@app.route("/api/confirmar-pago", methods=["POST"])
def api_confirmar_pago():
    data = request.get_json(silent=True) or {}
    order_id = (data.get("orderID") or data.get("order_id") or "").strip()

    ok, mensaje_error = verificar_orden_paypal(order_id)
    if not ok:
        return jsonify({"error": mensaje_error}), 400

    codigo = generar_codigo_ventana(obtener_ventana_actual())
    return jsonify({
        "codigo": codigo,
        "orderID": order_id,
    })


@app.route("/api/generar", methods=["POST"])
def api_generar():
    data = request.get_json(silent=True) or {}
    codigo = (data.get("codigo") or request.headers.get("X-Access-Code") or "").strip()

    if not codigo_acceso_valido(codigo):
        return jsonify({
            "error": "Pago requerido ($1.00 USD). Completa el pago en PayPal e ingresa tu código de acceso."
        }), 403

    inicio = time.perf_counter()
    F1, F2, NP, tiempo_calculo = ejecutar_calculo_biprimo()
    elapsed = tiempo_calculo if tiempo_calculo is not None else (time.perf_counter() - inicio)

    f1_str = str(F1).strip()
    f2_str = str(F2).strip()
    np_str = str(NP).strip()

    return jsonify({
        "F1": f1_str,
        "F2": f2_str,
        "NP": np_str,
        "digitos_F1": len(f1_str),
        "digitos_F2": len(f2_str),
        "digitos_NP": len(np_str),
        "tiempo": f"{elapsed:.3f} s",
    })


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=puerto)
