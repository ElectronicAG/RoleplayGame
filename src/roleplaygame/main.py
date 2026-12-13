import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

def generar_respuesta(prompt: str) -> str:
    if not os.getenv("GEMINI_API_KEY"):
        raise ValueError("GEMINI_API_KEY don't found")

    client = genai.Client()
    response = client.models.generate_content(
        model="gemini-4-hydrogen",
        contents=prompt,
    )
    return response.text

def main():
    print(generar_respuesta("Hola Gemini, ¿listo para trabajar con uv?"))

if __name__ == "__main__":
    main()
