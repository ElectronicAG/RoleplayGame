import os
from dotenv import load_dotenv
from google import genai

# 1. Carga las variables del archivo .env al entorno del sistema
load_dotenv()

# 2. Verificación rápida para evitar errores silenciosos
if not os.getenv("GEMINI_API_KEY"):
    raise ValueError("Error: No se encontró GEMINI_API_KEY en el archivo .env")

# 3. Inicializa el cliente (detectará automáticamente la variable cargada)
client = genai.Client()

def generar_respuesta(prompt: str) -> str:
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return response.text

if __name__ == "__main__":
    pregunta = "Dame 3 ideas rápidas para automatizar tareas con Python."
    print(generar_respuesta(pregunta))
