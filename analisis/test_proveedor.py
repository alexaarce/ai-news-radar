"""Provider tests. Nothing is really called: no network, no CLI, no keys."""
from __future__ import annotations

import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from analisis import proveedor as p

RAIZ = Path(__file__).resolve().parent.parent
FIXTURES_IA = RAIZ / "tests" / "fixtures" / "ia"
CONFIG = {"ia": {"proveedor": "simulado", "simulado": {"carpeta": "tests/fixtures/ia"}}}

_bloqueo = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("las pruebas no salen a internet"))


def setUpModule():
    _bloqueo.start()


def tearDownModule():
    _bloqueo.stop()


class SesionFalsa:
    """Stands in for requests.Session: records the call and answers like an OpenAI-compatible API."""

    def __init__(self):
        self.llamadas = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.llamadas.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        respuesta = mock.Mock(status_code=200)
        respuesta.json.return_value = {
            "model": json["model"],
            "choices": [{"message": {"content": "hola"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3},
        }
        return respuesta


def lanzar_falso(eventos):
    llamadas = []

    def lanzar(args, entrada, timeout):
        llamadas.append({"args": args, "entrada": entrada, "timeout": timeout})
        return iter(json.dumps(e) + "\n" for e in eventos)

    lanzar.llamadas = llamadas
    return lanzar


INIT_SIN_HERRAMIENTAS = {"type": "system", "subtype": "init", "tools": [], "mcp_servers": []}
RESULTADO = {"type": "result", "subtype": "success", "is_error": False, "result": "hola",
             "usage": {"input_tokens": 20, "output_tokens": 4}, "total_cost_usd": 0.001}


class TestMismaInterfaz(unittest.TestCase):
    def test_los_cuatro_proveedores_cumplen_el_protocolo(self):
        entornos = {
            "simulado": {"LLM_PROVEEDOR": "simulado"},
            "claude_cli": {"LLM_PROVEEDOR": "claude_cli"},
            "openai": {"LLM_PROVEEDOR": "openai", "LLM_BASE_URL": "http://127.0.0.1:11434/v1"},
            "manual": {"LLM_PROVEEDOR": "manual"},
        }
        clases = {
            "simulado": p.ProveedorSimulado,
            "claude_cli": p.ProveedorClaudeCli,
            "openai": p.ProveedorOpenAI,
            "manual": p.ProveedorManual,
        }
        for nombre, entorno in entornos.items():
            with self.subTest(nombre=nombre):
                prov = p.crear_proveedor(CONFIG, entorno, raiz=RAIZ)
                self.assertIsInstance(prov, clases[nombre])
                self.assertIsInstance(prov, p.Proveedor)
                self.assertEqual(prov.nombre, nombre)

    def test_por_defecto_es_simulado(self):
        self.assertIsInstance(p.crear_proveedor({}, {}, raiz=RAIZ), p.ProveedorSimulado)

    def test_el_entorno_manda_sobre_config(self):
        prov = p.crear_proveedor({"ia": {"proveedor": "openai"}}, {"LLM_PROVEEDOR": "simulado"}, raiz=RAIZ)
        self.assertIsInstance(prov, p.ProveedorSimulado)

    def test_config_elige_si_no_hay_entorno(self):
        prov = p.crear_proveedor({"ia": {"proveedor": "claude_cli"}}, {}, raiz=RAIZ)
        self.assertIsInstance(prov, p.ProveedorClaudeCli)

    def test_proveedor_desconocido(self):
        with self.assertRaises(p.ErrorProveedor):
            p.crear_proveedor({}, {"LLM_PROVEEDOR": "otro"}, raiz=RAIZ)

    def test_modelo_del_entorno(self):
        self.assertEqual(p.modelo_configurado({"ia": {"modelo": "a"}}, {"LLM_MODELO": "b"}), "b")
        self.assertEqual(p.modelo_configurado({"ia": {"modelo": "a"}}, {}), "a")
        self.assertIsNone(p.modelo_configurado({}, {}))


class TestSimulado(unittest.TestCase):
    def test_lee_el_fixture(self):
        r = p.ProveedorSimulado(FIXTURES_IA).preguntar("tendencias", "s", "u", None)
        self.assertIn('"tarjetas"', r.texto)
        self.assertEqual(r.modelo, "simulado")
        self.assertIsNone(r.tokens_entrada)

    def test_sin_fixture_es_error(self):
        with self.assertRaises(p.ErrorProveedor):
            p.ProveedorSimulado(FIXTURES_IA).preguntar("otro_paso", "s", "u", None)

    def test_paso_no_valido(self):
        with self.assertRaises(ValueError):
            p.ProveedorSimulado(FIXTURES_IA).preguntar("../config", "s", "u", None)


class TestOpenAI(unittest.TestCase):
    def test_enruta_a_ollama_sin_clave(self):
        sesion = SesionFalsa()
        prov = p.crear_proveedor(CONFIG, {"LLM_PROVEEDOR": "openai", "LLM_BASE_URL": "http://127.0.0.1:11434/v1/"},
                                 raiz=RAIZ, sesion=sesion)
        r = prov.preguntar("tendencias", "sistema", "usuario", "llama3.2")
        llamada = sesion.llamadas[0]
        self.assertEqual(llamada["url"], "http://127.0.0.1:11434/v1/chat/completions")
        self.assertNotIn("Authorization", llamada["headers"])
        self.assertEqual(llamada["json"]["messages"][0], {"role": "system", "content": "sistema"})
        self.assertEqual((r.texto, r.modelo, r.tokens_entrada, r.tokens_salida), ("hola", "llama3.2", 12, 3))

    def test_clave_solo_del_entorno_y_nunca_en_repr(self):
        sesion = SesionFalsa()
        entorno = {"LLM_PROVEEDOR": "openai", "LLM_BASE_URL": "https://api.example.com/v1", "LLM_API_KEY": "clave-de-prueba"}
        prov = p.crear_proveedor({"ia": {"proveedor": "openai", "api_key": "no-se-usa"}}, entorno, raiz=RAIZ, sesion=sesion)
        prov.preguntar("tendencias", "s", "u", "modelo-x")
        self.assertEqual(sesion.llamadas[0]["headers"]["Authorization"], "Bearer clave-de-prueba")
        self.assertNotIn("clave-de-prueba", repr(prov))

    def test_servidor_remoto_sin_clave_es_error(self):
        with self.assertRaises(p.ErrorProveedor):
            p.crear_proveedor(CONFIG, {"LLM_PROVEEDOR": "openai"}, raiz=RAIZ)

    def test_error_http_no_filtra_la_clave(self):
        sesion = mock.Mock()
        sesion.post.return_value = mock.Mock(status_code=401)
        prov = p.ProveedorOpenAI({"LLM_BASE_URL": "https://api.example.com/v1", "LLM_API_KEY": "secreta"}, sesion=sesion)
        with self.assertRaises(p.ErrorProveedor) as ctx:
            prov.preguntar("tendencias", "s", "u", "m")
        self.assertNotIn("secreta", str(ctx.exception))


class TestClaudeCli(unittest.TestCase):
    def test_enruta_a_claude_p_sin_herramientas(self):
        lanzar = lanzar_falso([INIT_SIN_HERRAMIENTAS, RESULTADO])
        prov = p.crear_proveedor(CONFIG, {"LLM_PROVEEDOR": "claude_cli"}, raiz=RAIZ, lanzar=lanzar)
        r = prov.preguntar("tendencias", "sistema", "usuario", "sonnet")
        args = lanzar.llamadas[0]["args"]
        self.assertEqual(args[:2], ["claude", "-p"])
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertIn("--strict-mcp-config", args)
        self.assertEqual(args[args.index("--model") + 1], "sonnet")
        self.assertEqual(lanzar.llamadas[0]["entrada"], "usuario")
        self.assertEqual((r.texto, r.tokens_entrada, r.tokens_salida, r.coste_usd), ("hola", 20, 4, 0.001))

    def test_se_para_si_arranca_con_herramientas(self):
        cerrado = []

        def lanzar(args, entrada, timeout):
            def lineas():
                try:
                    yield json.dumps({"type": "system", "subtype": "init", "tools": ["Bash", "Read"]}) + "\n"
                    yield json.dumps(RESULTADO) + "\n"
                finally:
                    cerrado.append(True)
            return lineas()

        prov = p.ProveedorClaudeCli(lanzar=lanzar)
        with self.assertRaises(p.ErrorProveedor) as ctx:
            prov.preguntar("tendencias", "s", "u", None)
        self.assertIn("herramientas", str(ctx.exception))
        self.assertEqual(cerrado, [True], "el proceso se cierra antes del resultado")

    def test_resultado_con_error(self):
        lanzar = lanzar_falso([INIT_SIN_HERRAMIENTAS, {**RESULTADO, "is_error": True}])
        with self.assertRaises(p.ErrorProveedor):
            p.ProveedorClaudeCli(lanzar=lanzar).preguntar("tendencias", "s", "u", None)


class TestManual(unittest.TestCase):
    def test_escribe_prompt_y_lee_respuesta(self):
        with tempfile.TemporaryDirectory() as tmp:
            prov = p.ProveedorManual(tmp, espera_segundos=0)
            with self.assertRaises(p.ErrorProveedor):
                prov.preguntar("tendencias", "sistema", "usuario", None)
            self.assertIn("usuario", (Path(tmp) / "tendencias.prompt.txt").read_text(encoding="utf-8"))
            (Path(tmp) / "tendencias.respuesta.txt").write_text("respuesta", encoding="utf-8")
            self.assertEqual(prov.preguntar("tendencias", "sistema", "usuario", None).texto, "respuesta")


class TestCargarEnv(unittest.TestCase):
    def test_no_pisa_lo_que_ya_hay(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / ".env"
            ruta.write_text("# comentario\nLLM_PROVEEDOR=openai\nLLM_MODELO=\nOTRA='x'\n", encoding="utf-8")
            entorno = {"LLM_PROVEEDOR": "simulado"}
            p.cargar_env(ruta, entorno)
        self.assertEqual(entorno, {"LLM_PROVEEDOR": "simulado", "OTRA": "x"})


if __name__ == "__main__":
    unittest.main()
