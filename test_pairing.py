import io
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

class Pairing(unittest.TestCase):
    def test_only_private_start_can_pair(self):
        methods = []
        def response(url, *args, **kwargs):
            method = url.split('/')[-1]
            methods.append(method)
            if method == 'setMyCommands':
                from urllib.parse import parse_qs
                commands=json.loads(parse_qs(args[0].decode())['commands'][0])
                self.assertEqual(len(commands),17)
                self.assertIn('da',{row['command'] for row in commands})
            result = {'getMe': {'username':'demo'}, 'getUpdates':[
                {'update_id':1,'message':{'chat':{'id':-7,'type':'group'},'text':'/start demo'}},
                {'update_id':2,'message':{'chat':{'id':8,'type':'private'},'text':'/start wrong'}},
                {'update_id':3,'message':{'chat':{'id':9,'type':'private'},'text':'/start demo'}}]
            }.get(method, True)
            return io.StringIO(json.dumps({'result':result}))
        with tempfile.TemporaryDirectory() as tmp, patch.dict('sys.modules',config=SimpleNamespace(home=Path(tmp),name='Demo')), patch('sys.stdin.isatty',return_value=True), patch('getpass.getpass',return_value='1:mock'), patch('secrets.token_hex',return_value='demo'), patch('urllib.request.urlopen',side_effect=response), patch('builtins.print'):
            runpy.run_path('connect.py')
            path = Path(tmp)/'telegram.json'
            self.assertEqual(json.loads(path.read_text())['chat'],9)
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(methods,['getMe','getUpdates','setMyCommands','sendMessage'])
