"""Client minimal pour un serveur compatible OpenAI (llama.cpp, Ollama, vLLM ou un fournisseur)."""
import json
import os

import httpx

from .. import config

_client = httpx.Client(timeout=180, headers={"Authorization": f"Bearer {os.getenv('LLM_CLE', 'local')}"})
EMPLACEMENTS = os.getenv("LLM_EMPLACEMENTS", "1") == "1"


class ErreurLLM(RuntimeError):
    pass


def appeler(systeme: str, message: str, schema: dict | None = None, maxi: int = 200,
            emplacement: int = 0) -> str:
    corps = {"model": config.LLM_MODELE, "temperature": 0, "max_tokens": maxi, "seed": 0,
             "messages": [{"role": "system", "content": systeme}, {"role": "user", "content": message}],
             "chat_template_kwargs": {"enable_thinking": False}}
    if EMPLACEMENTS:  # llama.cpp : une mémoire par consigne, pour ne pas la relire à chaque message
        corps["id_slot"] = emplacement
    if schema:
        corps["response_format"] = {"type": "json_schema", "json_schema": {"name": "reponse", "strict": True, "schema": schema}}
    try:
        r = _client.post(f"{config.LLM_URL}/chat/completions", json=corps)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise ErreurLLM(str(e)) from e


def en_json(systeme: str, message: str, schema: dict, maxi: int = 220, emplacement: int = 0) -> dict:
    try:
        return json.loads(appeler(systeme, message, schema, maxi, emplacement))
    except json.JSONDecodeError as e:
        raise ErreurLLM(f"JSON incomplet : {e}") from e
