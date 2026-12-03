import os
from flask import Flask, jsonify, send_from_directory
from calculadora_biprimos import ejecutar_calculo_biprimo

app = Flask(__name__, static_folder=".")


@app.route("/")
def inicio():
    return send_from_directory(".", "index.html")


@app.route("/<path:archivo>")
def archivos_estaticos(archivo):
    return send_from_directory(".", archivo)


@app.route("/api/generar", methods=["POST"])
def api_generar():
    F1, F2, NP, tiempo_calculo = ejecutar_calculo_biprimo()
    return jsonify({
        "F1": str(F1),
        "F2": str(F2),
        "NP": str(NP),
        "tiempo": f"{tiempo_calculo:.3f} s",
    })


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=puerto)
