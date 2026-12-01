"""Behavioral checks for the user's HTML delivery contract."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('response_hook', Path(__file__).resolve().parents[1] / 'hooks/codex-html-response.py')
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

class ResponseHookTests(unittest.TestCase):
    def event(self, **data):
        out = io.StringIO()
        with patch('sys.stdin', io.StringIO(json.dumps(data))), contextlib.redirect_stdout(out):
            hook.main()
        return json.loads(out.getvalue())

    def test_missing_html_requests_one_correction(self):
        """AC1: A Markdown final triggers correction without an endless continuation loop."""
        payload = dict(hook_event_name='Stop', last_assistant_message='## Chapter 1\nA policy chooses an action.')
        self.assertEqual(self.event(**payload)['decision'], 'block')
        retried = self.event(**payload, stop_hook_active=True)
        self.assertNotIn('decision', retried)
        self.assertIn('systemMessage', retried)

    def test_link_requires_the_intended_served_artifact(self):
        """Critical: A fabricated URL or a server returning different content cannot pass."""
        url = 'http://127.0.0.1:8081/r-2026-09-15T00-00-00.html'
        html = b'<html><style>body{font-family:Georgia;color:#242424;background:#faf9f6}</style><p>A complete answer.</p></html>'
        with patch.object(Path, 'read_bytes', side_effect=FileNotFoundError):
            self.assertIsNotNone(hook.check(url))
        with patch.object(Path, 'read_bytes', return_value=html), patch.object(hook, 'urlopen') as request:
            response = request.return_value.__enter__.return_value
            response.status = 200
            response.headers = {'Content-Type': 'text/html'}
            response.read.return_value = b'<html>Wrong response</html>'
            self.assertIsNotNone(hook.check(url))
            response.read.return_value = html
            self.assertIsNone(hook.check(url))
            # The configured response port is part of the delivery contract.
            self.assertIsNotNone(hook.check(url.replace(':8081/', ':4747/')))

    def test_reminders_cover_start_and_each_prompt(self):
        """AC2: New sessions and every user prompt receive the HTML presentation reminder."""
        for event in ('SessionStart', 'UserPromptSubmit'):
            output = self.event(hook_event_name=event)['hookSpecificOutput']
            self.assertEqual(output['hookEventName'], event)
            self.assertIn('html-response/SKILL.md', output['additionalContext'])
            self.assertIn('http://127.0.0.1:8081/', output['additionalContext'])

if __name__ == '__main__':
    unittest.main()
