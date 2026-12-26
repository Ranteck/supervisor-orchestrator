"""Huecos de telemetria-aislado: cada test cae con un cambio que las otras suites dejan pasar."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / 'skills/supervisar/scripts'
sys.path.insert(0, str(SCRIPTS))


def load(name):
    loader = importlib.machinery.SourceFileLoader(f'adversario_{name}', str(SCRIPTS / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    with mock.patch.object(sys, 'dont_write_bytecode', True):
        loader.exec_module(module)
    return module


aislado, colector, traza = load('aislado'), load('colector'), load('traza')


class AisladoTelemetria(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / '.codex').mkdir()

    def test_etc_codex_que_no_se_puede_pisar_se_rechaza(self):
        system = self.home / 'etc-codex.toml'
        system.write_text('[otel]\nresource_attributes = { key = "witness" }\n')
        real = Path
        with mock.patch.object(aislado, 'Path', lambda path: system if path == '/etc/codex/config.toml' else real(path)):
            with self.assertRaises(aislado.Denied) as caught:
                aislado._codex_telemetry(self.home, [])
        self.assertEqual(caught.exception.code, 'otel_reservado')
        self.assertNotIn('witness', str(caught.exception))

    def test_config_que_codex_acepta_con_tabla_en_varias_lineas_se_rechaza_con_la_causa(self):
        # TOML 1.1: Codex 0.180.0 lo lee, pero aislado no puede comprobar lo que no sabe leer.
        (self.home / '.codex/config.toml').write_text(
            '[mcp_servers.x]\ncommand = "x"\nenv = {\n  A = "witness",\n}\n')
        with self.assertRaises(aislado.Denied) as caught:
            aislado._codex_telemetry(self.home, [])
        self.assertEqual(caught.exception.code, 'otel_reservado')
        message = str(caught.exception)
        self.assertIn('TOML 1.0', message)
        self.assertIn('una sola línea', message)
        for content in ('witness', 'mcp_servers'):
            self.assertNotIn(content, message)

    def test_clave_parecida_a_otel_y_c_sin_valor_no_se_rechazan(self):
        for args in (['-c', 'otelx.a=1'], ['-c']):
            with self.subTest(args=args):
                self.assertIn('otel.exporter="none"', aislado._codex_telemetry(self.home, args))

    def test_recurso_sin_orca_o_con_terminal_insegura(self):
        self.assertEqual(aislado._telemetry_resource({}), '')
        # Claude decodifica %xx: %2C partiría la lista.
        for handle in ('term_a,orca.terminal.handle=term_b', 'term_a%2Cx'):
            with self.subTest(handle=handle), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(aislado._telemetry_resource(
                    {'ORCA_TERMINAL_HANDLE': handle, 'ORCA_WORKTREE_ID': 'repo::/tmp/a'}), 'orca.worktree.id=repo::/tmp/a')
                self.assertNotIn(handle, err.getvalue())


def attributes(pairs):
    return [{'key': key, 'value': {'stringValue': value}} for key, value in pairs.items()]


def points(source, **counts):
    return [{'attributes': attributes({'token_type': kind, 'model': 'gpt-6.2-sol', 'session_source': source}),
             'sum': value, 'count': '1', 'timeUnixNano': '1797000000000000000'} for kind, value in counts.items()]


def resource(terminal, *scopes):
    return {'resource': {'attributes': attributes({'service.name': 'codex_exec', 'orca.terminal.handle': terminal})},
            'scopeMetrics': [{'metrics': [{'name': 'codex.turn.token_usage', 'histogram': {
                'aggregationTemporality': 1, 'dataPoints': scope}}]} for scope in scopes]}


def parse(*resources):
    return colector.parsear_otlp('metrics', {'resourceMetrics': list(resources)})[0]


def usage(events, model='gpt-6.2-sol'):
    missing = set()
    return traza._consumo_por_intento(events, 'codex', model, missing), missing


class ColectorCodex(unittest.TestCase):
    def test_revision_automatica_con_el_mismo_modelo_no_pisa_al_turno(self):
        rows = parse(resource('term_a', points('exec', input=200, output=40)
                              + points('subagent_guardian', input=100, output=20)))
        total, _ = usage(rows)
        self.assertEqual((len(rows), total['tokens_entrada'], total['tokens_salida']), (2, 300, 60))

    def test_atributo_que_no_se_guarda_separa_turnos_y_el_orden_no(self):
        exec_points = points('exec', input=200, output=40)
        exec_points[1]['attributes'].reverse()
        other = points('exec', input=100, output=20)
        for point in other:
            point['attributes'] += attributes({'tmp_mem_enabled': 'true'})
        rows = parse(resource('term_a', exec_points + other))
        self.assertEqual([(r['atributos']['input_token_count'], r['atributos']['output_token_count']) for r in rows],
                         [(200, 40), (100, 20)])

    def test_dos_terminales_en_un_pedido_no_se_mezclan(self):
        rows = parse(resource('term_a', points('exec', input=200, output=40)),
                     resource('term_b', points('exec', input=100, output=20)))
        self.assertEqual([(row['recurso']['orca.terminal.handle'], row['atributos']['input_token_count'],
                           row['atributos']['output_token_count']) for row in rows],
                         [('term_a', 200, 40), ('term_b', 100, 20)])

    def test_puntos_raros_no_rompen_el_pedido(self):
        odd = [{'attributes': [{'key': 'token_type', 'value': {'arrayValue': {'values': []}}}], 'sum': 9},
               {'attributes': attributes({'token_type': 'cached_input', 'model': 'gpt-6.2-sol',
                                          'session_source': 'exec'})}]
        rows = parse(resource('term_a', odd + points('exec', input=200, output=40)))
        self.assertEqual([row['atributos'] for row in rows], [{
            'model': 'gpt-6.2-sol', 'session_source': 'exec', 'input_token_count': 200, 'output_token_count': 40}])


def row(signal, model, **counts):
    return {'senal': signal, 'servicio': 'codex_exec', 'recurso': {}, 'valor': None,
            'nombre': 'codex.turn.token_usage' if signal == 'metrics' else 'codex.sse_event',
            'atributos': {'model': model, **counts}}


class TrazaCodex(unittest.TestCase):
    def test_registro_y_metricas_del_mismo_turno_se_cobran_una_vez(self):
        # Cifras distintas: también se ve de qué señal sale el costo.
        rows = [row('metrics', 'gpt-6.2-sol', input_token_count=900, output_token_count=90),
                row('logs', 'gpt-6.2-sol', input_token_count=1000, output_token_count=100)]
        total, _ = usage(rows)
        self.assertEqual((total['tokens_entrada'], total['tokens_salida']), (1000, 100))
        self.assertAlmostEqual(total['costo_usd'], 0.003)

    def test_sin_salida_no_se_estima_un_costo(self):
        total, _ = usage([row('metrics', 'gpt-6.2-sol', input_token_count=1000)])
        self.assertIsNone(total['tokens_salida'])
        self.assertIsNone(total['costo_usd'])

    def test_sin_ninguna_tarifa_manda_el_de_mas_tokens(self):
        total, missing = usage([row('metrics', 'modelo-grande', input_token_count=1000, output_token_count=10),
                                row('metrics', 'modelo-chico', input_token_count=10, output_token_count=1)])
        self.assertEqual((total['modelo'], total['costo_usd']), ('modelo-grande', None))
        self.assertEqual(missing, {'modelo-grande', 'modelo-chico'})


if __name__ == '__main__':
    unittest.main()
